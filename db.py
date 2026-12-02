"""
Connexion unique a la base MySQL/MariaDB.
Tous les autres fichiers font :  from db import connecter_bdd

- Si AIVEN_HOST est defini dans .env : connexion Aiven (SSL).
- Sinon : base locale (XAMPP / phpMyAdmin) avec DB_HOST, DB_USER, ... (valeurs par defaut ci-dessous).
"""
import os
import pymysql

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass  # sans python-dotenv, on utilise les variables d'environnement / valeurs par defaut


def connecter_bdd():
    if os.environ.get("AIVEN_HOST"):
        return pymysql.connect(
            host=os.environ["AIVEN_HOST"],
            port=int(os.environ.get("AIVEN_PORT", "3306")),
            user=os.environ["AIVEN_USER"],
            password=os.environ["AIVEN_PASSWORD"],
            database=os.environ["AIVEN_DATABASE"],
            charset="utf8mb4",
            ssl_ca=os.environ.get("AIVEN_CA_CERT"),
            connect_timeout=10,
            autocommit=False,
        )
    return pymysql.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        port=int(os.environ.get("DB_PORT", "3306")),
        user=os.environ.get("DB_USER", "root"),
        password=os.environ.get("DB_PASSWORD", ""),   # XAMPP : mot de passe vide par defaut
        database=os.environ.get("DB_NAME", "demonstrateur"),
        charset="utf8mb4",
        connect_timeout=10,
        autocommit=False,
    )
