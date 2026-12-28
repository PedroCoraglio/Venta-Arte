"""Pruebas automáticas:  python -m unittest tests
Usan una base y una carpeta temporales: no tocan los datos reales."""
import io
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import unquote

import config

TMP = tempfile.mkdtemp()
shutil.copy(config.DATABASE, os.path.join(TMP, "base.db"))
config.IMAGE_DIR = TMP
_cwd = os.getcwd()
os.chdir(TMP)  # Las sesiones de prueba también van a la carpeta temporal
import app as web  # noqa: E402
import enviar_recordatorios as mails  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

JPG = b"\xff\xd8\xff\xe0" + b"0" * 50


def tearDownModule():
    os.chdir(_cwd)
    shutil.rmtree(TMP, ignore_errors=True)


class Navegador:
    """Un visitante que manda el código CSRF, como hace la página."""
    def __init__(self):
        self.c = web.app.test_client()

    def get(self, url):
        return self.c.get(url)

    def post(self, url, **data):
        html = self.c.get("/register").data.decode() + self.c.get("/cuenta").data.decode()
        token = re.search(r'name="csrf_token" value="(\w+)"', html).group(1)
        return self.c.post(url, data={"csrf_token": token, **data}, content_type="multipart/form-data")

    def registrar(self, nombre, **extra):
        return self.post("/register", username=nombre, password="clave-123", confirmation="clave-123", **extra)


class Pruebas(unittest.TestCase):
    def setUp(self):
        config.DATABASE = os.path.join(TMP, self.id() + ".db")
        shutil.copy(os.path.join(TMP, "base.db"), config.DATABASE)
        self.sql("DELETE FROM cart")
        self.sql("DELETE FROM users")
        self.sql("DELETE FROM product_photos")
        self.sql("DELETE FROM products")
        for i, precio in ((1, 1000), (2, 2000)):
            self.sql("""INSERT INTO products (id, category, title, description, image_path, price, measures, technique)
                        VALUES (?, 'pintura', ?, 'd', '/x.jpg', ?, 'm', 't')""", i, f"Obra {i}", precio)
        self.sql("INSERT INTO users (username, hash, is_admin) VALUES ('admin', ?, 1)", generate_password_hash("clave-123"))

    def sql(self, consulta, *valores):
        db = sqlite3.connect(config.DATABASE)
        filas = db.execute(consulta, valores).fetchall()
        db.commit()
        db.close()
        return filas

    def admin(self):
        n = Navegador()
        n.post("/login", username="admin", password="clave-123")
        return n

    def obra(self, **cambios):
        return {"category": "ceramica", "title": "Taza", "price": "500", "measures": "m", "kind": "unica",
                "technique": "t", "description": "d", "image": (io.BytesIO(JPG), "foto.jpg"), **cambios}

    def test_paginas(self):
        for url in ("/", "/sobre-mi", "/blog", "/pintura", "/ceramica", "/producto/1", "/login", "/register", "/cart"):
            self.assertEqual(Navegador().get(url).status_code, 200, url)
        self.assertEqual(Navegador().get("/producto/999").status_code, 404)

    def test_solo_admin(self):
        urls = ("/new_post", "/producto/1/editar", "/new_blog", "/producto/1/eliminar", "/producto/1/stock", "/blog/2/eliminar")
        blogs = self.sql("SELECT COUNT(*) FROM blogs")
        comun = Navegador()
        comun.registrar("ana")
        for url in urls:
            self.assertEqual(Navegador().post(url, content="x").location, "/login", url)
            self.assertEqual(comun.post(url, content="x").status_code, 403, url)
        self.assertEqual(self.sql("SELECT COUNT(*), SUM(stock) FROM products"), [(2, 2)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM blogs"), blogs)

    def test_csrf(self):
        a = self.admin()
        self.assertEqual(a.c.post("/producto/1/eliminar").status_code, 400)
        self.assertEqual(a.c.post("/producto/1/eliminar", data={"csrf_token": "ñ"}).status_code, 400)
        self.assertEqual(web.app.test_client().post("/cart/agregar/1").status_code, 400)

    def test_admin_publica_vende_y_borra(self):
        a = self.admin()
        for _ in range(2):
            self.assertEqual(a.post("/new_post", **self.obra()).status_code, 302)
        fotos = self.sql("SELECT image_path FROM products WHERE title = 'Taza'")
        self.assertEqual(len(set(fotos)), 2)
        a.post("/producto/1/stock", stock="0")
        self.assertIn("Vendida", a.get("/pintura").data.decode())
        a.post("/producto/1/eliminar")
        self.assertEqual(a.get("/producto/1").status_code, 404)
        a.post("/new_blog", content="hola blog")
        self.assertIn(b"hola blog", a.get("/blog").data)

    def test_publicacion_invalida(self):
        a = self.admin()
        for cambio in ({"price": "abc"}, {"price": "0"}, {"price": "²"}, {"category": "otra"}, {"title": ""},
                       {"image": (io.BytesIO(b"<script>"), "foto.jpg")}):
            self.assertEqual(a.post("/new_post", **self.obra(**cambio)).status_code, 400, cambio)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM products"), [(2,)])

    def test_descripcion_opcional(self):
        a = self.admin()
        url = a.post("/new_post", **self.obra(description="")).location
        self.assertNotIn("Sobre la obra", a.get(url).data.decode())

    def test_editar(self):
        a = self.admin()
        self.assertIn('value="Obra 1"', a.get("/producto/1/editar").data.decode())
        datos = self.obra(title="Obra nueva", description="Ahora sí")
        del datos["image"]
        self.assertEqual(a.post("/producto/1/editar", **datos).location, "/producto/1")
        self.assertEqual(self.sql("SELECT title, category, price, description, image_path FROM products WHERE id = 1"),
                         [("Obra nueva", "ceramica", 500, "Ahora sí", "/x.jpg")])
        a.post("/producto/1/editar", **self.obra())
        self.assertNotEqual(self.sql("SELECT image_path FROM products WHERE id = 1"), [("/x.jpg",)])
        for cambio in ({"price": "abc"}, {"title": ""}, {"image": (io.BytesIO(b"no"), "f.jpg")}):
            self.assertEqual(a.post("/producto/1/editar", **self.obra(**cambio)).status_code, 400, cambio)
        self.assertEqual(a.get("/producto/999/editar").status_code, 404)

    def test_foto_muy_pesada(self):
        def grande():
            return io.BytesIO(JPG + b"0" * 11 * 1024 * 1024), "f.jpg"
        a = self.admin()
        self.assertEqual(a.post("/new_post", **self.obra(image=grande())).status_code, 400)
        self.assertEqual(a.post("/new_post", **self.obra(photos=[grande()])).status_code, 400)
        with mock.patch.dict(web.app.config, MAX_CONTENT_LENGTH=1024 * 1024):
            self.assertEqual(a.post("/new_post", **self.obra(image=grande())).status_code, 413)

    def test_varias_fotos(self):
        def fotos(n):
            return [(io.BytesIO(JPG), "f.jpg") for _ in range(n)]
        a = self.admin()
        url = a.post("/new_post", **self.obra(photos=fotos(2))).location
        self.assertEqual(a.get(url).data.count(b'class="carousel-item'), 3)
        ids = [i for i, in self.sql("SELECT id FROM product_photos ORDER BY id")]
        self.assertIn(b"remove_photo", a.get(url + "/editar").data)
        # Editar otra obra no puede quitar las fotos de esta
        a.post("/producto/1/editar", **self.obra(remove_photo=str(ids[0])))
        self.assertEqual(self.sql("SELECT COUNT(*) FROM product_photos"), [(2,)])
        self.assertEqual(a.post(url + "/editar", **self.obra(photos=fotos(7))).status_code, 400)
        self.assertEqual(a.post(url + "/editar", **self.obra(photos=fotos(7), remove_photo=str(ids[0]))).status_code, 302)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM product_photos"), [(8,)])
        self.assertEqual(a.post(url + "/editar", **self.obra(photos=[(io.BytesIO(b"no"), "f.jpg")])).status_code, 400)
        a.post(url + "/eliminar")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM product_photos"), [(0,)])

    def test_living(self):
        a = self.admin()
        cuadro = {"category": "pintura", "measures": "", "height_cm": "70", "width_cm": "140"}
        url = a.post("/new_post", **self.obra(**cuadro)).location
        html = a.get(url).data.decode()
        self.assertIn("left: 25.0%; bottom: 50.0%; width: 50.0%", html)  # Siempre a escala
        self.assertIn("width: 147.37%", html)  # Encuadre cercano
        url_grande = a.post("/new_post", **self.obra(**{**cuadro, "width_cm": "200"})).location
        self.assertIn('style="left: 0.0%; top: 0.0%; width: 100.0%; height: 100.0%"', a.get(url_grande).data.decode())
        self.assertIn("70 x 140 cm (alto x ancho)", html)
        for alto, ancho in (("70", "270"), ("210", "70")):  # No entran en la pared
            url = a.post("/new_post", **self.obra(**{**cuadro, "height_cm": alto, "width_cm": ancho})).location
            self.assertNotIn("living-art", a.get(url).data.decode())
        self.assertNotIn("living-art", a.get(a.post("/new_post", **self.obra()).location).data.decode())
        for malo in ("", "0", "abc", "-5", "1.10 m"):
            self.assertEqual(a.post("/new_post", **self.obra(**{**cuadro, "height_cm": malo})).status_code, 400, malo)
        self.assertEqual(a.post("/new_post", **self.obra(**{**cuadro, "height_cm": "70,5"})).status_code, 302)

    def test_carrito_pasa_a_la_cuenta(self):
        n = Navegador()
        n.post("/cart/agregar/1")
        n.registrar("ana")
        n.post("/logout")
        self.assertNotIn(b"Obra 1", n.get("/cart").data)
        n.post("/cart/agregar/1")
        n.post("/cart/agregar/2")
        n.post("/login", username="ana", password="clave-123")
        self.assertEqual(self.sql("SELECT product_id FROM cart ORDER BY 1"), [(1,), (2,)])

    def test_sesion_se_renueva(self):
        n = Navegador()
        n.get("/login")
        antes = n.c.get_cookie("session").value
        n.registrar("ana")
        self.assertNotEqual(antes, n.c.get_cookie("session").value)

    def test_carritos_separados(self):
        ana, beto = Navegador(), Navegador()
        ana.registrar("ana")
        beto.registrar("beto")
        ana.post("/cart/agregar/1")
        beto.post("/cart/quitar/1")
        beto.post("/cart/vaciar")
        self.assertIn(b"Obra 1", ana.get("/cart").data)

    def test_compra(self):
        n = Navegador()
        for i in (1, 1, 2):
            n.post(f"/cart/agregar/{i}")
        texto = unquote(n.post("/checkout").location)
        self.assertEqual(texto.count("Obra 1"), 1)
        self.assertIn("Total: $3.000", texto)
        self.assertIn(b"Obra 1", n.get("/cart").data)
        self.sql("UPDATE products SET stock = 0 WHERE id = 1")
        self.assertIn("Total: $2.000", unquote(n.post("/checkout").location))
        n.post("/cart/quitar/2")
        self.assertEqual(n.post("/checkout").location, "/cart")

    def test_tipos_y_stock(self):
        a = self.admin()
        # Las pinturas y las cerámicas únicas valen 1, aunque manden otro stock
        cuadro = {"category": "pintura", "height_cm": "70", "width_cm": "50", "kind": "utilitaria", "stock": "9"}
        for datos in (cuadro, {"kind": "unica", "stock": "9"}):
            url = a.post("/new_post", **self.obra(**datos)).location
            self.assertEqual(self.sql("SELECT kind, stock FROM products ORDER BY id DESC LIMIT 1"), [("unica", 1)])
        a.post(url + "/stock", stock="5")
        a.post(url + "/stock", stock="0")
        a.post(url + "/editar", **self.obra())  # Editar no la vuelve a poner a la venta
        self.assertEqual(self.sql("SELECT stock FROM products ORDER BY id DESC LIMIT 1"), [(0,)])
        self.assertNotIn("ncargar", Navegador().get(url).data.decode())

        for malo in ({"kind": ""}, {"kind": "otra"}, {"kind": "utilitaria"}, {"kind": "utilitaria", "stock": "-1"},
                     {"kind": "utilitaria", "stock": "1.5"}):
            self.assertEqual(a.post("/new_post", **self.obra(**malo)).status_code, 400, malo)
        url = a.post("/new_post", **self.obra(kind="utilitaria", stock="6")).location
        self.assertIn('name="stock" type="number" min="0" max="9999" value="6"', a.get(url + "/editar").data.decode())
        for enviado, queda in (("4", 4), ("", 4), ("abc", 4), ("0", 0)):
            a.post(url + "/stock", stock=enviado)
            self.assertEqual(self.sql("SELECT stock FROM products ORDER BY id DESC LIMIT 1"), [(queda,)])
        catalogo = Navegador().get("/ceramica").data.decode()
        self.assertIn("Vendida", catalogo)
        self.assertIn("Se puede encargar", catalogo)

    def test_encargos(self):
        self.sql("""INSERT INTO products (id, category, title, description, image_path, price, measures, technique, kind, stock)
                    VALUES (5, 'ceramica', 'Taza', '', '/x.jpg', 100, 'm', 't', 'utilitaria', 4)""")
        anonimo, ana = Navegador(), Navegador()
        ana.registrar("ana")
        for n in (anonimo, ana):  # El carrito de la sesión y el de la base se comportan igual
            n.post("/cart/agregar/5", quantity="3")
            n.post("/cart/agregar/1", quantity="7")  # Única: siempre una sola
            texto = unquote(n.post("/checkout").location)
            self.assertIn("- Taza x 3: $300\n", texto)
            self.assertIn("- Obra 1: $1.000\n", texto)
            self.assertIn("Total: $1.300", texto)
            n.post("/cart/cantidad/5", quantity="6")
            for malo in ("0", "-1", "abc", "100", "²"):
                n.post("/cart/cantidad/5", quantity=malo)
            n.post("/cart/cantidad/1", quantity="3")
            n.post("/cart/cantidad/2", quantity="3")  # No está en el carrito
            texto = unquote(n.post("/checkout").location)
            self.assertIn("- Taza x 6: $600 (4 en stock y 2 por encargo)\n", texto)
            self.assertIn("Total: $1.600", texto)
            self.assertIn("4 en stock y 2 por encargo", n.get("/cart").data.decode())

        self.sql("UPDATE products SET stock = 0")
        self.assertIn(">Encargar</button>", Navegador().get("/producto/5").data.decode())
        texto = unquote(anonimo.post("/checkout").location)
        self.assertIn("quiero encargar", texto)
        self.assertIn("- Taza x 6: $600 (por encargo)\n", texto)
        self.assertNotIn("Obra 1", texto)
        nuevo = Navegador()
        nuevo.post("/cart/agregar/1")
        self.assertIn("vacío", nuevo.get("/cart").data.decode())
        nuevo.post("/cart/agregar/5", quantity="12")
        nuevo.registrar("beto")
        self.assertIn("Taza x 12", unquote(nuevo.post("/checkout").location))

    def test_registro_invalido(self):
        n = Navegador()
        self.assertEqual(n.registrar("admin").status_code, 400)
        self.assertEqual(n.registrar("ana", email="mal").status_code, 400)
        self.assertEqual(n.registrar("ana", accepts_promos="1").status_code, 400)
        self.assertEqual(n.post("/login", username="admin", password="mala").location, "/login")

    def test_descuento_por_antiguedad(self):
        n = Navegador()
        n.registrar("ana")
        n.post("/cart/agregar/1")
        texto = unquote(n.post("/checkout").location)
        self.assertIn("Total: $1.000", texto)
        self.assertNotIn("escuento", texto)
        self.sql("UPDATE users SET date = datetime('now', '-366 days') WHERE username = 'ana'")
        texto = unquote(n.post("/checkout").location)
        for linea in ("- Obra 1: $1.000", "Subtotal: $1.000", "Descuento del 10%: -$100",
                      "Motivo del descuento: " + config.MOTIVO_ANTIGUEDAD, "Total con descuento: $900"):
            self.assertIn(linea + "\n", texto)
        for url in ("/cart", "/cuenta"):
            self.assertIn(config.MOTIVO_ANTIGUEDAD, n.get(url).data.decode())

    def test_recordatorio(self):
        n = Navegador()
        n.registrar("ana", email="ana@example.com", accepts_promos="1")
        n.post("/logout")
        with mock.patch.object(config, "SMTP_HOST", "x"), mock.patch.object(config, "MAIL_FROM", "v@example.com"), \
                mock.patch.object(sys, "argv", ["x", "--enviar"]), mock.patch("smtplib.SMTP") as smtp, mock.patch("builtins.print"):
            enviar = smtp.return_value.__enter__.return_value.send_message
            mails.main()
            self.assertEqual(enviar.call_count, 0)  # Entró hoy
            self.sql("UPDATE users SET last_seen = datetime('now', '-31 days') WHERE username = 'ana'")
            mails.main()
            mails.main()
            self.assertEqual(enviar.call_count, 1)  # No se repite
        n.post("/login", username="ana", password="clave-123")
        n.post("/cart/agregar/1")
        texto = unquote(n.post("/checkout").location)
        self.assertIn("Motivo del descuento: " + config.MOTIVO_REGRESO, texto)
        self.assertIn("Total con descuento: $900", texto)
        baja = re.search(r"/baja/\S+", enviar.call_args[0][0].get_content()).group(0)
        self.assertEqual(n.get(baja).status_code, 200)
        self.assertEqual(self.sql("SELECT accepts_promos FROM users WHERE username = 'ana'"), [(1,)])
        n.post(baja)
        self.assertEqual(self.sql("SELECT accepts_promos FROM users WHERE username = 'ana'"), [(0,)])
        self.assertEqual(n.get("/baja/falso").status_code, 404)


if __name__ == "__main__":
    unittest.main()
