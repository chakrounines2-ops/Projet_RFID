
import os
import pymysql


# ==============================
# DATABASE CONNECTION (AIVEN)
# ==============================


def connecter_bdd():
    import os
    import pymysql

    return pymysql.connect(
        host=os.environ["AIVEN_HOST"],
        port=int(os.environ["AIVEN_PORT"]),
        user=os.environ["AIVEN_USER"],
        password=os.environ["AIVEN_PASSWORD"],
        database=os.environ["AIVEN_DATABASE"],
        charset="utf8mb4",
        ssl_ca=os.environ["AIVEN_CA_CERT"],
        ssl_verify_cert=True,
        ssl_verify_identity=True,
        autocommit=False
    )



# ==============================
# DISPLAY STOCK
# ==============================

def afficher_stock():
    connexion = None

    try:
        connexion = connecter_bdd()

        with connexion.cursor() as curseur:
            curseur.execute("""
                SELECT reference, nom, quantite, seuil_minimum
                FROM produits
                ORDER BY reference
            """)

            produits = curseur.fetchall()

            print("\n--- ETAT DU STOCK ---")

            if not produits:
                print("Aucun produit dans la base de donnees.")

            for reference, nom, quantite, seuil in produits:
                etat = "ALERTE" if quantite <= seuil else "Stock suffisant"

                print(
                    f"{reference} | {nom} | "
                    f"Quantite : {quantite} | "
                    f"Seuil : {seuil} | {etat}"
                )

    except pymysql.MySQLError as erreur:
        print("Erreur de base de donnees :", erreur)
    except (KeyError, ValueError) as erreur:
        print("Configuration Aiven manquante ou invalide :", erreur)
    finally:
        if connexion:
            connexion.close()


# ==============================
# STOCK MOVEMENT
# ==============================

def effectuer_mouvement_force(type_mouvement):
    reference = input("Reference du composant : ").strip().upper()

    try:
        quantite_mouvement = int(input("Quantite : "))

        if quantite_mouvement <= 0:
            print("La quantite doit etre superieure a zero.")
            return

    except ValueError:
        print("Entre un nombre entier valide.")
        return

    connexion = None

    try:
        connexion = connecter_bdd()

        with connexion.cursor() as curseur:

            # Find and lock the product row
            curseur.execute("""
                SELECT nom, quantite, seuil_minimum
                FROM produits
                WHERE reference = %s
                FOR UPDATE
            """, (reference,))

            produit = curseur.fetchone()

            if produit is None:
                connexion.rollback()
                print("Reference inconnue.")
                return

            nom, stock_actuel, seuil = produit

            # Check available stock for an outgoing movement
            if (
                type_mouvement == "S"
                and quantite_mouvement > stock_actuel
            ):
                connexion.rollback()
                print("Stock insuffisant : sortie refusee.")
                return

            # Calculate new stock
            if type_mouvement == "E":
                nouveau_stock = stock_actuel + quantite_mouvement
                type_bdd = "ENTREE"
            else:
                nouveau_stock = stock_actuel - quantite_mouvement
                type_bdd = "SORTIE"

            # Update product quantity
            curseur.execute("""
                UPDATE produits
                SET quantite = %s
                WHERE reference = %s
            """, (nouveau_stock, reference))

            # Record the movement
            curseur.execute("""
                INSERT INTO mouvements
                (reference, type_mouvement, quantite)
                VALUES (%s, %s, %s)
            """, (type_bdd, ) + (quantite_mouvement,))

        connexion.commit()

        print(f"\n{type_bdd} enregistree pour {nom}.")
        print(f"Ancien stock : {stock_actuel}")
        print(f"Nouveau stock : {nouveau_stock}")

        if nouveau_stock <= seuil:
            print(f"ALERTE : stock faible pour {nom} !")
        else:
            print("Stock suffisant.")

    except pymysql.MySQLError as erreur:
        if connexion:
            connexion.rollback()
        print("Erreur de base de donnees :", erreur)

    except (KeyError, ValueError) as erreur:
        if connexion:
            connexion.rollback()
        print("Configuration Aiven manquante ou invalide :", erreur)

    finally:
        if connexion:
            connexion.close()


# ==============================
# MAIN MENU
# ==============================

def menu():
    while True:
        print("\n===== GESTION DE STOCK RFID =====")
        print("1. Afficher le stock")
        print("2. Enregistrer une entree")
        print("3. Enregistrer une sortie")
        print("4. Quitter")

        choix = input("Ton choix : ").strip()

        if choix == "1":
            afficher_stock()

        elif choix == "2":
            effectuer_mouvement_force("E")

        elif choix == "3":
            effectuer_mouvement_force("S")

        elif choix == "4":
            print("Fin du programme.")
            break

        else:
            print("Choix invalide, recommence.")


# ==============================
# START PROGRAM
# ==============================

if __name__ == "__main__":
    menu()
