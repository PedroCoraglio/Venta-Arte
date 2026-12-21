"""Agrega las fotos adicionales y el alto y ancho de las pinturas. Se ejecuta UNA sola vez.

Antes guarda una copia de la base en project_antes_de_migrar_3.db."""
import os
import sqlite3
import sys

from config import BASE_DIR, DATABASE

COPIA = os.path.join(BASE_DIR, "project_antes_de_migrar_3.db")

# id: (título, alto, ancho). Cuál es el alto y cuál el ancho salió de la forma de cada foto.
MEDIDAS = {
    1: ("La pareja", 60, 110),
    2: ("La Ciudad Abandonada", 70, 50),
    3: ("Las Piedras", 80, 70),
    4: ("La Playa", 110, 100),
}

db = sqlite3.connect(DATABASE, isolation_level=None)
if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'product_photos'").fetchone():
    sys.exit("La base ya está migrada.")
if os.path.exists(COPIA):
    sys.exit("Ya existe la copia de seguridad; no la piso.")
copia = sqlite3.connect(COPIA)
db.backup(copia)
copia.close()

db.execute("BEGIN")
db.execute("""CREATE TABLE product_photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    image_path TEXT NOT NULL
)""")
db.execute("ALTER TABLE products ADD COLUMN height_cm REAL")
db.execute("ALTER TABLE products ADD COLUMN width_cm REAL")
for product_id, (titulo, alto, ancho) in MEDIDAS.items():
    db.execute("UPDATE products SET height_cm = ?, width_cm = ?, measures = ? WHERE id = ? AND title = ?",
               (alto, ancho, f"{alto} x {ancho} cm (alto x ancho)", product_id, titulo))
db.execute("COMMIT")
print("Listo.")
