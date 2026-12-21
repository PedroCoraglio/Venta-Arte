"""Saca el peso y el estilo de todas las obras. Se ejecuta UNA sola vez, después de migrar.py.

Antes guarda una copia de la base en project_antes_de_migrar_2.db."""
import os
import sqlite3
import sys

from config import BASE_DIR, DATABASE

COPIA = os.path.join(BASE_DIR, "project_antes_de_migrar_2.db")

db = sqlite3.connect(DATABASE, isolation_level=None)
columnas = [fila[1] for fila in db.execute("PRAGMA table_info(products)")]
if "weight" not in columnas:
    sys.exit("La base ya está migrada.")
if os.path.exists(COPIA):
    sys.exit("Ya existe la copia de seguridad; no la piso.")
copia = sqlite3.connect(COPIA)
db.backup(copia)
copia.close()

db.execute("BEGIN")
db.execute("ALTER TABLE products DROP COLUMN weight")
db.execute("ALTER TABLE products DROP COLUMN style")
db.execute("COMMIT")
print("Listo: las obras ya no tienen peso ni estilo.")
