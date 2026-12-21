"""Pasa la base vieja (paintings + ceramics) al esquema nuevo (products).

Se ejecuta UNA sola vez:  python migrar.py NOMBRE_DE_LA_ADMINISTRADORA
Si algo falla, no se guarda ningún cambio.
"""
import sqlite3
import sys

from config import DATABASE

PASOS = [
    """CREATE TABLE products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        category TEXT NOT NULL CHECK (category IN ('pintura', 'ceramica')),
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        image_path TEXT NOT NULL,
        price INTEGER NOT NULL CHECK (price > 0),
        weight TEXT NOT NULL,
        style TEXT NOT NULL,
        measures TEXT NOT NULL,
        technique TEXT NOT NULL,
        available INTEGER NOT NULL DEFAULT 1,
        date_publication TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    # Las medidas de las pinturas estaban en metros pero sin unidad.
    """INSERT INTO products (category, title, description, image_path, price, weight, style, measures, technique, date_publication)
       SELECT 'pintura', title, description, image_path, CAST(price AS INTEGER), CAST(weight AS TEXT), style,
              CASE WHEN measures LIKE '%m%' THEN measures ELSE measures || ' m' END, technique, date_publication
       FROM paintings ORDER BY id""",
    """INSERT INTO products (category, title, description, image_path, price, weight, style, measures, technique, date_publication)
       SELECT 'ceramica', title, description, image_path, CAST(price AS INTEGER), weight, style, measures, technique, date_publication
       FROM ceramics ORDER BY id""",
    "DROP TABLE paintings",
    "DROP TABLE ceramics",
    "DROP TABLE cart",
    """CREATE TABLE cart (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        date_added TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, product_id)
    )""",
    "ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN email TEXT",
    "ALTER TABLE users ADD COLUMN accepts_promos INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN last_seen TEXT",
    "ALTER TABLE users ADD COLUMN reminder_sent_at TEXT",
    "ALTER TABLE users ADD COLUMN comeback_until TEXT",
    "CREATE UNIQUE INDEX users_username ON users (username)",
]


def main():
    if len(sys.argv) != 2:
        sys.exit("Uso: python migrar.py NOMBRE_DE_LA_ADMINISTRADORA")
    db = sqlite3.connect(DATABASE, isolation_level=None)
    if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'products'").fetchone():
        sys.exit("La base ya está migrada.")
    if db.execute("SELECT COUNT(*) FROM cart").fetchone()[0]:
        print("Aviso: los carritos guardados se van a vaciar.")
    db.execute("BEGIN")
    try:
        for paso in PASOS:
            db.execute(paso)
        cambios = db.execute("UPDATE users SET is_admin = 1 WHERE username = ?", (sys.argv[1],)).rowcount
        if cambios != 1:
            raise RuntimeError("No existe ese usuario")
        db.execute("COMMIT")
    except Exception as e:
        db.execute("ROLLBACK")
        sys.exit(f"No se cambió nada. Error: {e}")
    print("Listo. Productos:", db.execute("SELECT COUNT(*) FROM products").fetchone()[0])


if __name__ == "__main__":
    main()
