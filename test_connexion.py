
import os
import pymysql


try:
    connexion = pymysql.connect(
        host=os.environ["AIVEN_HOST"],
        port=int(os.environ.get("AIVEN_PORT", "18473")),
        user=os.environ["AIVEN_USER"],
        password=os.environ["AIVEN_PASSWORD"],
        database=os.environ.get("AIVEN_DATABASE", "defaultdb"),
        charset="utf8mb4",
        ssl_ca=os.environ["AIVEN_CA_CERT"],
        ssl_verify_cert=True,
        ssl_verify_identity=True
    )

    print("Connexion Aiven reussie !")

    with connexion.cursor() as curseur:
        curseur.execute("SELECT reference, nom, quantite FROM produits")
        produits = curseur.fetchall()

        print("\nProduits dans la base partagee :")

        for produit in produits:
            print(produit)

    connexion.close()

except Exception as erreur:
    print("Echec de connexion :", erreur)
