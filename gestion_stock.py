import pymysql


def connecter_bdd():
    return pymysql.connect(
        host="127.0.0.1",
        port=3306,
        user="root",
        password="",
        database="gestion_stock",
        charset="utf8mb4"
    )


def afficher_stock():
    connexion = connecter_bdd()

    try:
        with connexion.cursor() as curseur:
            curseur.execute("""
                SELECT reference, nom, quantite, seuil_minimum
                FROM produits
                ORDER BY reference
            """)

            produits = curseur.fetchall()

            print("\n--- ETAT DU STOCK ---")
            for reference, nom, quantite, seuil in produits:
                etat = "ALERTE" if quantite <= seuil else "Stock suffisant"
                print(
                    f"{reference} | {nom} | "
                    f"Quantite : {quantite} | Seuil : {seuil} | {etat}"
                )
    finally:
        connexion.close()


def mouvement_stock():
    reference = input("Reference du composant : ").strip().upper()

    type_mouvement = input(
        "Tape E pour entree ou S pour sortie : "
    ).strip().upper()

    if type_mouvement not in ("E", "S"):
        print("Choix invalide.")
        return

    try:
        quantite_mouvement = int(input("Quantite : "))
        if quantite_mouvement <= 0:
            print("La quantite doit etre superieure a zero.")
            return
    except ValueError:
        print("Entre un nombre entier valide.")
        return

    connexion = connecter_bdd()

    try:
        with connexion.cursor() as curseur:
            # Verifier le produit et verrouiller sa ligne
            curseur.execute("""
                SELECT nom, quantite, seuil_minimum
                FROM produits
                WHERE reference = %s
                FOR UPDATE
            """, (reference,))

            produit = curseur.fetchone()

            if produit is None:
                print("Reference inconnue.")
                connexion.rollback()
                return

            nom, stock_actuel, seuil = produit

            if type_mouvement == "S":
                if quantite_mouvement > stock_actuel:
                    print("Stock insuffisant : sortie refusee.")
                    connexion.rollback()
                    return

                nouveau_stock = stock_actuel - quantite_mouvement
                type_bdd = "SORTIE"
            else:
                nouveau_stock = stock_actuel + quantite_mouvement
                type_bdd = "ENTREE"

            # Mettre a jour la quantite
            curseur.execute("""
                UPDATE produits
                SET quantite = %s
                WHERE reference = %s
            """, (nouveau_stock, reference))

            # Enregistrer le mouvement
            curseur.execute("""
                INSERT INTO mouvements
                (reference, type_mouvement, quantite)
                VALUES (%s, %s, %s)
            """, (reference, type_bdd, quantite_mouvement))

        connexion.commit()

        print(f"\nMouvement enregistre pour {nom}.")
        print(f"Ancien stock : {stock_actuel}")
        print(f"Nouveau stock : {nouveau_stock}")

        if nouveau_stock <= seuil:
            print(f"ALERTE : stock faible pour {nom} !")
        else:
            print("Stock suffisant.")

    except pymysql.MySQLError as erreur:
        connexion.rollback()
        print("Erreur de base de donnees :", erreur)

    finally:
        connexion.close()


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
            # La fonction demande E ou S.
            # Ici, on impose une entree.
            effectuer_mouvement_force("E")
        elif choix == "3":
            effectuer_mouvement_force("S")
        elif choix == "4":
            print("Fin du programme.")
            break
        else:
            print("Choix invalide, recommence.")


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

    connexion = connecter_bdd()

    try:
        with connexion.cursor() as curseur:
            curseur.execute("""
                SELECT nom, quantite, seuil_minimum
                FROM produits
                WHERE reference = %s
                FOR UPDATE
            """, (reference,))

            produit = curseur.fetchone()

            if produit is None:
                print("Reference inconnue.")
                connexion.rollback()
                return

            nom, stock_actuel, seuil = produit

            if type_mouvement == "S" and quantite_mouvement > stock_actuel:
                print("Stock insuffisant : sortie refusee.")
                connexion.rollback()
                return

            if type_mouvement == "E":
                nouveau_stock = stock_actuel + quantite_mouvement
                type_bdd = "ENTREE"
            else:
                nouveau_stock = stock_actuel - quantite_mouvement
                type_bdd = "SORTIE"

            curseur.execute("""
                UPDATE produits
                SET quantite = %s
                WHERE reference = %s
            """, (nouveau_stock, reference))

            curseur.execute("""
                INSERT INTO mouvements
                (reference, type_mouvement, quantite)
                VALUES (%s, %s, %s)
            """, (reference, type_bdd, quantite_mouvement))

        connexion.commit()

        print(f"\n{type_bdd} enregistree pour {nom}.")
        print(f"Ancien stock : {stock_actuel}")
        print(f"Nouveau stock : {nouveau_stock}")

        if nouveau_stock <= seuil:
            print(f"ALERTE : stock faible pour {nom} !")
        else:
            print("Stock suffisant.")

    except pymysql.MySQLError as erreur:
        connexion.rollback()
        print("Erreur de base de donnees :", erreur)

    finally:
        connexion.close()


if __name__ == "__main__":
    menu()