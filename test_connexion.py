import pymysql

try:
    connexion = pymysql.connect(
        host="127.0.0.1",
        port=3306,
        user="root",
        password="",
        database="gestion_stock",
        charset="utf8mb4"
    )

    print("Connexion a MariaDB reussie !")

    curseur = connexion.cursor()
    curseur.execute(
        "SELECT reference, nom, quantite, seuil_minimum FROM produits"
    )

    produits = curseur.fetchall()

    print("\nListe des composants :")

    for reference, nom, quantite, seuil in produits:
        print(
            f"{reference} | {nom} | "
            f"Stock : {quantite} | Seuil : {seuil}"
        )
        print("\n--- ALERTES DE STOCK ---")

    for reference, nom, quantite, seuil in produits:
        if quantite <= seuil:
            print(
                f"ALERTE : {nom} ({reference}) "
                f"— Stock restant : {quantite}"
            )
        else:
            print(f"Stock suffisant : {nom}")

    curseur.close()
    connexion.close()

except pymysql.MySQLError as erreur:
    print("Erreur :", erreur)