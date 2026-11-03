from app import connecter_bdd

conn = connecter_bdd()
cursor = conn.cursor()

cursor.execute("SHOW TABLES")

print("\n===== DATABASE TABLES =====")

for table in cursor.fetchall():
    print(table[0])

cursor.close()
conn.close()