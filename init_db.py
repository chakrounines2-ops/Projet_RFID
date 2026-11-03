
import os
import pymysql
from dotenv import load_dotenv

load_dotenv()


# ============================================================
# 1. CONNEXION AIVEN
# ============================================================

def connecter_bdd():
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


# ============================================================
# 2. DONNEES D'EXEMPLE
# ============================================================

CATEGORIES = [
    "Microcontroleurs",
    "Capteurs",
    "Composants passifs",
    "LED et affichage",
    "Actionneurs",
    "Alimentation",
    "Connectique",
    "RFID et communication"
]

FOURNISSEURS = [
    ("ElectroTunis", "contact@electrotunis.example", "71 000 001", "Tunis"),
    ("TechParts Sfax", "ventes@techparts.example", "74 000 002", "Sfax"),
    ("Global Components", "orders@globalcomp.example", "70 000 003", "Ariana")
]

# reference, nom, categorie, fournisseur, emplacement,
# quantite, seuil, prix, description

PRODUITS = [
    ("ARD-UNO", "Arduino Uno R3", "Microcontroleurs", "ElectroTunis", "A1-01", 25, 5, 38.00, "Carte ATmega328P"),
    ("ARD-NANO", "Arduino Nano", "Microcontroleurs", "ElectroTunis", "A1-02", 18, 5, 22.00, "Format compact"),
    ("ESP32-DEV", "ESP32 DevKit V1", "Microcontroleurs", "TechParts Sfax", "A1-03", 30, 8, 29.00, "Wi-Fi + Bluetooth"),
    ("ESP8266", "NodeMCU ESP8266", "Microcontroleurs", "TechParts Sfax", "A1-04", 12, 5, 18.00, "Wi-Fi"),
    ("RPI-PICO", "Raspberry Pi Pico", "Microcontroleurs", "Global Components", "A2-01", 10, 3, 24.00, "RP2040"),
    ("RFID-RC522", "Lecteur RFID RC522", "RFID et communication", "ElectroTunis", "A2-02", 20, 5, 14.00, "13.56 MHz SPI"),
    ("RFID-TAG", "Badge RFID MIFARE 1K", "RFID et communication", "ElectroTunis", "A2-03", 150, 30, 1.50, "Badge blanc"),
    ("RFID-UHF", "Tag RFID UHF autocollant", "RFID et communication", "Global Components", "A2-04", 200, 40, 0.80, "EPC Gen2"),
    ("NRF24", "Module NRF24L01", "RFID et communication", "TechParts Sfax", "A3-01", 15, 5, 9.00, "2.4 GHz"),
    ("HC05", "Module Bluetooth HC-05", "RFID et communication", "TechParts Sfax", "A3-02", 14, 5, 16.00, "Bluetooth serie"),
    ("DHT22", "Capteur temperature DHT22", "Capteurs", "ElectroTunis", "B1-01", 22, 6, 12.00, "Temperature et humidite"),
    ("HC-SR04", "Capteur ultrason HC-SR04", "Capteurs", "ElectroTunis", "B1-02", 35, 10, 6.50, "Distance 2-400 cm"),
    ("PIR", "Capteur mouvement PIR", "Capteurs", "TechParts Sfax", "B1-03", 16, 5, 7.50, "HC-SR501"),
    ("LDR", "Photoresistance LDR", "Capteurs", "Global Components", "B1-04", 60, 15, 0.90, "5 mm"),
    ("MPU6050", "Accelerometre MPU6050", "Capteurs", "Global Components", "B2-01", 9, 4, 11.00, "Gyroscope 6 axes"),
    ("RES-220", "Resistance 220 ohm (x100)", "Composants passifs", "ElectroTunis", "B2-02", 40, 10, 2.00, "1/4 W"),
    ("RES-10K", "Resistance 10 kohm (x100)", "Composants passifs", "ElectroTunis", "B2-03", 38, 10, 2.00, "1/4 W"),
    ("CAP-100U", "Condensateur 100 uF (x50)", "Composants passifs", "Global Components", "B2-04", 12, 5, 6.00, "16 V"),
    ("LED-RED", "LED rouge 5 mm (x100)", "LED et affichage", "ElectroTunis", "B3-01", 45, 10, 5.00, "5 mm"),
    ("LED-GRN", "LED verte 5 mm (x100)", "LED et affichage", "ElectroTunis", "B3-02", 3, 10, 5.00, "5 mm"),
    ("LCD-1602", "Ecran LCD 16x2 I2C", "LED et affichage", "TechParts Sfax", "B3-03", 11, 4, 15.00, "Retroeclairage bleu"),
    ("OLED-096", "Ecran OLED 0.96 pouce", "LED et affichage", "TechParts Sfax", "B3-04", 8, 4, 13.00, "128x64 I2C"),
    ("WS2812", "Bande LED WS2812B 1 m", "LED et affichage", "Global Components", "C1-01", 14, 5, 20.00, "60 LED/m"),
    ("SERVO-SG90", "Servomoteur SG90", "Actionneurs", "ElectroTunis", "C1-02", 24, 6, 8.00, "9 g"),
    ("RELAY-1", "Module relais 1 canal", "Actionneurs", "TechParts Sfax", "C1-03", 17, 5, 5.50, "5 V"),
    ("MOTOR-DC", "Moteur DC 6 V", "Actionneurs", "Global Components", "C1-04", 2, 5, 7.00, "Avec boite de vitesse"),
    ("L298N", "Pilote moteur L298N", "Actionneurs", "ElectroTunis", "C2-01", 10, 4, 12.00, "Double pont en H"),
    ("BATT-9V", "Pile 9 V", "Alimentation", "ElectroTunis", "C2-02", 30, 10, 4.00, "Alcaline"),
    ("PSU-5V", "Alimentation 5 V 2 A", "Alimentation", "TechParts Sfax", "C2-03", 13, 4, 14.00, "Prise jack"),
    ("JMP-MM", "Fils Dupont M-M (x40)", "Connectique", "ElectroTunis", "C3-01", 50, 12, 3.50, "20 cm"),
    ("BREAD-830", "Breadboard 830 points", "Connectique", "TechParts Sfax", "C3-02", 28, 8, 9.00, "Standard")
]

EMPLOYES = [
    ("Ines (stagiaire)", "EMPLOYE", "BADGE-0001"),
    ("Mohamed Ben Ali", "EMPLOYE", "BADGE-0002"),
    ("Sarra Trabelsi", "EMPLOYE", "BADGE-0003"),
    ("Youssef Gharbi", "EMPLOYE", "BADGE-0004"),
    ("Dr. Karim Mansour", "SUPERVISEUR", "BADGE-1001"),
    ("Mme Leila Jebali", "SUPERVISEUR", "BADGE-1002")
]


# ============================================================
# 3. EMPLACEMENTS
# ============================================================

def emplacements():
    resultat = []
    led = 1

    for rayon in ("A", "B", "C"):
        for etagere in (1, 2, 3):
            for position in (1, 2, 3, 4):
                code = f"{rayon}{etagere}-{position:02d}"

                resultat.append(
                    (code, rayon, etagere, position, led)
                )

                led += 1

    return resultat


# ============================================================
# 4. OUTILS BASE DE DONNEES
# ============================================================

def colonne_existe(cur, table, colonne):

    cur.execute("""
        SELECT COUNT(*)
        FROM information_schema.columns
        WHERE table_schema = DATABASE()
        AND table_name = %s
        AND column_name = %s
    """, (table, colonne))

    return cur.fetchone()[0] > 0


def ajouter_colonne(cur, table, colonne, definition):

    if not colonne_existe(cur, table, colonne):

        cur.execute(
            f"ALTER TABLE `{table}` ADD COLUMN `{colonne}` {definition}"
        )

        print(f"  + Colonne {table}.{colonne}")


def essayer(cur, sql, message):

    try:
        cur.execute(sql)
        print("  +", message)

    except pymysql.MySQLError as erreur:
        print("  -", message, ":", erreur)


# ============================================================
# 5. INITIALISATION DE LA BASE
# ============================================================

def main():

    cnx = None

    try:

        print("Connexion a Aiven...")

        cnx = connecter_bdd()

        print("Connexion reussie !")

        with cnx.cursor() as cur:

            # --------------------------------------------
            # CREATION DES TABLES
            # --------------------------------------------

            print("\n1) Creation des tables")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS categories (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    nom VARCHAR(100) NOT NULL UNIQUE
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS fournisseurs (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    nom VARCHAR(100) NOT NULL UNIQUE,
                    email VARCHAR(150),
                    telephone VARCHAR(30),
                    ville VARCHAR(100)
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS emplacements (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    code VARCHAR(20) NOT NULL UNIQUE,
                    rayon VARCHAR(10),
                    etagere INT,
                    position INT,
                    led_id INT NULL
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS produits (
                    reference VARCHAR(50) PRIMARY KEY,
                    nom VARCHAR(150) NOT NULL,
                    quantite INT NOT NULL DEFAULT 0,
                    seuil_minimum INT NOT NULL DEFAULT 0
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS mouvements (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    reference VARCHAR(50) NOT NULL,
                    type_mouvement VARCHAR(10) NOT NULL,
                    quantite INT NOT NULL,
                    date_mouvement TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS employes (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    nom VARCHAR(100) NOT NULL
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS ordres (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    employe_id INT NOT NULL,
                    superviseur VARCHAR(100) NOT NULL,
                    statut ENUM(
                        'EN_ATTENTE',
                        'EN_COURS',
                        'TERMINE'
                    ) NOT NULL DEFAULT 'EN_ATTENTE',
                    date_creation TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS ordre_lignes (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    ordre_id INT NOT NULL,
                    reference VARCHAR(50) NOT NULL,
                    quantite INT NOT NULL,
                    prepare TINYINT(1) NOT NULL DEFAULT 0
                )
            """)

            # --------------------------------------------
            # COLONNES SUPPLEMENTAIRES
            # --------------------------------------------

            print("\n2) Ajout des colonnes")

            ajouter_colonne(
                cur, "produits", "description", "VARCHAR(255) NULL"
            )

            ajouter_colonne(
                cur, "produits", "categorie_id", "INT NULL"
            )

            ajouter_colonne(
                cur, "produits", "fournisseur_id", "INT NULL"
            )

            ajouter_colonne(
                cur, "produits", "emplacement_id", "INT NULL"
            )

            ajouter_colonne(
                cur, "produits", "prix_unitaire", "DECIMAL(10,2) NULL"
            )

            ajouter_colonne(
                cur, "produits", "rfid_tag", "VARCHAR(64) NULL"
            )

            ajouter_colonne(
                cur, "employes", "role",
                "ENUM('EMPLOYE','SUPERVISEUR') NOT NULL DEFAULT 'EMPLOYE'"
            )

            ajouter_colonne(
                cur, "employes", "badge_rfid", "VARCHAR(64) NULL"
            )

            ajouter_colonne(
                cur, "employes", "actif",
                "TINYINT(1) NOT NULL DEFAULT 1"
            )

            ajouter_colonne(
                cur, "mouvements", "date_mouvement",
                "TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
            )

            # --------------------------------------------
            # INDEX ET CLES ETRANGERES
            # --------------------------------------------

            print("\n3) Index et cles etrangeres")

            essayer(
                cur,
                "ALTER TABLE produits ADD UNIQUE INDEX uq_produits_rfid (rfid_tag)",
                "Index RFID"
            )

            essayer(
                cur,
                "ALTER TABLE produits ADD CONSTRAINT fk_prod_cat FOREIGN KEY (categorie_id) REFERENCES categories(id)",
                "FK categorie"
            )

            essayer(
                cur,
                "ALTER TABLE produits ADD CONSTRAINT fk_prod_four FOREIGN KEY (fournisseur_id) REFERENCES fournisseurs(id)",
                "FK fournisseur"
            )

            essayer(
                cur,
                "ALTER TABLE produits ADD CONSTRAINT fk_prod_emp FOREIGN KEY (emplacement_id) REFERENCES emplacements(id)",
                "FK emplacement"
            )

            essayer(
                cur,
                "ALTER TABLE ordres ADD CONSTRAINT fk_ordre_employe FOREIGN KEY (employe_id) REFERENCES employes(id)",
                "FK ordre employe"
            )

            essayer(
                cur,
                "ALTER TABLE ordre_lignes ADD CONSTRAINT fk_ligne_ordre FOREIGN KEY (ordre_id) REFERENCES ordres(id) ON DELETE CASCADE",
                "FK lignes ordre"
            )

            essayer(
                cur,
                "ALTER TABLE ordre_lignes ADD INDEX idx_ligne_ref (reference)",
                "Index lignes"
            )

            essayer(
                cur,
                "ALTER TABLE mouvements ADD INDEX idx_mouv_ref (reference)",
                "Index mouvements"
            )

            # --------------------------------------------
            # DONNEES D'EXEMPLE
            # --------------------------------------------

            print("\n4) Insertion des donnees")

            for nom in CATEGORIES:

                cur.execute(
                    "INSERT IGNORE INTO categories (nom) VALUES (%s)",
                    (nom,)
                )

            for fournisseur in FOURNISSEURS:

                cur.execute("""
                    INSERT IGNORE INTO fournisseurs
                    (nom, email, telephone, ville)
                    VALUES (%s, %s, %s, %s)
                """, fournisseur)

            for emplacement in emplacements():

                cur.execute("""
                    INSERT IGNORE INTO emplacements
                    (code, rayon, etagere, position, led_id)
                    VALUES (%s, %s, %s, %s, %s)
                """, emplacement)

            # Employes

            for nom, role, badge in EMPLOYES:

                cur.execute(
                    "SELECT id FROM employes WHERE nom = %s",
                    (nom,)
                )

                if cur.fetchone() is None:

                    cur.execute("""
                        INSERT INTO employes
                        (nom, role, badge_rfid)
                        VALUES (%s, %s, %s)
                    """, (nom, role, badge))

            # Produits

            nouveaux = 0

            for i, produit in enumerate(PRODUITS, start=1):

                ref, nom, cat, four, emp, qte, seuil, prix, desc = produit

                cur.execute(
                    "SELECT 1 FROM produits WHERE reference = %s",
                    (ref,)
                )

                if cur.fetchone():
                    continue

                # TAG RFID FICTIF POUR TEST
                tag = f"E200{i:08X}"

                cur.execute("""
                    INSERT INTO produits (
                        reference,
                        nom,
                        quantite,
                        seuil_minimum,
                        description,
                        prix_unitaire,
                        rfid_tag,
                        categorie_id,
                        fournisseur_id,
                        emplacement_id
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s,
                        (SELECT id FROM categories WHERE nom = %s),
                        (SELECT id FROM fournisseurs WHERE nom = %s),
                        (SELECT id FROM emplacements WHERE code = %s)
                    )
                """, (
                    ref, nom, qte, seuil, desc, prix, tag,
                    cat, four, emp
                ))

                cur.execute("""
                    INSERT INTO mouvements
                    (reference, type_mouvement, quantite)
                    VALUES (%s, 'ENTREE', %s)
                """, (ref, qte))

                nouveaux += 1

            print(f"  {nouveaux} nouveau(x) produit(s) ajoute(s)")

            # --------------------------------------------
            # VUE DES ALERTES
            # --------------------------------------------

            print("\n5) Creation de la vue des alertes")

            essayer(cur, """
                CREATE OR REPLACE VIEW v_alertes_stock AS
                SELECT
                    p.reference,
                    p.nom,
                    p.quantite,
                    p.seuil_minimum,
                    (p.seuil_minimum - p.quantite) AS manquant,
                    f.nom AS fournisseur,
                    e.code AS emplacement
                FROM produits p
                LEFT JOIN fournisseurs f
                    ON f.id = p.fournisseur_id
                LEFT JOIN emplacements e
                    ON e.id = p.emplacement_id
                WHERE p.quantite <= p.seuil_minimum
            """, "Vue v_alertes_stock")

        cnx.commit()

        # --------------------------------------------
        # RESUME
        # --------------------------------------------

        print("\n========== RESUME ==========")

        with cnx.cursor() as cur:

            tables = [
                "categories",
                "fournisseurs",
                "emplacements",
                "produits",
                "employes",
                "mouvements",
                "ordres",
                "ordre_lignes"
            ]

            for table in tables:

                cur.execute(f"SELECT COUNT(*) FROM `{table}`")

                nombre = cur.fetchone()[0]

                print(f"{table:<15} : {nombre} ligne(s)")

        print("\nBase de donnees initialisee avec succes !")

    except Exception as erreur:

        if cnx:
            cnx.rollback()

        print("\nERREUR :", erreur)

        raise

    finally:

        if cnx:
            cnx.close()


# ============================================================
# 6. EXECUTION
# ============================================================

if __name__ == "__main__":
    main()
