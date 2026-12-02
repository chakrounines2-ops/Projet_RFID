"""
Application Magasin RFID
L'interface reste verrouillée tant qu'un employé n'a pas passé son badge.
Les onglets dépendent ensuite de son rôle (colonne rsmagasin.role) :
- technicien  : poste de stock (ajouter / retirer), son historique, ses commandes
- superviseur : poste de stock, historique de tous les employés,
                affectation des commandes, tags NFC
Un tag inconnu scanné par un employé connecté propose de créer le produit
et de lui attribuer un emplacement libre du magasin.

Structure :
    app.py          logique (routes, base de données, API pour l'ESP32)
    templates/      pages HTML (Jinja2)
    static/css/     feuille de style (thème sombre)
    static/js/      script de l'écran du poste de stock

Installation :  pip install -r requirements.txt
Lancement    :  python app.py   puis ouvrir http://127.0.0.1:5000
"""
import os
import re
import smtplib
import threading
import time
from datetime import datetime
from email.message import EmailMessage
from functools import wraps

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
# Email d'alerte au superviseur quand un produit passe sous son seuil minimum.
# Paramètres dans .env (voir env.example) :
#   SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD  (compte qui envoie)
#   ALERTE_EMAIL : destinataires séparés par des virgules ; si vide, les emails
#                  des superviseurs de la table rsmagasin sont utilisés.
# Sans SMTP_USER, l'alerte est seulement affichée dans le terminal.
# ---------------------------------------------------------------
def _destinataires_alerte():
    fixes = [e.strip() for e in os.environ.get("ALERTE_EMAIL", "").split(",") if e.strip()]
    if fixes:
        return fixes
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("SELECT email FROM rsmagasin WHERE role = 'superviseur' AND email <> ''")
            return [r[0] for r in cur.fetchall()]
    finally:
        cnx.close()


def _envoyer_alerte(ref, titre, stock, seuil, employe):
    sujet = f"[Magasin RFID] Stock bas : {titre} ({ref})"
    corps = (f"Le produit {titre} (référence {ref}) vient de passer sous son seuil minimum.\n\n"
             f"Stock restant : {stock}\nSeuil minimum : {seuil}\n"
             f"Dernière sortie par : {employe}\n"
             f"Date : {datetime.now().strftime('%d/%m/%Y %H:%M')}\n\n"
             f"Pensez à réapprovisionner ce produit.")
    utilisateur = os.environ.get("SMTP_USER", "")
    try:
        destinataires = _destinataires_alerte()
        if not utilisateur or not destinataires:
            print(f"[ALERTE STOCK] {sujet} (email non envoyé : SMTP_USER ou destinataire manquant)")
            return
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = sujet, utilisateur, ", ".join(destinataires)
        msg.set_content(corps)
        with smtplib.SMTP(os.environ.get("SMTP_HOST", "smtp.gmail.com"),
                          int(os.environ.get("SMTP_PORT", "587")), timeout=15) as smtp:
            smtp.starttls()
            smtp.login(utilisateur, os.environ.get("SMTP_PASSWORD", ""))
            smtp.send_message(msg)
        print(f"[ALERTE STOCK] Email envoyé à {', '.join(destinataires)} : {sujet}")
    except Exception as erreur:   # un email raté ne doit jamais bloquer le magasin
        print(f"[ALERTE STOCK] Échec de l'envoi de l'email : {erreur}")


def alerter_stock_bas(ref, titre, stock, seuil, employe):
    """Envoie l'email en arrière-plan pour ne pas ralentir l'écran du poste."""
    threading.Thread(target=_envoyer_alerte, args=(ref, titre, stock, seuil, employe),
                     daemon=True).start()


# ---------------------------------------------------------------
# Emplacements du magasin : grille de positions "ligne,colonne" (ex : "1,4")
# A ADAPTER à la taille réelle du magasin (ou via .env).
# La grille s'agrandit automatiquement si un produit existant est hors limites.
# ---------------------------------------------------------------
MAGASIN_LIGNES = int(os.environ.get("MAGASIN_LIGNES", "5"))
MAGASIN_COLONNES = int(os.environ.get("MAGASIN_COLONNES", "10"))


def _normaliser_position(pos):
    """'1, 4' -> (1, 4) ; None si le format n'est pas 'ligne,colonne'."""
    m = re.fullmatch(r"\s*(\d+)\s*[,;-]\s*(\d+)\s*", str(pos or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def emplacements_libres(cur):
    """Liste des positions 'ligne,colonne' qui ne sont occupées par aucun produit."""
    cur.execute("SELECT line_col FROM products WHERE line_col IS NOT NULL AND line_col <> ''")
    occupees = {p for p in (_normaliser_position(r[0]) for r in cur.fetchall()) if p}
    lignes = max([MAGASIN_LIGNES] + [l for l, _ in occupees])
    colonnes = max([MAGASIN_COLONNES] + [c for _, c in occupees])
    return [f"{l},{c}" for l in range(1, lignes + 1) for c in range(1, colonnes + 1)
            if (l, c) not in occupees]


# ---------------------------------------------------------------
# Rôles et contrôle d'accès
# ---------------------------------------------------------------
ROLES = ("technicien", "superviseur")
SCHEMA_OK = False


def assurer_schema():
    """Ajoute la colonne rsmagasin.role si elle n'existe pas (une seule fois)."""
    global SCHEMA_OK
    if SCHEMA_OK:
        return
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("""
                SELECT COUNT(*) FROM information_schema.columns
                WHERE table_schema = DATABASE() AND table_name = 'rsmagasin' AND column_name = 'role'
            """)
            if cur.fetchone()[0] == 0:
                cur.execute("""
                    ALTER TABLE rsmagasin
                    ADD COLUMN role ENUM('technicien','superviseur') NOT NULL DEFAULT 'technicien'
                """)
                cnx.commit()
                print("[BDD] Colonne rsmagasin.role ajoutée (tous les employés sont techniciens).")
            cur.execute("SELECT COUNT(*) FROM rsmagasin WHERE role = 'superviseur'")
            if cur.fetchone()[0] == 0:
                print("[BDD] ATTENTION : aucun superviseur. Dans phpMyAdmin :\n"
                      "      UPDATE rsmagasin SET role = 'superviseur' WHERE ref = '<ref>';")
        SCHEMA_OK = True
    finally:
        cnx.close()


# Pages accessibles sans badge : l'écran d'attente du poste et l'API de l'ESP32.
ENDPOINTS_PUBLICS = {"static", "favicon", "accueil", "poste", "api_scan", "api_etat", "api_session",
                     "api_mouvement", "api_annuler", "api_deconnexion", "api_nouveau_produit"}


def employe_connecte():
    with VERROU:
        _expirer_si_besoin()
        return dict(POSTE["employe"]) if POSTE["employe"] else None


@app.before_request
def verrou_interface():
    try:
        assurer_schema()
    except pymysql.MySQLError:
        pass  # la page affichera l'erreur de connexion elle-même
    if request.endpoint in ENDPOINTS_PUBLICS:
        return None
    with VERROU:
        _expirer_si_besoin()
        if POSTE["employe"] is None:
            return redirect(url_for("poste"))
        POSTE["activite"] = time.time()   # naviguer dans l'interface compte comme une activité
    return None


def role_requis(role):
    def decorateur(vue):
        @wraps(vue)
        def enveloppe(*args, **kwargs):
            emp = employe_connecte()
            if emp is None:
                return redirect(url_for("poste"))
            if emp["role"] != role:
                flash("Cette page est réservée au " + role + ".")
                return redirect(url_for("poste"))
            return vue(*args, **kwargs)
        return enveloppe
    return decorateur


@app.context_processor
def injecter_employe():
    return {"employe": employe_connecte(), "cmd_version": POSTE["cmd_version"]}


# ---------------------------------------------------------------
# Pages
# ---------------------------------------------------------------
@app.route("/favicon.ico")
def favicon():
    # Les navigateurs demandent /favicon.ico même sur les pages sans balise <link rel="icon">.
    return app.send_static_file("favicon.svg")


@app.route("/")
def accueil():
    return redirect(url_for("poste"))


# ---------- Superviseur : affecter des commandes ----------
@app.route("/superviseur", methods=["GET", "POST"])
@role_requis("superviseur")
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

                cur.execute("SELECT name FROM rsmagasin WHERE ref = %s AND role = 'technicien'",
                            (magasinier_ref,))
                mag = cur.fetchone()
                if mag is None:
                    flash("Technicien inconnu.")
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
            cur.execute("SELECT ref, name FROM rsmagasin WHERE role = 'technicien' ORDER BY name")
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


# ---------- Technicien : les commandes que le superviseur lui a affectées ----------
def _commande_du_technicien(cur, liste_id, emp):
    """True si la commande liste_id est affectée à l'employé connecté."""
    cur.execute("""
        SELECT 1 FROM commande_list
        WHERE id = %s AND (ref_rsmagasin = %s OR rsmagasin = %s)
    """, (liste_id, emp["ref"], emp["nom"]))
    return cur.fetchone() is not None


@app.route("/mes-commandes")
@role_requis("technicien")
def mes_commandes():
    emp = employe_connecte()
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("""
                SELECT id, ref, client, time FROM commande_list
                WHERE (ref_rsmagasin = %s OR rsmagasin = %s)
                  AND (state_command IS NULL OR state_command <> 1)
                ORDER BY id
            """, (emp["ref"], emp["nom"]))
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

    with VERROU:
        active = POSTE["commande_active"]
        info_scan = POSTE["info_scan"]
    return render_template("employe.html", nom=emp["nom"], commandes=commandes,
                           active_id=active["id"] if active else None, info_scan=info_scan)


@app.route("/commande/<int:liste_id>/demarrer", methods=["POST"])
@role_requis("technicien")
def demarrer(liste_id):
    emp = employe_connecte()
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            if not _commande_du_technicien(cur, liste_id, emp):
                flash("Cette commande ne vous est pas affectée.")
                return redirect(url_for("mes_commandes"))
            cur.execute("SELECT ref FROM commande_list WHERE id = %s", (liste_id,))
            cref = cur.fetchone()[0]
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

    # Mode préparation : chaque produit scanné ensuite est retiré de cette commande.
    with VERROU:
        POSTE["commande_active"] = {"id": liste_id, "ref": cref}
        POSTE["info_scan"] = {"texte": f"Préparation de la commande {cref} : scannez chaque produit "
                                       f"au moment où vous le prenez.", "type": "info"}
        POSTE["activite"] = time.time()
    allumer(a_allumer, True)
    return redirect(url_for("mes_commandes"))


@app.route("/commande/arreter", methods=["POST"])
@role_requis("technicien")
def arreter_preparation():
    """Quitte le mode préparation : les scans redeviennent des ajouts / retraits libres."""
    with VERROU:
        POSTE.update(commande_active=None, info_scan=None)
    return redirect(url_for("mes_commandes"))


def _prendre_par_scan(cur, cnx, ref_produit):
    """
    Appelé (VERROU pris) quand un technicien en préparation scanne un produit.
    Retourne (code HTTP, statut, a_eteindre, alertes).
    """
    emp, active = POSTE["employe"], POSTE["commande_active"]
    cur.execute("""
        SELECT id FROM commande
        WHERE ref_command = %s AND ref_product = %s AND COALESCE(state, 0) = 0
        ORDER BY id LIMIT 1
    """, (active["ref"], ref_produit))
    ligne = cur.fetchone()
    POSTE["cmd_version"] += 1
    POSTE["activite"] = time.time()
    if ligne is None:
        POSTE["info_scan"] = {"texte": f"{ref_produit} ne fait pas partie de la commande {active['ref']} "
                                       f"(ou a déjà été pris).", "type": "bad"}
        return 409, "hors_commande", [], []

    alertes = []
    code, message, a_eteindre = valider_ligne(cur, ligne[0], emp, alertes)
    if code != "ok":
        cnx.rollback()
        POSTE["info_scan"] = {"texte": message, "type": "bad"}
        return 409, code, [], []
    cnx.commit()

    cur.execute("SELECT COUNT(*) FROM commande WHERE ref_command = %s AND COALESCE(state, 0) = 0",
                (active["ref"],))
    restant = cur.fetchone()[0]
    if restant == 0:
        POSTE["commande_active"] = None
        POSTE["info_scan"] = {"texte": f"{message} Commande {active['ref']} terminée.", "type": "ok"}
    else:
        POSTE["info_scan"] = {"texte": f"{message} Encore {restant} produit(s) à prendre.", "type": "ok"}
    return 200, "ligne_prise", a_eteindre, alertes


def valider_ligne(cur, ligne_id, emp, alertes=None):
    """
    Marque une ligne de commande comme prise, décrémente le stock et enregistre
    la sortie dans l'historique (table mouvements) au nom de l'employé emp.
    Si le seuil minimum est franchi, ajoute (ref, titre, stock, seuil, employé) à alertes.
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
        "SELECT quantite_final_restant, line_col, title, seuil_minimum FROM products WHERE ref = %s FOR UPDATE",
        (ref_produit,),
    )
    produit = cur.fetchone()
    if produit is None:
        return "inconnu", f"Produit {ref_produit} introuvable.", []

    stock, line_col, titre, seuil = (produit[0] or 0), produit[1], produit[2], (produit[3] or 0)
    qte = qte or 0
    if qte > stock:
        return "stock", f"Stock insuffisant pour {ref_produit} (stock : {stock}).", []
    if alertes is not None and stock > seuil >= stock - qte:
        # seuil franchi : l'appelant enverra l'email après le commit
        alertes.append((ref_produit, titre, stock - qte, seuil, emp["nom"]))

    cur.execute(
        "UPDATE products SET quantite_final_restant = %s WHERE ref = %s",
        (stock - qte, ref_produit),
    )
    cur.execute("UPDATE commande SET state = 1 WHERE id = %s", (ligne_id,))
    # Trace la sortie dans l'historique, comme pour une sortie faite au poste de stock.
    cur.execute("""
        INSERT INTO mouvements
          (ref_product, titre, employe_ref, employe_nom, type_mouvement, quantite, stock_avant, stock_apres)
        VALUES (%s, %s, %s, %s, 'SORTIE', %s, %s, %s)
    """, (ref_produit, titre, emp["ref"], emp["nom"], qte, stock, stock - qte))

    cur.execute(
        "SELECT COUNT(*) FROM commande WHERE ref_command = %s AND COALESCE(state, 0) = 0",
        (ref_cmd,),
    )
    if cur.fetchone()[0] == 0:
        cur.execute("UPDATE commande_list SET state_command = 1 WHERE ref = %s", (ref_cmd,))

    return "ok", f"{ref_produit} pris ({qte}).", [(ref_produit, line_col)]


@app.route("/ligne/<int:ligne_id>/prendre", methods=["POST"])
@role_requis("technicien")
def prendre(ligne_id):
    emp = employe_connecte()
    cnx = connecter_bdd()
    a_eteindre, alertes = [], []
    try:
        with cnx.cursor() as cur:
            cur.execute("""
                SELECT cl.id FROM commande c JOIN commande_list cl ON cl.ref = c.ref_command
                WHERE c.id = %s
            """, (ligne_id,))
            liste = cur.fetchone()
            if liste is None or not _commande_du_technicien(cur, liste[0], emp):
                flash("Cette commande ne vous est pas affectée.")
                return redirect(url_for("mes_commandes"))
            code, message, a_eteindre = valider_ligne(cur, ligne_id, emp, alertes)
        if code == "ok":
            cnx.commit()
            for alerte in alertes:
                alerter_stock_bas(*alerte)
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
    return redirect(url_for("mes_commandes"))


# ---------------------------------------------------------------
# POSTE DE STOCK : badge employé -> tag produit -> ajouter / retirer
# L'ESP32 envoie chaque UID lu à /api/scan ; l'écran /poste affiche l'état.
# Rien n'est possible tant qu'un badge employé n'a pas été scanné.
# ---------------------------------------------------------------
SESSION_TIMEOUT = 120          # secondes sans activité avant déconnexion automatique
VERROU = threading.Lock()
POSTE = {
    "version": 0,
    "employe": None,     # {"ref", "nom", "role"}
    "produit": None,     # {"ref", "titre", "stock", "seuil", "unite", "position"}
    "nouveau": None,     # tag inconnu à enregistrer : {"uid", "emplacements": [...]}
    "resultat": None,    # dernier mouvement enregistré
    "message": None,     # {"texte", "type"}
    "activite": 0.0,
    "commande_active": None,  # commande en préparation (technicien) : {"id", "ref"}
    "info_scan": None,        # retour du dernier scan en préparation : {"texte", "type"}
    "cmd_version": 0,         # change à chaque scan en préparation (la page se recharge)
}
# Valeurs remises à zéro quand la session se ferme ou change d'employé.
FIN_SESSION = {"employe": None, "produit": None, "nouveau": None, "resultat": None,
               "commande_active": None, "info_scan": None}
DERNIER_INCONNU = {"uid": None, "date": None}


def _maj(message=None, type_message="info"):
    """Incrémente la version (l'écran se redessine) et fixe le message affiché."""
    POSTE["version"] += 1
    POSTE["message"] = {"texte": message, "type": type_message} if message else None


def _expirer_si_besoin():
    """Déconnecte l'employé après SESSION_TIMEOUT. A appeler avec VERROU pris."""
    if POSTE["employe"] and time.time() - POSTE["activite"] > SESSION_TIMEOUT:
        POSTE.update(FIN_SESSION)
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
            cur.execute("SELECT ref, name, role FROM rsmagasin WHERE rfid_badge = %s", (uid,))
            emp = cur.fetchone()
            if emp:
                if POSTE["employe"] and POSTE["employe"]["ref"] == emp[0]:
                    POSTE.update(FIN_SESSION)
                    _maj(f"À bientôt {emp[1]} !", "info")
                    return jsonify(status="deconnecte", employe=emp[1]), 200
                role = emp[2] if emp[2] in ROLES else "technicien"
                POSTE.update(FIN_SESSION)
                POSTE.update(employe={"ref": emp[0], "nom": emp[1], "role": role}, activite=time.time())
                _maj()
                return jsonify(status="badge_ok", employe=emp[1], role=role), 200

            # 2) Tag d'un produit ?
            cur.execute("SELECT ref FROM products WHERE rfid_tag = %s", (uid,))
            prod = cur.fetchone()
            if prod:
                if POSTE["employe"] is None:
                    _maj("Passez d'abord votre badge.", "warning")
                    return jsonify(status="badge_requis"), 403
                # Technicien en préparation de commande : le scan retire la pièce de la commande.
                if POSTE["employe"]["role"] == "technicien" and POSTE["commande_active"]:
                    code_http, statut, a_eteindre, alertes = _prendre_par_scan(cur, cnx, prod[0])
                    for alerte in alertes:
                        alerter_stock_bas(*alerte)
                    if a_eteindre:
                        allumer(a_eteindre, False)
                    return jsonify(status=statut, produit=prod[0],
                                   message=POSTE["info_scan"]["texte"]), code_http
                POSTE.update(produit=_charger_produit(cur, prod[0]), nouveau=None, resultat=None,
                             activite=time.time())
                _maj()
                return jsonify(status="produit_ok", produit=prod[0]), 200

            # 3) Tag inconnu
            DERNIER_INCONNU["uid"] = uid
            DERNIER_INCONNU["date"] = datetime.now().strftime("%H:%M:%S")
            if POSTE["employe"] is None:
                _maj("Tag inconnu : passez d'abord votre badge.", "warning")
                return jsonify(status="badge_requis", uid=uid), 403
            # Employé connecté : on propose d'enregistrer ce nouveau produit.
            POSTE.update(produit=None, resultat=None, activite=time.time(),
                         nouveau={"uid": uid, "emplacements": emplacements_libres(cur)})
            _maj()
            return jsonify(status="nouveau_produit", uid=uid), 404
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
            "nouveau": POSTE["nouveau"],
            "resultat": POSTE["resultat"],
            "message": POSTE["message"],
        }
    etat["alertes"] = []
    try:
        cnx = connecter_bdd()   # dans le try : sans base, l'écran affiche l'erreur au lieu de rester vide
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
        finally:
            cnx.close()
    except Exception as erreur:
        etat["erreur"] = str(erreur)
    return jsonify(etat)


@app.route("/api/session")
def api_session():
    """Employé connecté au poste (lu par toutes les pages pour suivre le badge).
    scan = True quand un produit (connu ou nouveau) attend une action sur l'écran du poste."""
    with VERROU:
        _expirer_si_besoin()
        emp = POSTE["employe"]
        scan = bool(POSTE["produit"] or POSTE["nouveau"])
        cmdv = POSTE["cmd_version"]
    return jsonify(ref=emp["ref"] if emp else None, role=emp["role"] if emp else None,
                   scan=scan, cmdv=cmdv)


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
            if avant > seuil >= apres:
                alerter_stock_bas(ref, titre, apres, seuil, emp["nom"])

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
        POSTE.update(produit=None, nouveau=None, resultat=None)
        if POSTE["employe"]:
            POSTE["activite"] = time.time()
        _maj()
    return jsonify(status="ok")


@app.route("/api/deconnexion", methods=["POST"])
def api_deconnexion():
    with VERROU:
        POSTE.update(FIN_SESSION)
        _maj("Session fermée.", "info")
    return jsonify(status="ok")


@app.route("/api/nouveau_produit", methods=["POST"])
def api_nouveau_produit():
    """
    Enregistre le tag inconnu scanné comme nouveau produit.
    Corps JSON : {"ref", "titre", "unite", "quantite", "seuil", "position"}
    """
    data = request.get_json(silent=True) or {}
    ref = str(data.get("ref", "")).strip()
    titre = str(data.get("titre", "")).strip()
    unite = str(data.get("unite", "")).strip()
    position = str(data.get("position", "")).strip()
    try:
        quantite = int(data.get("quantite") or 0)
        seuil = int(data.get("seuil") or 0)
    except (TypeError, ValueError):
        return jsonify(status="erreur", message="Quantité et seuil doivent être des nombres entiers."), 400
    if not ref or not titre:
        return jsonify(status="erreur", message="La référence et la désignation sont obligatoires."), 400
    if quantite < 0 or seuil < 0:
        return jsonify(status="erreur", message="Quantité et seuil ne peuvent pas être négatifs."), 400

    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur, VERROU:
            _expirer_si_besoin()
            if POSTE["employe"] is None:
                return jsonify(status="badge_requis", message="Passez votre badge."), 403
            if POSTE["nouveau"] is None:
                return jsonify(status="erreur", message="Aucun nouveau tag en attente."), 409
            emp, uid = POSTE["employe"], POSTE["nouveau"]["uid"]

            cur.execute("SELECT 1 FROM products WHERE ref = %s", (ref,))
            if cur.fetchone():
                return jsonify(status="erreur", message=f"La référence « {ref} » existe déjà."), 409
            cur.execute("SELECT 1 FROM products WHERE rfid_tag = %s", (uid,))
            if cur.fetchone():
                return jsonify(status="erreur", message="Ce tag est déjà associé à un produit."), 409
            libres = emplacements_libres(cur)
            if position not in libres:
                POSTE["nouveau"]["emplacements"] = libres
                return jsonify(status="erreur", emplacements=libres,
                               message="Cet emplacement n'est plus libre : choisissez-en un autre."), 409

            # products.image est NOT NULL dans demonstrateur.sql : chaîne vide par défaut.
            cur.execute("""
                INSERT INTO products
                  (ref, title, designation, quantite_initial, quantite_final_restant, seuil_minimum,
                   unity, line_col, rfid_tag, image, state, time)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, '', 0, NOW())
            """, (ref, titre, titre, quantite, quantite, seuil, unite, position, uid))
            if quantite > 0:
                cur.execute("""
                    INSERT INTO mouvements
                      (ref_product, titre, employe_ref, employe_nom, type_mouvement, quantite,
                       stock_avant, stock_apres)
                    VALUES (%s, %s, %s, %s, 'ENTREE', %s, 0, %s)
                """, (ref, titre, emp["ref"], emp["nom"], quantite, quantite))
            cnx.commit()

            if DERNIER_INCONNU["uid"] == uid:
                DERNIER_INCONNU["uid"] = None
            POSTE.update(nouveau=None, produit=None, resultat=None, activite=time.time())
            _maj(f"Nouveau produit « {titre} » ({ref}) enregistré. "
                 f"Rangez-le à l'emplacement {position}.", "info")
    except pymysql.MySQLError as erreur:
        cnx.rollback()
        return jsonify(status="erreur", message=f"Erreur de base de données : {erreur}"), 500
    finally:
        cnx.close()

    allumer([(ref, position)], True)   # indique l'emplacement attribué dans le magasin
    return jsonify(status="ok", ref=ref, position=position), 200


@app.route("/poste")
def poste():
    # Toute la mise en page est dans templates/poste.html et static/js/poste.js
    return render_template("poste.html")


@app.route("/historique")
def historique():
    """Technicien : ses propres mouvements. Superviseur : ceux de tous les employés."""
    emp = employe_connecte()
    superviseur_connecte = emp["role"] == "superviseur"
    filtre = request.args.get("employe", "").strip() if superviseur_connecte else emp["ref"]
    lignes, employes = [], []
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            requete = """
                SELECT date_mouvement, employe_nom, ref_product, titre, type_mouvement,
                       quantite, stock_avant, stock_apres
                FROM mouvements {} ORDER BY id DESC LIMIT 200
            """
            if filtre:
                cur.execute(requete.format("WHERE employe_ref = %s"), (filtre,))
            else:
                cur.execute(requete.format(""))
            lignes = cur.fetchall()
            if superviseur_connecte:
                cur.execute("SELECT ref, name FROM rsmagasin ORDER BY name")
                employes = cur.fetchall()
    except pymysql.MySQLError as erreur:
        flash(f"Erreur : {erreur} (as-tu exécuté ajout_poste_stock.sql ?)")
    finally:
        cnx.close()

    return render_template("historique.html", lignes=lignes, employes=employes,
                           filtre=filtre, tous=superviseur_connecte)


# ---------- Superviseur : inventaire de tous les produits ----------
@app.route("/produits")
@role_requis("superviseur")
def produits():
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("""
                SELECT ref, title, designation, quantite_final_restant, seuil_minimum, unity,
                       line_col, rfid_tag, price
                FROM products ORDER BY ref
            """)
            liste = []
            for ref, titre, desig, stock, seuil, unite, pos, tag, prix in cur.fetchall():
                stock, seuil = stock or 0, seuil or 0
                liste.append({"ref": ref, "titre": titre or desig or ref, "stock": stock, "seuil": seuil,
                              "unite": unite or "", "position": pos or "", "tag": tag, "prix": prix,
                              "bas": stock <= seuil})
            libres = len(emplacements_libres(cur))
    except pymysql.MySQLError as erreur:
        flash(f"Erreur de base de données : {erreur}")
        return redirect(url_for("poste"))
    finally:
        cnx.close()
    stats = {"total": len(liste), "bas": sum(p["bas"] for p in liste),
             "sans_tag": sum(not p["tag"] for p in liste), "libres": libres}
    return render_template("produits.html", produits=liste, stats=stats)


# ---------- Superviseur : gestion des employés ----------
@app.route("/employes", methods=["GET", "POST"])
@role_requis("superviseur")
def employes():
    """Liste des employés + formulaire d'ajout."""
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            if request.method == "POST":
                f = {k: request.form.get(k, "").strip() for k in
                     ("name", "lname", "ref", "phone", "email", "password", "role", "rfid_badge")}
                f["rfid_badge"] = f["rfid_badge"].upper() or None
                manquants = [k for k in ("name", "lname", "ref", "phone", "email", "password") if not f[k]]
                erreur = None
                if manquants:
                    erreur = "Tous les champs sont obligatoires (sauf le badge)."
                elif f["role"] not in ROLES:
                    erreur = "Rôle invalide."
                elif not f["phone"].isdigit() or int(f["phone"]) > 2147483647:
                    erreur = "Le téléphone doit contenir uniquement des chiffres (8 à 10 chiffres)."
                elif "@" not in f["email"]:
                    erreur = "Adresse email invalide."
                else:
                    cur.execute("SELECT ref, email, rfid_badge FROM rsmagasin "
                                "WHERE ref = %s OR email = %s OR (rfid_badge IS NOT NULL AND rfid_badge = %s)",
                                (f["ref"], f["email"], f["rfid_badge"]))
                    for ref, email, badge in cur.fetchall():
                        if ref == f["ref"]:
                            erreur = f"La référence « {ref} » est déjà utilisée."
                        elif email == f["email"]:
                            erreur = f"L'email « {email} » est déjà utilisé."
                        else:
                            erreur = f"Le badge {badge} est déjà associé à un autre employé."
                    if not erreur and f["rfid_badge"]:
                        cur.execute("SELECT ref FROM products WHERE rfid_tag = %s", (f["rfid_badge"],))
                        if cur.fetchone():
                            erreur = "Ce badge est déjà utilisé comme tag d'un produit."
                if erreur:
                    flash(erreur)
                    return render_template("employes.html", employes=_liste_employes(cur),
                                           form=f, moi=employe_connecte()["ref"])
                # Mot de passe stocké comme dans les données existantes de rsmagasin.
                cur.execute("""
                    INSERT INTO rsmagasin (name, lname, ref, phone, email, password, role, rfid_badge)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """, (f["name"], f["lname"], f["ref"], int(f["phone"]), f["email"], f["password"],
                      f["role"], f["rfid_badge"]))
                cnx.commit()
                flash(f"Employé {f['name']} {f['lname']} ajouté ({f['role']}).")
                return redirect(url_for("employes"))

            liste = _liste_employes(cur)
    except pymysql.MySQLError as erreur:
        cnx.rollback()
        flash(f"Erreur de base de données : {erreur}")
        return redirect(url_for("poste"))
    finally:
        cnx.close()
    return render_template("employes.html", employes=liste, form={}, moi=employe_connecte()["ref"])


def _liste_employes(cur):
    cur.execute("""
        SELECT r.ref, r.name, r.lname, r.email, r.phone, r.role, r.rfid_badge,
               (SELECT COUNT(*) FROM commande_list cl
                WHERE (cl.ref_rsmagasin = r.ref OR cl.rsmagasin = r.name)
                  AND (cl.state_command IS NULL OR cl.state_command <> 1)) AS en_cours
        FROM rsmagasin r ORDER BY r.role DESC, r.name
    """)
    return cur.fetchall()


@app.route("/employes/<ref>/supprimer", methods=["POST"])
@role_requis("superviseur")
def supprimer_employe(ref):
    moi = employe_connecte()
    if ref == moi["ref"]:
        flash("Vous ne pouvez pas supprimer votre propre compte.")
        return redirect(url_for("employes"))
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            cur.execute("SELECT name, lname FROM rsmagasin WHERE ref = %s", (ref,))
            emp = cur.fetchone()
            if emp is None:
                flash("Employé introuvable.")
                return redirect(url_for("employes"))
            cur.execute("""
                SELECT COUNT(*) FROM commande_list
                WHERE (ref_rsmagasin = %s OR rsmagasin = %s)
                  AND (state_command IS NULL OR state_command <> 1)
            """, (ref, emp[0]))
            if cur.fetchone()[0] > 0:
                flash(f"{emp[0]} a encore des commandes en cours : elles doivent être terminées "
                      f"avant de supprimer cet employé.")
                return redirect(url_for("employes"))
            # L'historique (mouvements) garde le nom de l'employé : il n'est pas effacé.
            cur.execute("DELETE FROM rsmagasin WHERE ref = %s", (ref,))
            cnx.commit()
            flash(f"Employé {emp[0]} {emp[1]} supprimé.")
    except pymysql.MySQLError as erreur:
        cnx.rollback()
        flash(f"Erreur de base de données : {erreur}")
    finally:
        cnx.close()
    return redirect(url_for("employes"))


@app.route("/tags", methods=["GET", "POST"])
@role_requis("superviseur")
def tags():
    """Associer un tag NFC (UID) à un produit OU à un employé (badge), et gérer les rôles."""
    cnx = connecter_bdd()
    try:
        with cnx.cursor() as cur:
            if request.method == "POST" and "role" in request.form:
                ref, role = request.form["emp_ref"], request.form["role"]
                if role in ROLES:
                    cur.execute("UPDATE rsmagasin SET role = %s WHERE ref = %s", (role, ref))
                    cnx.commit()
                    flash(f"Rôle de {ref} : {role}.")
                return redirect(url_for("tags"))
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
            cur.execute("SELECT ref, name, rfid_badge, role FROM rsmagasin ORDER BY name")
            employes = cur.fetchall()
    finally:
        cnx.close()

    return render_template("tags.html", produits=produits, employes=employes, inconnu=DERNIER_INCONNU)


if __name__ == "__main__":
    # host="0.0.0.0" : l'ESP32 (même réseau WiFi) doit pouvoir joindre l'application
    app.run(host="0.0.0.0", port=5000, debug=True)
