"""
Interface de commandes RFID
- Superviseur : cree un ordre (liste de produits + quantites) pour un employe
- Employe     : voit sa liste, clique "Demarrer" -> les produits s'allument dans le magasin
                puis clique "Pris" pour chaque ligne -> sortie de stock + extinction

Installation :  pip install flask pymysql python-dotenv
Lancement    :  python app.py   puis ouvrir http://127.0.0.1:5000
"""
import os
from flask import Flask, request, redirect, url_for, render_template_string, flash
import pymysql

app = Flask(__name__)
app.secret_key = "change-moi"


# ---------------------------------------------------------------
# Base de donnees (Aiven)
# Les identifiants sont lus dans le fichier .env (voir .env.example)
# ---------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, ".env"))
except ImportError:
    pass  # sans python-dotenv, on utilise les variables d'environnement du terminal


def connecter_bdd():
    manquantes = [
        v for v in ("AIVEN_HOST", "AIVEN_USER", "AIVEN_PASSWORD", "AIVEN_CA_CERT")
        if not os.environ.get(v)
    ]
    if manquantes:
        raise RuntimeError(
            "Variables manquantes : " + ", ".join(manquantes)
            + " (cree le fichier .env a partir de .env.example)"
        )

    ca = os.environ["AIVEN_CA_CERT"]
    if not os.path.isabs(ca):
        ca = os.path.join(BASE_DIR, ca)  # chemin relatif a app.py

    return pymysql.connect(
        host=os.environ["AIVEN_HOST"],
        port=int(os.environ.get("AIVEN_PORT", "18473")),
        user=os.environ["AIVEN_USER"],
        password=os.environ["AIVEN_PASSWORD"],
        database=os.environ.get("AIVEN_DATABASE", "defaultdb"),
        charset="utf8mb4",
        ssl_ca=ca,
        ssl_verify_cert=True,
        ssl_verify_identity=True,
        connect_timeout=10,
    )


# ---------------------------------------------------------------
# Commande du magasin (LED / allumage)
# A ADAPTER selon la facon dont ton magasin est programme
# ---------------------------------------------------------------
def allumer(produits, actif=True):
    """
    produits : liste de tuples (reference, rfid_tag)
    actif    : True = allumer, False = eteindre
    """
    for reference, rfid_tag in produits:
        print(f"[MAGASIN] {'ALLUMER' if actif else 'ETEINDRE'} {reference} (tag {rfid_tag})")
        # --- Option 1 : port serie (Arduino / ESP32) ---
        # import serial
        # with serial.Serial("COM3", 9600, timeout=1) as s:
        #     s.write(f"{'ON' if actif else 'OFF'}:{rfid_tag}\n".encode())
        #
        # --- Option 2 : MQTT ---
        # import paho.mqtt.publish as publish
        # publish.single(f"magasin/led/{rfid_tag}", "ON" if actif else "OFF", hostname="localhost")
        #
        # --- Option 3 : HTTP ---
        # import requests
        # requests.post("http://IP_DU_MAGASIN/led", json={"tag": rfid_tag, "etat": actif})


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
      <a class="btn btn-outline-light btn-sm" href="{{ url_for('superviseur') }}">Superviseur</a>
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
    return page("""
    <div class="row g-3">
      <div class="col-md-6"><a class="btn btn-primary w-100 p-4" href="{{ url_for('superviseur') }}">Je suis superviseur</a></div>
      <div class="col-md-6"><a class="btn btn-success w-100 p-4" href="{{ url_for('choisir_employe') }}">Je suis employe</a></div>
    </div>
    """)


# ---------- Superviseur ----------
@app.route("/superviseur", methods=["GET", "POST"])
def superviseur():
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            if request.method == "POST":
                employe_id = request.form["employe_id"]
                nom_sup = request.form.get("superviseur", "").strip() or "Superviseur"

                lignes = []
                for cle, valeur in request.form.items():
                    if cle.startswith("qte_") and valeur.strip().isdigit() and int(valeur) > 0:
                        lignes.append((cle[4:], int(valeur)))

                if not lignes:
                    flash("Choisis au moins un produit avec une quantite > 0.")
                    return redirect(url_for("superviseur"))

                cur.execute(
                    "INSERT INTO ordres (employe_id, superviseur) VALUES (%s, %s)",
                    (employe_id, nom_sup),
                )
                ordre_id = cur.lastrowid
                cur.executemany(
                    "INSERT INTO ordre_lignes (ordre_id, reference, quantite) VALUES (%s, %s, %s)",
                    [(ordre_id, ref, q) for ref, q in lignes],
                )
                cnx.commit()
                flash(f"Ordre #{ordre_id} envoye a l'employe.")
                return redirect(url_for("superviseur"))

            cur.execute("SELECT id, nom FROM employes WHERE role = 'EMPLOYE' AND actif = 1 ORDER BY nom")
            employes = cur.fetchall()
            cur.execute("""
                SELECT p.reference, p.nom, p.quantite, p.seuil_minimum, e.code
                FROM produits p LEFT JOIN emplacements e ON e.id = p.emplacement_id
                ORDER BY p.reference
            """)
            produits = cur.fetchall()
            cur.execute("""
                SELECT o.id, e.nom, o.statut, o.date_creation,
                       (SELECT COUNT(*) FROM ordre_lignes WHERE ordre_id = o.id) AS nb,
                       (SELECT COUNT(*) FROM ordre_lignes WHERE ordre_id = o.id AND prepare = 1) AS ok
                FROM ordres o JOIN employes e ON e.id = o.employe_id
                ORDER BY o.id DESC LIMIT 15
            """)
            ordres = cur.fetchall()
    finally:
        cnx.close()

    return page("""
    <h3>Nouvel ordre</h3>
    <form method="post" class="card card-body mb-4">
      <div class="row g-3 mb-3">
        <div class="col-md-6">
          <label class="form-label">Employe</label>
          <select name="employe_id" class="form-select" required>
            {% for id, nom in employes %}<option value="{{ id }}">{{ nom }}</option>{% endfor %}
          </select>
        </div>
        <div class="col-md-6">
          <label class="form-label">Ton nom (superviseur)</label>
          <input name="superviseur" class="form-control">
        </div>
      </div>
      <table class="table table-sm align-middle">
        <thead><tr><th>Reference</th><th>Produit</th><th>Emplacement</th><th>En stock</th><th style="width:120px">Quantite</th></tr></thead>
        <tbody>
        {% for ref, nom, q, seuil, empl in produits %}
          <tr><td>{{ ref }}</td><td>{{ nom }}</td><td>{{ empl or '-' }}</td>
              <td>{{ q }}{% if q <= seuil %} <span class="badge bg-danger">stock bas</span>{% endif %}</td>
              <td><input type="number" min="0" max="{{ q }}" value="0" name="qte_{{ ref }}" class="form-control form-control-sm"></td></tr>
        {% endfor %}
        </tbody>
      </table>
      <button class="btn btn-primary">Envoyer l'ordre</button>
    </form>

    <h3>Derniers ordres</h3>
    <table class="table table-striped">
      <thead><tr><th>#</th><th>Employe</th><th>Statut</th><th>Avancement</th><th>Date</th></tr></thead>
      <tbody>
      {% for id, emp, statut, date, nb, ok in ordres %}
        <tr><td>{{ id }}</td><td>{{ emp }}</td><td>{{ statut }}</td><td>{{ ok }} / {{ nb }}</td><td>{{ date }}</td></tr>
      {% endfor %}
      </tbody>
    </table>
    """, employes=employes, produits=produits, ordres=ordres)


# ---------- Employe ----------
@app.route("/employe")
def choisir_employe():
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("SELECT id, nom FROM employes WHERE role = 'EMPLOYE' AND actif = 1 ORDER BY nom")
            employes = cur.fetchall()
    finally:
        cnx.close()
    return page("""
    <h3>Qui es-tu ?</h3>
    <div class="list-group">
      {% for id, nom in employes %}
        <a class="list-group-item list-group-item-action" href="{{ url_for('espace_employe', employe_id=id) }}">{{ nom }}</a>
      {% endfor %}
    </div>
    """, employes=employes)


@app.route("/employe/<int:employe_id>")
def espace_employe(employe_id):
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("SELECT nom FROM employes WHERE id = %s", (employe_id,))
            emp = cur.fetchone()
            if emp is None:
                return "Employe inconnu", 404

            cur.execute("""
                SELECT id, statut, date_creation FROM ordres
                WHERE employe_id = %s AND statut <> 'TERMINE'
                ORDER BY id
            """, (employe_id,))
            ordres = []
            for oid, statut, date in cur.fetchall():
                cur.execute("""
                    SELECT l.id, l.reference, p.nom, p.rfid_tag, l.quantite, l.prepare, e.code
                    FROM ordre_lignes l
                    JOIN produits p ON p.reference = l.reference
                    LEFT JOIN emplacements e ON e.id = p.emplacement_id
                    WHERE l.ordre_id = %s ORDER BY e.code, l.reference
                """, (oid,))
                ordres.append((oid, statut, date, cur.fetchall()))
    finally:
        cnx.close()

    return page("""
    <h3>Bonjour {{ nom }}</h3>
    {% if not ordres %}<div class="alert alert-secondary">Aucun ordre en cours.</div>{% endif %}
    {% for oid, statut, date, lignes in ordres %}
    <div class="card mb-4">
      <div class="card-header d-flex justify-content-between align-items-center">
        <span>Ordre #{{ oid }} <span class="badge bg-secondary">{{ statut }}</span></span>
        <form method="post" action="{{ url_for('demarrer', ordre_id=oid) }}">
          <input type="hidden" name="employe_id" value="{{ employe_id }}">
          <button class="btn btn-warning btn-sm">Demarrer (allumer les produits)</button>
        </form>
      </div>
      <table class="table mb-0 align-middle">
        <thead><tr><th>Emplacement</th><th>Reference</th><th>Produit</th><th>Tag RFID</th><th>Qte</th><th></th></tr></thead>
        <tbody>
        {% for lid, ref, pnom, tag, q, prepare, empl in lignes %}
          <tr class="{{ 'table-success' if prepare else '' }}">
            <td><strong>{{ empl or '-' }}</strong></td><td>{{ ref }}</td><td>{{ pnom }}</td><td><code>{{ tag or '-' }}</code></td><td>{{ q }}</td>
            <td>
              {% if prepare %}Pris
              {% else %}
              <form method="post" action="{{ url_for('prendre', ligne_id=lid) }}">
                <input type="hidden" name="employe_id" value="{{ employe_id }}">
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
    """, nom=emp[0], ordres=ordres, employe_id=employe_id)


@app.route("/ordre/<int:ordre_id>/demarrer", methods=["POST"])
def demarrer(ordre_id):
    employe_id = request.form["employe_id"]
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("""
                SELECT p.reference, p.rfid_tag
                FROM ordre_lignes l JOIN produits p ON p.reference = l.reference
                WHERE l.ordre_id = %s AND l.prepare = 0
            """, (ordre_id,))
            a_allumer = cur.fetchall()
            cur.execute("UPDATE ordres SET statut = 'EN_COURS' WHERE id = %s", (ordre_id,))
        cnx.commit()
    finally:
        cnx.close()

    allumer(a_allumer, True)
    flash(f"{len(a_allumer)} produit(s) allume(s) dans le magasin.")
    return redirect(url_for("espace_employe", employe_id=employe_id))


@app.route("/ligne/<int:ligne_id>/prendre", methods=["POST"])
def prendre(ligne_id):
    employe_id = request.form["employe_id"]
    cnx = connecter_bdd()
    produit_a_eteindre = None
    try:
        with cnx.cursor() as cur:
            cur.execute("""
                SELECT l.ordre_id, l.reference, l.quantite, l.prepare, p.rfid_tag
                FROM ordre_lignes l JOIN produits p ON p.reference = l.reference
                WHERE l.id = %s FOR UPDATE
            """, (ligne_id,))
            ligne = cur.fetchone()
            if ligne is None or ligne[3] == 1:
                cnx.rollback()
                return redirect(url_for("espace_employe", employe_id=employe_id))

            ordre_id, reference, qte, _, tag = ligne

            # Meme logique que ton script : verrouiller, verifier, mettre a jour, enregistrer
            cur.execute(
                "SELECT quantite FROM produits WHERE reference = %s FOR UPDATE", (reference,)
            )
            stock = cur.fetchone()[0]
            if qte > stock:
                cnx.rollback()
                flash(f"Stock insuffisant pour {reference} (stock : {stock}).")
                return redirect(url_for("espace_employe", employe_id=employe_id))

            cur.execute(
                "UPDATE produits SET quantite = quantite - %s WHERE reference = %s", (qte, reference)
            )
            cur.execute(
                "INSERT INTO mouvements (reference, type_mouvement, quantite) VALUES (%s, 'SORTIE', %s)",
                (reference, qte),
            )
            cur.execute("UPDATE ordre_lignes SET prepare = 1 WHERE id = %s", (ligne_id,))

            cur.execute(
                "SELECT COUNT(*) FROM ordre_lignes WHERE ordre_id = %s AND prepare = 0", (ordre_id,)
            )
            if cur.fetchone()[0] == 0:
                cur.execute("UPDATE ordres SET statut = 'TERMINE' WHERE id = %s", (ordre_id,))

            produit_a_eteindre = [(reference, tag)]
        cnx.commit()
    except pymysql.MySQLError as erreur:
        cnx.rollback()
        flash(f"Erreur de base de donnees : {erreur}")
    finally:
        cnx.close()

    if produit_a_eteindre:
        allumer(produit_a_eteindre, False)
    return redirect(url_for("espace_employe", employe_id=employe_id))


if __name__ == "__main__":
    app.run(debug=True)