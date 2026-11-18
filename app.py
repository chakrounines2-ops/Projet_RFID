"""
Interface de commandes RFID - base "demonstrateur"
- Superviseur : cree une commande (client + magasinier + produits/quantites)
- Employe (= magasinier, table rsmagasin) : voit ses commandes, clique "Demarrer"
  -> les produits s'allument dans le magasin, puis "Pris" pour chaque ligne
  -> sortie de stock + extinction

Tables utilisees : clients, rsmagasin, products, commande_list, commande
Installation :  pip install flask pymysql python-dotenv
Lancement    :  python app.py   puis ouvrir http://127.0.0.1:5000
"""
import threading
import time
from datetime import datetime

from flask import Flask, request, redirect, url_for, render_template_string, flash, jsonify
import pymysql

from db import connecter_bdd

app = Flask(__name__)
app.secret_key = "change-moi"

BACS = ["Red", "Blue", "Gris"]


def stock_faible(restant, seuil):
    # seuil = colonne products.seuil_minimum (voir ajout_poste_stock.sql)
    return restant <= (seuil or 0)


# ---------------------------------------------------------------
# Commande du magasin (LED / allumage)
# A ADAPTER selon la facon dont ton magasin est programme
# ---------------------------------------------------------------
def allumer(produits, actif=True):
    """
    produits : liste de tuples (ref, line_col)   ex : ("ref004", "1,4")
    actif    : True = allumer, False = eteindre
    """
    for ref, line_col in produits:
        print(f"[MAGASIN] {'ALLUMER' if actif else 'ETEINDRE'} {ref} (position {line_col})")
        # --- Option 1 : port serie (Arduino / ESP32) ---
        # import serial
        # with serial.Serial("COM3", 9600, timeout=1) as s:
        #     s.write(f"{'ON' if actif else 'OFF'}:{line_col}\n".encode())
        #
        # --- Option 2 : MQTT ---
        # import paho.mqtt.publish as publish
        # publish.single(f"magasin/led/{line_col}", "ON" if actif else "OFF", hostname="localhost")


# ---------------------------------------------------------------
# Mise en page
# ---------------------------------------------------------------
LAYOUT = """
<!doctype html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Commandes RFID</title>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
</head>
<body class="bg-light">
<nav class="navbar navbar-dark bg-dark mb-4">
  <div class="container">
    <a class="navbar-brand" href="{{ url_for('accueil') }}">Magasin RFID</a>
    <div>
      <a class="btn btn-outline-light btn-sm" href="{{ url_for('poste') }}">Poste de stock</a>
      <a class="btn btn-outline-light btn-sm" href="{{ url_for('historique') }}">Historique</a>
      <a class="btn btn-outline-light btn-sm" href="{{ url_for('tags') }}">Tags NFC</a>
      <a class="btn btn-outline-light btn-sm" href="{{ url_for('superviseur') }}">Commandes</a>
      <a class="btn btn-outline-light btn-sm" href="{{ url_for('choisir_employe') }}">Employe</a>
    </div>
  </div>
</nav>
<div class="container">
  {% for message in get_flashed_messages() %}
    <div class="alert alert-info">{{ message }}</div>
  {% endfor %}
  {{ body|safe }}
</div>
</body>
</html>
"""


def page(template, **ctx):
    body = render_template_string(template, **ctx)
    return render_template_string(LAYOUT, body=body)


# ---------------------------------------------------------------
# Pages
# ---------------------------------------------------------------
@app.route("/")
def accueil():
    return redirect(url_for("poste"))


# ---------- Superviseur ----------
@app.route("/superviseur", methods=["GET", "POST"])
def superviseur():
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            if request.method == "POST":
                client = request.form["client"]
                magasinier_ref = request.form["magasinier"]
                bac = request.form.get("bac", "Red")
                if bac not in BACS:
                    bac = BACS[0]
                ref_cmd = request.form.get("ref_commande", "").strip() \
                    or datetime.now().strftime("CMD-%Y%m%d-%H%M%S")

                lignes = []
                for cle, valeur in request.form.items():
                    if cle.startswith("qte_") and valeur.strip().isdigit() and int(valeur) > 0:
                        lignes.append((cle[4:], int(valeur)))

                if not lignes:
                    flash("Choisis au moins un produit avec une quantite > 0.")
                    return redirect(url_for("superviseur"))

                cur.execute("SELECT name FROM rsmagasin WHERE ref = %s", (magasinier_ref,))
                mag = cur.fetchone()
                if mag is None:
                    flash("Employe inconnu.")
                    return redirect(url_for("superviseur"))

                cur.execute("SELECT 1 FROM commande_list WHERE ref = %s", (ref_cmd,))
                if cur.fetchone():
                    flash(f"La reference de commande '{ref_cmd}' existe deja.")
                    return redirect(url_for("superviseur"))

                cur.execute("""
                    INSERT INTO commande_list (ref, client, rsmagasin, state_command, ref_rsmagasin, time)
                    VALUES (%s, %s, %s, NULL, %s, NOW())
                """, (ref_cmd, client, mag[0], magasinier_ref))

                for ref_produit, qte in lignes:
                    cur.execute("""
                        INSERT INTO commande
                          (image, quantity, rsmagasin, title, state, confirmation, time,
                           client, ref_product, ref_command, bac)
                        SELECT image, %s, %s, title, 0, 0, NOW(), %s, ref, %s, %s
                        FROM products WHERE ref = %s LIMIT 1
                    """, (qte, mag[0], client, ref_cmd, bac, ref_produit))
                cnx.commit()
                flash(f"Commande {ref_cmd} envoyee a {mag[0]}.")
                return redirect(url_for("superviseur"))

            cur.execute("SELECT name FROM clients ORDER BY name")
            clients = [r[0] for r in cur.fetchall()]
            cur.execute("SELECT ref, name FROM rsmagasin ORDER BY name")
            magasiniers = cur.fetchall()
            cur.execute("""
                SELECT ref, title, quantite_final_restant, seuil_minimum, line_col, unity
                FROM products ORDER BY ref
            """)
            produits = []
            for ref, titre, restant, seuil, pos, unite in cur.fetchall():
                restant = restant or 0
                produits.append((ref, titre, restant, pos, unite, stock_faible(restant, seuil)))
            cur.execute("""
                SELECT cl.id, cl.ref, cl.client, cl.rsmagasin, cl.state_command, cl.time,
                       (SELECT COUNT(*) FROM commande c WHERE c.ref_command = cl.ref) AS nb,
                       (SELECT COUNT(*) FROM commande c WHERE c.ref_command = cl.ref AND c.state = 1) AS ok
                FROM commande_list cl ORDER BY cl.id DESC LIMIT 15
            """)
            commandes = cur.fetchall()
    finally:
        cnx.close()

    return page("""
    <h3>Nouvelle commande</h3>
    <form method="post" class="card card-body mb-4">
      <div class="row g-3 mb-3">
        <div class="col-md-3">
          <label class="form-label">Employe (magasinier)</label>
          <select name="magasinier" class="form-select" required>
            {% for ref, nom in magasiniers %}<option value="{{ ref }}">{{ nom }}</option>{% endfor %}
          </select>
        </div>
        <div class="col-md-3">
          <label class="form-label">Client</label>
          <select name="client" class="form-select" required>
            {% for c in clients %}<option value="{{ c }}">{{ c }}</option>{% endfor %}
          </select>
        </div>
        <div class="col-md-3">
          <label class="form-label">Reference commande</label>
          <input name="ref_commande" class="form-control" placeholder="automatique si vide">
        </div>
        <div class="col-md-3">
          <label class="form-label">Bac</label>
          <select name="bac" class="form-select">
            {% for b in bacs %}<option>{{ b }}</option>{% endfor %}
          </select>
        </div>
      </div>
      <table class="table table-sm align-middle">
        <thead><tr><th>Reference</th><th>Produit</th><th>Position</th><th>En stock</th><th style="width:120px">Quantite</th></tr></thead>
        <tbody>
        {% for ref, nom, q, pos, unite, bas in produits %}
          <tr><td>{{ ref }}</td><td>{{ nom }}</td><td>{{ pos or '-' }}</td>
              <td>{{ q }} {{ unite or '' }}{% if bas %} <span class="badge bg-danger">stock bas</span>{% endif %}</td>
              <td><input type="number" min="0" max="{{ [q, 0]|max }}" value="0" name="qte_{{ ref }}" class="form-control form-control-sm"></td></tr>
        {% endfor %}
        </tbody>
      </table>
      <button class="btn btn-primary">Envoyer la commande</button>
    </form>

    <h3>Dernieres commandes</h3>
    <table class="table table-striped">
      <thead><tr><th>#</th><th>Reference</th><th>Client</th><th>Employe</th><th>Statut</th><th>Avancement</th><th>Date</th></tr></thead>
      <tbody>
      {% for id, ref, client, emp, etat, date, nb, ok in commandes %}
        <tr><td>{{ id }}</td><td>{{ ref }}</td><td>{{ client }}</td><td>{{ emp }}</td>
            <td>{% if etat == 1 %}TERMINE{% elif ok > 0 %}EN_COURS{% else %}EN_ATTENTE{% endif %}</td>
            <td>{{ ok }} / {{ nb }}</td><td>{{ date }}</td></tr>
      {% endfor %}
      </tbody>
    </table>
    """, clients=clients, magasiniers=magasiniers, produits=produits, commandes=commandes, bacs=BACS)


# ---------- Employe (magasinier) ----------
@app.route("/employe")
def choisir_employe():
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("SELECT ref, name FROM rsmagasin ORDER BY name")
            employes = cur.fetchall()
    finally:
        cnx.close()
    return page("""
    <h3>Qui es-tu ?</h3>
    <div class="list-group">
      {% for ref, nom in employes %}
        <a class="list-group-item list-group-item-action" href="{{ url_for('espace_employe', emp_ref=ref) }}">{{ nom }}</a>
      {% endfor %}
    </div>
    """, employes=employes)


@app.route("/employe/<emp_ref>")
def espace_employe(emp_ref):
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("SELECT name FROM rsmagasin WHERE ref = %s", (emp_ref,))
            emp = cur.fetchone()
            if emp is None:
                return "Employe inconnu", 404

            cur.execute("""
                SELECT id, ref, client, time FROM commande_list
                WHERE rsmagasin = %s AND (state_command IS NULL OR state_command <> 1)
                ORDER BY id
            """, (emp[0],))
            commandes = []
            for lid, cref, client, date in cur.fetchall():
                cur.execute("""
                    SELECT c.id, c.ref_product, c.title, p.line_col, c.quantity, COALESCE(c.state, 0), c.bac
                    FROM commande c
                    LEFT JOIN products p ON p.ref = c.ref_product
                    WHERE c.ref_command = %s
                    ORDER BY p.line_col, c.ref_product
                """, (cref,))
                lignes = cur.fetchall()
                en_cours = any(l[5] == 1 for l in lignes)
                commandes.append((lid, cref, client, "EN_COURS" if en_cours else "EN_ATTENTE", lignes))
    finally:
        cnx.close()

    return page("""
    <h3>Bonjour {{ nom }}</h3>
    {% if not commandes %}<div class="alert alert-secondary">Aucune commande en cours.</div>{% endif %}
    {% for lid, cref, client, statut, lignes in commandes %}
    <div class="card mb-4">
      <div class="card-header d-flex justify-content-between align-items-center">
        <span>Commande {{ cref }} (client : {{ client }}) <span class="badge bg-secondary">{{ statut }}</span></span>
        <form method="post" action="{{ url_for('demarrer', liste_id=lid) }}">
          <input type="hidden" name="emp_ref" value="{{ emp_ref }}">
          <button class="btn btn-warning btn-sm">Demarrer (allumer les produits)</button>
        </form>
      </div>
      <table class="table mb-0 align-middle">
        <thead><tr><th>Position</th><th>Reference</th><th>Produit</th><th>Bac</th><th>Qte</th><th></th></tr></thead>
        <tbody>
        {% for cid, ref, pnom, pos, q, etat, bac in lignes %}
          <tr class="{{ 'table-success' if etat == 1 else '' }}">
            <td><strong>{{ pos or '-' }}</strong></td><td>{{ ref }}</td><td>{{ pnom }}</td><td>{{ bac }}</td><td>{{ q }}</td>
            <td>
              {% if etat == 1 %}Pris
              {% else %}
              <form method="post" action="{{ url_for('prendre', ligne_id=cid) }}">
                <input type="hidden" name="emp_ref" value="{{ emp_ref }}">
                <button class="btn btn-success btn-sm">Pris</button>
              </form>
              {% endif %}
            </td>
          </tr>
        {% endfor %}
        </tbody>
      </table>
    </div>
    {% endfor %}
    <script>setTimeout(() => location.reload(), 15000);</script>
    """, nom=emp[0], commandes=commandes, emp_ref=emp_ref)


@app.route("/commande/<int:liste_id>/demarrer", methods=["POST"])
def demarrer(liste_id):
    emp_ref = request.form["emp_ref"]
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("""
                SELECT p.ref, p.line_col
                FROM commande_list cl
                JOIN commande c  ON c.ref_command = cl.ref
                JOIN products p  ON p.ref = c.ref_product
                WHERE cl.id = %s AND COALESCE(c.state, 0) = 0
            """, (liste_id,))
            a_allumer = cur.fetchall()
    finally:
        cnx.close()

    allumer(a_allumer, True)
    flash(f"{len(a_allumer)} produit(s) allume(s) dans le magasin.")
    return redirect(url_for("espace_employe", emp_ref=emp_ref))


def valider_ligne(cur, ligne_id):
    """
    Marque une ligne de commande comme prise et decremente le stock.
    Retourne (code, message, [(ref, line_col)]) avec code : ok / deja / stock / inconnu.
    Ne fait PAS le commit : c'est a l'appelant de le faire si code == "ok".
    """
    cur.execute("""
        SELECT ref_command, ref_product, quantity, COALESCE(state, 0)
        FROM commande WHERE id = %s FOR UPDATE
    """, (ligne_id,))
    ligne = cur.fetchone()
    if ligne is None or ligne[3] == 1:
        return "deja", "Ligne deja prise ou introuvable.", []

    ref_cmd, ref_produit, qte, _ = ligne

    cur.execute(
        "SELECT quantite_final_restant, line_col FROM products WHERE ref = %s FOR UPDATE",
        (ref_produit,),
    )
    produit = cur.fetchone()
    if produit is None:
        return "inconnu", f"Produit {ref_produit} introuvable.", []

    stock, line_col = (produit[0] or 0), produit[1]
    if qte > stock:
        return "stock", f"Stock insuffisant pour {ref_produit} (stock : {stock}).", []

    cur.execute(
        "UPDATE products SET quantite_final_restant = quantite_final_restant - %s WHERE ref = %s",
        (qte, ref_produit),
    )
    cur.execute("UPDATE commande SET state = 1 WHERE id = %s", (ligne_id,))

    cur.execute(
        "SELECT COUNT(*) FROM commande WHERE ref_command = %s AND COALESCE(state, 0) = 0",
        (ref_cmd,),
    )
    if cur.fetchone()[0] == 0:
        cur.execute("UPDATE commande_list SET state_command = 1 WHERE ref = %s", (ref_cmd,))

    return "ok", f"{ref_produit} pris ({qte}).", [(ref_produit, line_col)]


@app.route("/ligne/<int:ligne_id>/prendre", methods=["POST"])
def prendre(ligne_id):
    emp_ref = request.form["emp_ref"]
    cnx = connecter_bdd()
    a_eteindre = []
    try:
        with cnx.cursor() as cur:
            code, message, a_eteindre = valider_ligne(cur, ligne_id)
        if code == "ok":
            cnx.commit()
        else:
            cnx.rollback()
            if code in ("stock", "inconnu"):
                flash(message)
    except pymysql.MySQLError as erreur:
        cnx.rollback()
        flash(f"Erreur de base de donnees : {erreur}")
    finally:
        cnx.close()

    if a_eteindre:
        allumer(a_eteindre, False)
    return redirect(url_for("espace_employe", emp_ref=emp_ref))


# ---------------------------------------------------------------
# POSTE DE STOCK : badge employe -> tag produit -> ajouter / retirer
# L'ESP32 envoie chaque UID lu a /api/scan ; l'ecran /poste affiche l'etat.
# Rien n'est possible tant qu'un badge employe n'a pas ete scanne.
# ---------------------------------------------------------------
SESSION_TIMEOUT = 120          # secondes sans activite avant deconnexion automatique
VERROU = threading.Lock()
POSTE = {
    "version": 0,
    "employe": None,     # {"ref", "nom"}
    "produit": None,     # {"ref", "titre", "stock", "seuil", "unite", "position"}
    "resultat": None,    # dernier mouvement enregistre
    "message": None,     # {"texte", "type"}
    "activite": 0.0,
}
DERNIER_INCONNU = {"uid": None, "date": None}


def _maj(message=None, type_message="info"):
    """Incremente la version (l'ecran se redessine) et fixe le message affiche."""
    POSTE["version"] += 1
    POSTE["message"] = {"texte": message, "type": type_message} if message else None


def _expirer_si_besoin():
    """Deconnecte l'employe apres SESSION_TIMEOUT. A appeler avec VERROU pris."""
    if POSTE["employe"] and time.time() - POSTE["activite"] > SESSION_TIMEOUT:
        POSTE.update(employe=None, produit=None, resultat=None)
        _maj("Session expiree : passez votre badge.", "info")


def _charger_produit(cur, ref):
    cur.execute("""
        SELECT ref, title, quantite_final_restant, seuil_minimum, unity, line_col
        FROM products WHERE ref = %s
    """, (ref,))
    p = cur.fetchone()
    if p is None:
        return None
    return {"ref": p[0], "titre": p[1], "stock": p[2] or 0, "seuil": p[3] or 0,
            "unite": p[4] or "", "position": p[5] or ""}


@app.route("/api/scan", methods=["POST"])
def api_scan():
    """
    Corps JSON : {"uid": "CE700070"}
    200 = badge ou produit reconnu | 403 = badge requis | 404 = tag inconnu | 400/500 = erreur
    """
    data = request.get_json(silent=True) or {}
    uid = str(data.get("uid", "")).strip().upper()
    if not uid:
        return jsonify(status="erreur", message="uid requis"), 400

    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur, VERROU:
            _expirer_si_besoin()

            # 1) Badge d'un employe ?
            cur.execute("SELECT ref, name FROM rsmagasin WHERE rfid_badge = %s", (uid,))
            emp = cur.fetchone()
            if emp:
                if POSTE["employe"] and POSTE["employe"]["ref"] == emp[0]:
                    POSTE.update(employe=None, produit=None, resultat=None)
                    _maj(f"A bientot {emp[1]} !", "info")
                    return jsonify(status="deconnecte", employe=emp[1]), 200
                POSTE.update(employe={"ref": emp[0], "nom": emp[1]}, produit=None,
                             resultat=None, activite=time.time())
                _maj()
                return jsonify(status="badge_ok", employe=emp[1]), 200

            # 2) Tag d'un produit ?
            cur.execute("SELECT ref FROM products WHERE rfid_tag = %s", (uid,))
            prod = cur.fetchone()
            if prod:
                if POSTE["employe"] is None:
                    _maj("Passez d'abord votre badge.", "warning")
                    return jsonify(status="badge_requis"), 403
                POSTE.update(produit=_charger_produit(cur, prod[0]), resultat=None,
                             activite=time.time())
                _maj()
                return jsonify(status="produit_ok", produit=prod[0]), 200

            # 3) Tag inconnu
            DERNIER_INCONNU["uid"] = uid
            DERNIER_INCONNU["date"] = datetime.now().strftime("%H:%M:%S")
            _maj(f"Tag inconnu ({uid}). Associez-le dans Tags NFC.", "warning")
            return jsonify(status="tag_inconnu", uid=uid), 404
    except pymysql.MySQLError as erreur:
        return jsonify(status="erreur", message=str(erreur)), 500
    finally:
        cnx.close()


@app.route("/api/etat")
def api_etat():
    """Etat du poste, lu toutes les secondes par la page /poste."""
    with VERROU:
        _expirer_si_besoin()
        etat = {
            "version": POSTE["version"],
            "employe": POSTE["employe"],
            "produit": POSTE["produit"],
            "resultat": POSTE["resultat"],
            "message": POSTE["message"],
        }
    etat["alertes"] = []
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("""
                SELECT ref, title, quantite_final_restant, seuil_minimum
                FROM products
                WHERE quantite_final_restant <= seuil_minimum
                ORDER BY ref
            """)
            etat["alertes"] = [{"ref": r, "titre": t, "stock": q or 0, "seuil": s or 0}
                               for r, t, q, s in cur.fetchall()]
    except pymysql.MySQLError as erreur:
        etat["erreur"] = str(erreur)
    finally:
        cnx.close()
    return jsonify(etat)


@app.route("/api/mouvement", methods=["POST"])
def api_mouvement():
    """Corps JSON : {"type": "ENTREE" | "SORTIE", "quantite": 5}"""
    data = request.get_json(silent=True) or {}
    type_m = str(data.get("type", "")).upper()
    try:
        quantite = int(data.get("quantite"))
    except (TypeError, ValueError):
        quantite = 0
    if type_m not in ("ENTREE", "SORTIE") or quantite <= 0:
        return jsonify(status="erreur", message="Choisis Ajouter ou Retirer et une quantite > 0."), 400

    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur, VERROU:
            _expirer_si_besoin()
            if POSTE["employe"] is None:
                return jsonify(status="badge_requis", message="Passez votre badge."), 403
            if POSTE["produit"] is None:
                return jsonify(status="produit_requis", message="Passez le tag d'une piece."), 409

            emp = POSTE["employe"]
            ref = POSTE["produit"]["ref"]
            cur.execute("""
                SELECT title, quantite_final_restant, seuil_minimum, unity
                FROM products WHERE ref = %s FOR UPDATE
            """, (ref,))
            row = cur.fetchone()
            if row is None:
                return jsonify(status="erreur", message="Produit introuvable."), 404

            titre, avant, seuil, unite = row[0], (row[1] or 0), (row[2] or 0), (row[3] or "")
            if type_m == "SORTIE" and quantite > avant:
                return jsonify(status="stock_insuffisant",
                               message=f"Stock insuffisant : {avant} disponible(s)."), 409

            apres = avant + quantite if type_m == "ENTREE" else avant - quantite
            cur.execute("UPDATE products SET quantite_final_restant = %s WHERE ref = %s", (apres, ref))
            cur.execute("""
                INSERT INTO mouvements
                  (ref_product, titre, employe_ref, employe_nom, type_mouvement, quantite, stock_avant, stock_apres)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, (ref, titre, emp["ref"], emp["nom"], type_m, quantite, avant, apres))
            cnx.commit()

            POSTE["resultat"] = {
                "type": type_m, "quantite": quantite, "ref": ref, "titre": titre, "unite": unite,
                "avant": avant, "apres": apres, "seuil": seuil, "employe": emp["nom"],
                "alerte": apres <= seuil, "franchi": avant > seuil >= apres,
                "heure": datetime.now().strftime("%H:%M:%S"),
            }
            POSTE["produit"] = None
            POSTE["activite"] = time.time()
            _maj()
            return jsonify(status="ok", **POSTE["resultat"]), 200
    except pymysql.MySQLError as erreur:
        cnx.rollback()
        return jsonify(status="erreur", message=str(erreur)), 500
    finally:
        cnx.close()


@app.route("/api/annuler", methods=["POST"])
def api_annuler():
    with VERROU:
        POSTE.update(produit=None, resultat=None)
        _maj()
    return jsonify(status="ok")


@app.route("/api/deconnexion", methods=["POST"])
def api_deconnexion():
    with VERROU:
        POSTE.update(employe=None, produit=None, resultat=None)
        _maj("Deconnecte.", "info")
    return jsonify(status="ok")


@app.route("/poste")
def poste():
    return page(r"""{% raw %}
<style>
  .grand { font-size: 1.6rem; }
  .pulse { animation: pulse 1s infinite; }
  @keyframes pulse { 0% { opacity: 1; } 50% { opacity: .55; } 100% { opacity: 1; } }
</style>
<div id="app"></div>
<div id="alertes"></div>
<script>
let derniereVersion = -1;
let mode = null;                       // "ENTREE" ou "SORTIE", choisi par l'employe
const zone = document.getElementById("app");

function esc(s) {
  return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, function (c) {
    return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
  });
}

function rendreAlertes(liste) {
  const el = document.getElementById("alertes");
  if (!liste.length) { el.innerHTML = ""; return; }
  el.innerHTML = '<div class="card border-danger mt-4"><div class="card-header bg-danger text-white">Produits sous le seuil</div>' +
    '<ul class="list-group list-group-flush">' +
    liste.map(function (a) {
      return '<li class="list-group-item d-flex justify-content-between"><span>' + esc(a.ref) + ' - ' + esc(a.titre) +
             '</span><strong>' + esc(a.stock) + ' (seuil ' + esc(a.seuil) + ')</strong></li>';
    }).join("") + '</ul></div>';
}

function rendre(e) {
  let h = "";
  if (e.message && e.message.texte) {
    const t = e.message.type === "warning" ? "warning" : "info";
    h += '<div class="alert alert-' + t + ' grand">' + esc(e.message.texte) + '</div>';
  }

  if (!e.employe) {
    h += '<div class="card text-center p-5"><div class="display-6">Passez votre badge</div>' +
         '<p class="text-muted mt-3 mb-0">Identifiez-vous avec votre tag NFC pour ajouter ou retirer des pieces.</p></div>';
    zone.innerHTML = h;
    return;
  }

  h += '<div class="d-flex justify-content-between align-items-center mb-3">' +
       '<h3 class="mb-0">Bonjour ' + esc(e.employe.nom) + '</h3>' +
       '<button class="btn btn-outline-secondary" onclick="deconnexion()">Se deconnecter</button></div>';

  if (e.resultat) {
    const r = e.resultat;
    const verbe = r.type === "ENTREE" ? "Entree" : "Sortie";
    h += '<div class="alert alert-success grand">' + verbe + ' de <strong>' + esc(r.quantite) + '</strong> ' + esc(r.unite) +
         ' : ' + esc(r.titre) + ' (' + esc(r.ref) + ')<br>Stock : ' + esc(r.avant) + ' &rarr; <strong>' + esc(r.apres) +
         '</strong> &nbsp; <small class="text-muted">enregistre par ' + esc(r.employe) + ' a ' + esc(r.heure) + '</small></div>';
    if (r.alerte) {
      h += '<div class="alert alert-danger grand pulse"><strong>ALERTE :</strong> ' +
           (r.franchi ? 'le seuil minimum est franchi' : 'le stock est toujours sous le seuil') +
           ' pour ' + esc(r.titre) + ' (stock ' + esc(r.apres) + ', seuil ' + esc(r.seuil) + ').</div>';
    }
  }

  if (e.produit) {
    const p = e.produit;
    const bas = p.stock <= p.seuil;
    mode = null;
    h += '<div class="card mb-3"><div class="card-body">' +
         '<h4>' + esc(p.titre) + ' <small class="text-muted">' + esc(p.ref) + '</small></h4>' +
         '<p class="grand mb-1">Stock : <strong>' + esc(p.stock) + '</strong> ' + esc(p.unite) +
         (bas ? ' <span class="badge bg-danger">sous le seuil</span>' : '') + '</p>' +
         '<p class="text-muted">Seuil minimum : ' + esc(p.seuil) + (p.position ? ' &middot; Position : ' + esc(p.position) : '') + '</p>' +
         '<div class="row g-2 mb-3">' +
         '<div class="col-6"><button id="b-ENTREE" class="btn btn-outline-success btn-lg w-100" onclick="choisir(\'ENTREE\')">+ Ajouter</button></div>' +
         '<div class="col-6"><button id="b-SORTIE" class="btn btn-outline-danger btn-lg w-100" onclick="choisir(\'SORTIE\')">- Retirer</button></div></div>' +
         '<label class="form-label">Quantite</label>' +
         '<input id="qte" type="number" min="1" value="1" class="form-control form-control-lg mb-3">' +
         '<div id="erreur" class="text-danger mb-2"></div>' +
         '<button class="btn btn-primary btn-lg" onclick="valider()">Valider</button> ' +
         '<button class="btn btn-link" onclick="annuler()">Annuler</button>' +
         '</div></div>';
  } else {
    h += '<div class="card text-center p-4"><div class="grand">Passez le tag d\'une piece</div></div>';
  }
  zone.innerHTML = h;
}

function choisir(m) {
  mode = m;
  document.getElementById("b-ENTREE").className = "btn btn-lg w-100 " + (m === "ENTREE" ? "btn-success" : "btn-outline-success");
  document.getElementById("b-SORTIE").className = "btn btn-lg w-100 " + (m === "SORTIE" ? "btn-danger" : "btn-outline-danger");
  document.getElementById("erreur").textContent = "";
}

async function valider() {
  const err = document.getElementById("erreur");
  if (!mode) { err.textContent = "Choisis d'abord Ajouter ou Retirer."; return; }
  const r = await fetch("/api/mouvement", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({type: mode, quantite: document.getElementById("qte").value})
  });
  const d = await r.json();
  if (!r.ok) { err.textContent = d.message || "Erreur."; return; }
  sonder();
}
async function annuler() { await fetch("/api/annuler", {method: "POST"}); sonder(); }
async function deconnexion() { await fetch("/api/deconnexion", {method: "POST"}); sonder(); }

async function sonder() {
  try {
    const r = await fetch("/api/etat");
    const e = await r.json();
    if (e.version !== derniereVersion) { derniereVersion = e.version; rendre(e); }
    rendreAlertes(e.alertes || []);
  } catch (x) { /* serveur injoignable : on reessaie */ }
}
setInterval(sonder, 1000);
sonder();
</script>
{% endraw %}""")


@app.route("/historique")
def historique():
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("""
                SELECT date_mouvement, employe_nom, ref_product, titre, type_mouvement,
                       quantite, stock_avant, stock_apres
                FROM mouvements ORDER BY id DESC LIMIT 100
            """)
            lignes = cur.fetchall()
    except pymysql.MySQLError as erreur:
        lignes = []
        flash(f"Erreur : {erreur} (as-tu execute ajout_poste_stock.sql ?)")
    finally:
        cnx.close()

    return page("""
    <h3>Historique des mouvements</h3>
    <table class="table table-striped">
      <thead><tr><th>Date</th><th>Employe</th><th>Produit</th><th>Mouvement</th><th>Quantite</th><th>Stock</th></tr></thead>
      <tbody>
      {% for date, emp, ref, titre, type, q, avant, apres in lignes %}
        <tr><td>{{ date }}</td><td>{{ emp or '-' }}</td><td>{{ ref }} - {{ titre or '' }}</td>
            <td>{% if type == 'ENTREE' %}<span class="badge bg-success">Entree</span>{% else %}<span class="badge bg-danger">Sortie</span>{% endif %}</td>
            <td>{{ q }}</td><td>{{ avant }} &rarr; {{ apres }}</td></tr>
      {% else %}
        <tr><td colspan="6" class="text-muted">Aucun mouvement pour l'instant.</td></tr>
      {% endfor %}
      </tbody>
    </table>
    """, lignes=lignes)


@app.route("/tags", methods=["GET", "POST"])
def tags():
    """Associer un tag NFC (UID) a un produit OU a un employe (badge)."""
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            if request.method == "POST":
                uid = request.form["uid"].strip().upper()
                genre, _, ref = request.form["cible"].partition(":")
                try:
                    # un UID ne peut designer qu'une seule chose
                    cur.execute("UPDATE products SET rfid_tag = NULL WHERE rfid_tag = %s", (uid,))
                    cur.execute("UPDATE rsmagasin SET rfid_badge = NULL WHERE rfid_badge = %s", (uid,))
                    if genre == "p":
                        cur.execute("UPDATE products SET rfid_tag = %s WHERE ref = %s", (uid, ref))
                    else:
                        cur.execute("UPDATE rsmagasin SET rfid_badge = %s WHERE ref = %s", (uid, ref))
                    cnx.commit()
                    if DERNIER_INCONNU["uid"] == uid:
                        DERNIER_INCONNU["uid"] = None
                    flash(f"Tag {uid} associe ({'produit' if genre == 'p' else 'employe'} {ref}).")
                except pymysql.MySQLError as erreur:
                    cnx.rollback()
                    flash(f"Erreur : {erreur}")
                return redirect(url_for("tags"))

            cur.execute("SELECT ref, title, rfid_tag FROM products ORDER BY ref")
            produits = cur.fetchall()
            cur.execute("SELECT ref, name, rfid_badge FROM rsmagasin ORDER BY name")
            employes = cur.fetchall()
    finally:
        cnx.close()

    return page("""
    <h3>Tags NFC</h3>
    <form method="post" class="card card-body mb-4">
      <div class="row g-3 align-items-end">
        <div class="col-md-4">
          <label class="form-label">UID du tag
            {% if inconnu.uid %}<span class="text-muted">(dernier scan inconnu a {{ inconnu.date }})</span>{% endif %}
          </label>
          <input name="uid" class="form-control" value="{{ inconnu.uid or '' }}" placeholder="scanne un tag puis recharge la page" required>
        </div>
        <div class="col-md-5">
          <label class="form-label">Associer a</label>
          <select name="cible" class="form-select">
            <optgroup label="Employes (badge)">
              {% for ref, nom, badge in employes %}<option value="e:{{ ref }}">{{ nom }}</option>{% endfor %}
            </optgroup>
            <optgroup label="Produits (piece)">
              {% for ref, nom, tag in produits %}<option value="p:{{ ref }}">{{ ref }} - {{ nom }}</option>{% endfor %}
            </optgroup>
          </select>
        </div>
        <div class="col-md-3"><button class="btn btn-primary w-100">Associer</button></div>
      </div>
    </form>
    <div class="row">
      <div class="col-md-5"><h5>Employes</h5>
        <table class="table table-sm table-striped"><thead><tr><th>Employe</th><th>Badge</th></tr></thead><tbody>
        {% for ref, nom, badge in employes %}<tr><td>{{ nom }}</td><td>{{ badge or '-' }}</td></tr>{% endfor %}
        </tbody></table></div>
      <div class="col-md-7"><h5>Produits</h5>
        <table class="table table-sm table-striped"><thead><tr><th>Reference</th><th>Produit</th><th>Tag NFC</th></tr></thead><tbody>
        {% for ref, nom, tag in produits %}<tr><td>{{ ref }}</td><td>{{ nom }}</td><td>{{ tag or '-' }}</td></tr>{% endfor %}
        </tbody></table></div>
    </div>
    """, produits=produits, employes=employes, inconnu=DERNIER_INCONNU)


if __name__ == "__main__":
    # host="0.0.0.0" : l'ESP32 (meme reseau WiFi) doit pouvoir joindre l'application
    app.run(host="0.0.0.0", port=5000, debug=True)