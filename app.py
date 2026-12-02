"""
Application Magasin RFID
- Poste de stock : badge employé -> tag produit -> ajouter / retirer
- Commandes      : le superviseur crée une commande, le magasinier la prépare
- Historique     : journal de tous les mouvements de stock
- Tags NFC       : association des UID aux produits et aux employés

Structure :
    app.py          logique (routes, base de données, API pour l'ESP32)
    templates/      pages HTML (Jinja2)
    static/css/     feuille de style (thème sombre)
    static/js/      script de l'écran du poste de stock

Installation :  pip install -r requirements.txt
Lancement    :  python app.py   puis ouvrir http://127.0.0.1:5000
"""
import os
import threading
import time
from datetime import datetime

from flask import Flask, request, redirect, url_for, render_template, flash, jsonify
import pymysql

from db import connecter_bdd

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-moi")

BACS = ["Red", "Blue", "Gris"]


def stock_faible(restant, seuil):
    # seuil = colonne products.seuil_minimum
    return restant <= (seuil or 0)


# ---------------------------------------------------------------
# Commande du magasin (LED / allumage)
# A ADAPTER selon la façon dont ton magasin est programmé
# ---------------------------------------------------------------
def allumer(produits, actif=True):
    """
    produits : liste de tuples (ref, line_col)   ex : ("ref004", "1,4")
    actif    : True = allumer, False = éteindre
    """
    for ref, line_col in produits:
        print(f"[MAGASIN] {'ALLUMER' if actif else 'ETEINDRE'} {ref} (position {line_col})")
        # --- Option 1 : port série (Arduino / ESP32) ---
        # import serial
        # with serial.Serial("COM3", 9600, timeout=1) as s:
        #     s.write(f"{'ON' if actif else 'OFF'}:{line_col}\n".encode())
        #
        # --- Option 2 : MQTT ---
        # import paho.mqtt.publish as publish
        # publish.single(f"magasin/led/{line_col}", "ON" if actif else "OFF", hostname="localhost")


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
                    flash("Choisissez au moins un produit avec une quantité supérieure à 0.")
                    return redirect(url_for("superviseur"))

                cur.execute("SELECT name FROM rsmagasin WHERE ref = %s", (magasinier_ref,))
                mag = cur.fetchone()
                if mag is None:
                    flash("Employé inconnu.")
                    return redirect(url_for("superviseur"))

                cur.execute("SELECT 1 FROM commande_list WHERE ref = %s", (ref_cmd,))
                if cur.fetchone():
                    flash(f"La référence de commande « {ref_cmd} » existe déjà.")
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
                flash(f"Commande {ref_cmd} envoyée à {mag[0]}.")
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

    return render_template("superviseur.html", clients=clients, magasiniers=magasiniers,
                           produits=produits, commandes=commandes, bacs=BACS)


# ---------- Employé (magasinier) ----------
@app.route("/employe")
def choisir_employe():
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("SELECT ref, name FROM rsmagasin ORDER BY name")
            employes = cur.fetchall()
    finally:
        cnx.close()
    return render_template("choisir_employe.html", employes=employes)


@app.route("/employe/<emp_ref>")
def espace_employe(emp_ref):
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("SELECT name FROM rsmagasin WHERE ref = %s", (emp_ref,))
            emp = cur.fetchone()
            if emp is None:
                return "Employé inconnu", 404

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

    return render_template("employe.html", nom=emp[0], commandes=commandes, emp_ref=emp_ref)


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
    flash(f"{len(a_allumer)} produit(s) allumé(s) dans le magasin.")
    return redirect(url_for("espace_employe", emp_ref=emp_ref))


def valider_ligne(cur, ligne_id):
    """
    Marque une ligne de commande comme prise et décrémente le stock.
    Retourne (code, message, [(ref, line_col)]) avec code : ok / deja / stock / inconnu.
    Ne fait PAS le commit : c'est à l'appelant de le faire si code == "ok".
    """
    cur.execute("""
        SELECT ref_command, ref_product, quantity, COALESCE(state, 0)
        FROM commande WHERE id = %s FOR UPDATE
    """, (ligne_id,))
    ligne = cur.fetchone()
    if ligne is None or ligne[3] == 1:
        return "deja", "Ligne déjà prise ou introuvable.", []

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
        flash(f"Erreur de base de données : {erreur}")
    finally:
        cnx.close()

    if a_eteindre:
        allumer(a_eteindre, False)
    return redirect(url_for("espace_employe", emp_ref=emp_ref))


# ---------------------------------------------------------------
# POSTE DE STOCK : badge employé -> tag produit -> ajouter / retirer
# L'ESP32 envoie chaque UID lu à /api/scan ; l'écran /poste affiche l'état.
# Rien n'est possible tant qu'un badge employé n'a pas été scanné.
# ---------------------------------------------------------------
SESSION_TIMEOUT = 120          # secondes sans activité avant déconnexion automatique
VERROU = threading.Lock()
POSTE = {
    "version": 0,
    "employe": None,     # {"ref", "nom"}
    "produit": None,     # {"ref", "titre", "stock", "seuil", "unite", "position"}
    "resultat": None,    # dernier mouvement enregistré
    "message": None,     # {"texte", "type"}
    "activite": 0.0,
}
DERNIER_INCONNU = {"uid": None, "date": None}


def _maj(message=None, type_message="info"):
    """Incrémente la version (l'écran se redessine) et fixe le message affiché."""
    POSTE["version"] += 1
    POSTE["message"] = {"texte": message, "type": type_message} if message else None


def _expirer_si_besoin():
    """Déconnecte l'employé après SESSION_TIMEOUT. A appeler avec VERROU pris."""
    if POSTE["employe"] and time.time() - POSTE["activite"] > SESSION_TIMEOUT:
        POSTE.update(employe=None, produit=None, resultat=None)
        _maj("Session expirée : passez votre badge.", "info")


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

            # 1) Badge d'un employé ?
            cur.execute("SELECT ref, name FROM rsmagasin WHERE rfid_badge = %s", (uid,))
            emp = cur.fetchone()
            if emp:
                if POSTE["employe"] and POSTE["employe"]["ref"] == emp[0]:
                    POSTE.update(employe=None, produit=None, resultat=None)
                    _maj(f"À bientôt {emp[1]} !", "info")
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
            _maj(f"Tag inconnu ({uid}). Associez-le dans la page Tags NFC.", "warning")
            return jsonify(status="tag_inconnu", uid=uid), 404
    except pymysql.MySQLError as erreur:
        return jsonify(status="erreur", message=str(erreur)), 500
    finally:
        cnx.close()


@app.route("/api/etat")
def api_etat():
    """État du poste, lu toutes les secondes par la page /poste."""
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
        return jsonify(status="erreur", message="Choisissez Ajouter ou Retirer et une quantité supérieure à 0."), 400

    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur, VERROU:
            _expirer_si_besoin()
            if POSTE["employe"] is None:
                return jsonify(status="badge_requis", message="Passez votre badge."), 403
            if POSTE["produit"] is None:
                return jsonify(status="produit_requis", message="Passez le tag d'une pièce."), 409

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
        _maj("Session fermée.", "info")
    return jsonify(status="ok")


@app.route("/poste")
def poste():
    # Toute la mise en page est dans templates/poste.html et static/js/poste.js
    return render_template("poste.html")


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
        flash(f"Erreur : {erreur} (as-tu exécuté ajout_poste_stock.sql ?)")
    finally:
        cnx.close()

    return render_template("historique.html", lignes=lignes)


@app.route("/tags", methods=["GET", "POST"])
def tags():
    """Associer un tag NFC (UID) à un produit OU à un employé (badge)."""
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            if request.method == "POST":
                uid = request.form["uid"].strip().upper()
                genre, _, ref = request.form["cible"].partition(":")
                try:
                    # un UID ne peut désigner qu'une seule chose
                    cur.execute("UPDATE products SET rfid_tag = NULL WHERE rfid_tag = %s", (uid,))
                    cur.execute("UPDATE rsmagasin SET rfid_badge = NULL WHERE rfid_badge = %s", (uid,))
                    if genre == "p":
                        cur.execute("UPDATE products SET rfid_tag = %s WHERE ref = %s", (uid, ref))
                    else:
                        cur.execute("UPDATE rsmagasin SET rfid_badge = %s WHERE ref = %s", (uid, ref))
                    cnx.commit()
                    if DERNIER_INCONNU["uid"] == uid:
                        DERNIER_INCONNU["uid"] = None
                    flash(f"Tag {uid} associé ({'produit' if genre == 'p' else 'employé'} {ref}).")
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

    return render_template("tags.html", produits=produits, employes=employes, inconnu=DERNIER_INCONNU)


if __name__ == "__main__":
    # host="0.0.0.0" : l'ESP32 (même réseau WiFi) doit pouvoir joindre l'application
    app.run(host="0.0.0.0", port=5000, debug=True)
