"""Agrega el tipo de obra (única o utilitaria), el stock y las cantidades del carrito. Se ejecuta UNA sola vez.

Antes guarda una copia de la base en project_antes_de_migrar_4.db."""
import os
import sqlite3
import sys

from config import BASE_DIR, DATABASE

COPIA = os.path.join(BASE_DIR, "project_antes_de_migrar_4.db")

db = sqlite3.connect(DATABASE, isolation_level=None)
if "stock" in [columna[1] for columna in db.execute("PRAGMA table_info(products)")]:
    sys.exit("La base ya está migrada.")
if os.path.exists(COPIA):
    sys.exit("Ya existe la copia de seguridad; no la piso.")
copia = sqlite3.connect(COPIA)
db.backup(copia)
copia.close()

db.execute("BEGIN")
# Todo lo ya publicado queda como único; las utilitarias se cambian desde "Editar"
db.execute("ALTER TABLE products ADD COLUMN kind TEXT NOT NULL DEFAULT 'unica' CHECK (kind IN ('unica', 'utilitaria'))")
db.execute("ALTER TABLE products ADD COLUMN stock INTEGER NOT NULL DEFAULT 1 CHECK (stock >= 0)")
# El stock reemplaza a "available": 0 es vendida
db.execute("UPDATE products SET stock = available")
db.execute("ALTER TABLE products DROP COLUMN available")
db.execute("ALTER TABLE cart ADD COLUMN quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0)")
db.execute("COMMIT")
print("Listo.")
