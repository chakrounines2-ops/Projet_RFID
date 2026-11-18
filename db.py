"""
Connexion unique a la base MySQL/MariaDB locale (XAMPP / phpMyAdmin).
Tous les autres fichiers font :  from db import connecter_bdd
"""
import os
import pymysql

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass  # sans python-dotenv, on utilise les valeurs par defaut ci-dessous


def connecter_bdd():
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
