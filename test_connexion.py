from db import connecter_bdd

try:
    connexion = connecter_bdd()
    print("Connexion a la base locale reussie !")

    with connexion.cursor() as curseur:
        curseur.execute("SELECT ref, title, quantite_final_restant FROM products ORDER BY ref")
        print("\nProduits dans la base :")
        for produit in curseur.fetchall():
            print(produit)

    connexion.close()

except Exception as erreur:
    print("Echec de connexion :", erreur)