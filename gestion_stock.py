import pymysql
from db import connecter_bdd

def stock_faible(restant, seuil):
    # seuil = colonne products.seuil_minimum (voir ajout_poste_stock.sql)
    return restant <= (seuil or 0)


# ==============================
# DISPLAY STOCK
# ==============================

def afficher_stock():
    connexion = None

    try:
        connexion = connecter_bdd()

        with connexion.cursor() as curseur:
            curseur.execute("""
                SELECT ref, title, quantite_final_restant, seuil_minimum
                FROM products
                ORDER BY ref
            """)

            produits = curseur.fetchall()

            print("\n--- ETAT DU STOCK ---")

            if not produits:
                print("Aucun produit dans la base de donnees.")

            for reference, nom, restant, seuil in produits:
                restant = restant or 0
                etat = "ALERTE" if stock_faible(restant, seuil) else "Stock suffisant"

                print(
                    f"{reference} | {nom} | "
                    f"Restant : {restant} | "
                    f"Seuil : {seuil} | {etat}"
                )

    except pymysql.MySQLError as erreur:
        print("Erreur de base de donnees :", erreur)
    finally:
        if connexion:
            connexion.close()


# ==============================
# STOCK MOVEMENT
# ==============================

def effectuer_mouvement_force(type_mouvement):
    reference = input("Reference du produit (ex : ref001) : ").strip()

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
                SELECT title, quantite_final_restant, seuil_minimum
                FROM products
                WHERE ref = %s
                FOR UPDATE
            """, (reference,))

            produit = curseur.fetchone()

            if produit is None:
                connexion.rollback()
                print("Reference inconnue.")
                return

            nom, stock_actuel, seuil = produit
            stock_actuel = stock_actuel or 0

            # Check available stock for an outgoing movement
            if type_mouvement == "S" and quantite_mouvement > stock_actuel:
                connexion.rollback()
                print("Stock insuffisant : sortie refusee.")
                return

            if type_mouvement == "E":
                nouveau_stock = stock_actuel + quantite_mouvement
                type_bdd = "ENTREE"
            else:
                nouveau_stock = stock_actuel - quantite_mouvement
                type_bdd = "SORTIE"

            curseur.execute("""
                UPDATE products
                SET quantite_final_restant = %s
                WHERE ref = %s
            """, (nouveau_stock, reference))

            # Historique (pas d'employe identifie en mode console)
            curseur.execute("""
                INSERT INTO mouvements
                  (ref_product, titre, employe_ref, employe_nom, type_mouvement,
                   quantite, stock_avant, stock_apres)
                VALUES (%s, %s, NULL, 'console', %s, %s, %s, %s)
            """, (reference, nom, type_bdd, quantite_mouvement, stock_actuel, nouveau_stock))

        connexion.commit()

        print(f"\n{type_bdd} enregistree pour {nom}.")
        print(f"Ancien stock : {stock_actuel}")
        print(f"Nouveau stock : {nouveau_stock}")

        if stock_faible(nouveau_stock, seuil):
            print(f"ALERTE : stock faible pour {nom} !")
        else:
            print("Stock suffisant.")

    except pymysql.MySQLError as erreur:
        if connexion:
            connexion.rollback()
        print("Erreur de base de donnees :", erreur)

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


if __name__ == "__main__":
    menu()