import os
import re
import secrets
import sqlite3
from collections import Counter
from datetime import datetime, timedelta
from functools import wraps
from getpass import getpass
from urllib.parse import quote

import click
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from flask_session import Session
from itsdangerous import BadSignature, URLSafeSerializer
from werkzeug.security import check_password_hash, generate_password_hash

import config

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["MAX_CONTENT_LENGTH"] = 60 * 1024 * 1024  # Todas las fotos juntas, hasta 60 MB
Session(app)

CATEGORIAS = {"pintura": "Pinturas", "ceramica": "Cerámica"}
TIPOS = {"unica": "Única (escultura, pieza irrepetible)", "utilitaria": "Utilitaria (tazas, platos, etc.)"}
MAX_FOTO = 10 * 1024 * 1024  # 10 MB cada foto
MAX_EXTRAS = 8               # Fotos además de la principal


#  Base de datos

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(config.DATABASE)
        g.db.row_factory = sqlite3.Row  # Para acceder a columnas por nombre
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


#  Antes y después de cada pedido

@app.before_request
def cargar_usuario():
    """Deja en g.user al usuario que inició sesión (o None)."""
    g.user = None
    if request.endpoint == "static" or "user_id" not in session:
        return
    db = get_db()
    g.user = db.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    if g.user is None:  # La cuenta ya no existe
        session.clear()
        return
    # Guardamos la última visita, como mucho una vez por día
    if (g.user["last_seen"] or "")[:10] != datetime.utcnow().strftime("%Y-%m-%d"):
        db.execute("UPDATE users SET last_seen = CURRENT_TIMESTAMP WHERE id = ?", (g.user["id"],))
        db.commit()


@app.before_request
def verificar_csrf():
    """Cada formulario lleva un código secreto. Si falta, no salió de nuestra página."""
    if request.method == "POST":
        enviado = request.form.get("csrf_token", "")
        if not secrets.compare_digest(enviado.encode(), session.get("csrf_token", "").encode()) or not enviado:
            abort(400)


def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)
    return session["csrf_token"]


@app.after_request
def after_request(response):
    """Las páginas no se guardan en el navegador, pero las fotos y los estilos sí."""
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(413)
def mostrar_error(error):
    mensajes = {
        400: "El formulario venció. Volvé atrás, recargá la página y probá de nuevo.",
        403: "No tenés permiso para hacer eso.",
        404: "No encontramos esa página.",
        413: "Las fotos son demasiado pesadas (máximo 60 MB entre todas).",
    }
    return render_template("error.html", mensaje=mensajes[error.code]), error.code


def admin_required(f):
    """Solo deja pasar a la administradora."""
    @wraps(f)
    def decorada(*args, **kwargs):
        if g.user is None:
            flash("Iniciá sesión para continuar.", "error")
            return redirect(url_for("login"))
        if not g.user["is_admin"]:
            abort(403)
        return f(*args, **kwargs)
    return decorada


# Ayudas para plantillas

@app.template_filter("pesos")
def pesos(valor):
    """35000 -> $35.000"""
    return "$" + f"{round(valor):,}".replace(",", ".")


@app.template_filter("fecha")
def fecha(valor):
    """La base guarda la hora universal; Argentina tiene 3 horas menos."""
    local = datetime.strptime(valor, "%Y-%m-%d %H:%M:%S") - timedelta(hours=3)
    return local.strftime("%d/%m/%Y")


@app.context_processor
def datos_comunes():
    return {"csrf_token": csrf_token, "user": g.get("user"), "categorias": CATEGORIAS, "tipos": TIPOS}


# Páginas generales

@app.route("/")
def index():
    ultimas = get_db().execute(
        "SELECT * FROM products WHERE stock > 0 ORDER BY date_publication DESC LIMIT 3").fetchall()
    return render_template("index.html", products=ultimas)


@app.route("/sobre-mi")
def about():
    return render_template("about.html")


@app.route("/blog")
def blog():
    blogs = get_db().execute("SELECT * FROM blogs ORDER BY date_publication DESC").fetchall()
    return render_template("blog.html", publications=blogs)


@app.route("/new_blog", methods=["POST"])
@admin_required
def new_blog():
    content = request.form.get("content", "").strip()
    if content:
        db = get_db()
        db.execute("INSERT INTO blogs (content) VALUES (?)", (content,))
        db.commit()
    else:
        flash("Tenés que escribir algo.", "error")
    return redirect(url_for("blog"))


@app.route("/blog/<int:blog_id>/eliminar", methods=["POST"])
@admin_required
def delete_blog(blog_id):
    db = get_db()
    db.execute("DELETE FROM blogs WHERE id = ?", (blog_id,))
    db.commit()
    return redirect(url_for("blog"))


#  Productos

@app.route("/<any(pintura, ceramica):category>")
def catalog(category):
    products = get_db().execute(
        "SELECT * FROM products WHERE category = ? ORDER BY stock > 0 DESC, date_publication DESC",
        (category,)).fetchall()
    return render_template("catalog.html", products=products, title=CATEGORIAS[category])


def buscar_producto(product_id):
    product = get_db().execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if product is None:
        abort(404)
    return product


@app.route("/producto/<int:product_id>")
def product(product_id):
    product = buscar_producto(product_id)
    return render_template("product.html", product=product, photos=fotos_de(product_id),
                           living=ubicar_en_living(product), in_cart=product_id in cantidades_del_carrito())


def extension_de_imagen(image):
    """Mira los primeros bytes: el nombre del archivo puede mentir, el contenido no."""
    inicio = image.stream.read(12)
    image.stream.seek(0)
    if inicio.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if inicio.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if inicio[:4] == b"RIFF" and inicio[8:12] == b"WEBP":
        return "webp"
    return None


def es_foto_valida(image):
    pesada = image.seek(0, os.SEEK_END) > MAX_FOTO
    image.seek(0)
    return not pesada and extension_de_imagen(image) is not None


def leer_formulario(product=None):
    """Lee y revisa los datos de una obra. Devuelve (datos, foto principal, fotos extra, error)."""
    campos = ["category", "title", "price", "measures", "height_cm", "width_cm", "technique", "description",
              "kind", "stock"]
    form = {campo: request.form.get(campo, "").strip() for campo in campos}
    image = request.files.get("image") or None
    extras = [foto for foto in request.files.getlist("photos") if foto]

    # Las pinturas llevan alto y ancho; las cerámicas, un texto libre
    es_pintura = form["category"] == "pintura"
    obligatorios = ["category", "title", "price", "technique"]
    obligatorios += ["height_cm", "width_cm"] if es_pintura else ["measures", "kind"]

    # Solo las cerámicas utilitarias llevan stock; todo lo demás es único
    if es_pintura:
        form["kind"] = "unica"
    es_utilitaria = form["kind"] == "utilitaria"
    if es_utilitaria:
        obligatorios.append("stock")

    quedan = 0
    if product is not None:
        quedan = sum(str(foto["id"]) not in request.form.getlist("remove_photo") for foto in fotos_de(product["id"]))

    error = None
    if form["category"] and form["category"] not in CATEGORIAS:
        error = "La categoría no es válida."
    elif form["kind"] and form["kind"] not in TIPOS:
        error = "El tipo de cerámica no es válido."
    elif not all(form[campo] for campo in obligatorios):
        error = "Falta completar algún dato. Solo la descripción puede quedar vacía."
    elif not re.fullmatch(r"[0-9]{1,9}", form["price"]) or int(form["price"]) < 1:
        error = "El precio tiene que ser un número entero, sin puntos ni comas."
    elif es_pintura and not all(leer_cm(form[campo]) for campo in ("height_cm", "width_cm")):
        error = "El alto y el ancho tienen que ser números en centímetros, por ejemplo 70 o 70,5."
    elif es_utilitaria and leer_stock(form["stock"]) is None:
        error = "La cantidad que tenés tiene que ser un número entero, por ejemplo 6."
    elif image is None and product is None:
        error = "Falta la foto principal."
    elif not all(es_foto_valida(foto) for foto in ([image] if image else []) + extras):
        error = "Las fotos tienen que ser JPG, PNG o WebP y pesar hasta 10 MB cada una."
    elif quedan + len(extras) > MAX_EXTRAS:
        error = f"Se pueden agregar hasta {MAX_EXTRAS} fotos además de la principal."
    return form, image, extras, error


def leer_cm(texto):
    """"70,5" -> 70.5. Devuelve None si no es una medida válida."""
    if not re.fullmatch(r"[0-9]{1,3}([.,][0-9])?", texto):
        return None
    return float(texto.replace(",", ".")) or None


def leer_stock(texto):
    """"6" -> 6. Devuelve None si no es un número entero de 0 a 9999."""
    return int(texto) if re.fullmatch(r"[0-9]{1,4}", texto) else None


def stock_de(form, product=None):
    """El stock que se guarda. Una única nueva vale 1; al editarla sigue vendida (0) o a la venta (1)."""
    if form["kind"] == "utilitaria":
        return leer_stock(form["stock"])
    return min(product["stock"], 1) if product else 1


def medidas(form):
    """Devuelve (alto, ancho, texto para mostrar)."""
    if form["category"] != "pintura":
        return None, None, form["measures"]
    alto, ancho = leer_cm(form["height_cm"]), leer_cm(form["width_cm"])
    return alto, ancho, f"{alto:g} x {ancho:g} cm (alto x ancho)".replace(".", ",")


def guardar_foto(image):
    filename = f"{secrets.token_hex(16)}.{extension_de_imagen(image)}"  # Nombre único: ninguna foto pisa a otra
    image.save(os.path.join(config.IMAGE_DIR, filename))
    return f"/static/images/{filename}"


def fotos_de(product_id):
    """Las fotos adicionales. La principal está en products.image_path."""
    return get_db().execute("SELECT * FROM product_photos WHERE product_id = ? ORDER BY id", (product_id,)).fetchall()


def guardar_extras(product_id, extras):
    for foto in extras:
        get_db().execute("INSERT INTO product_photos (product_id, image_path) VALUES (?, ?)",
                         (product_id, guardar_foto(foto)))


def ubicar_en_living(product):
    """Calcula el encuadre del living y dónde va el cuadro, en porcentajes.

    El cuadro siempre está a escala: si la escena mide 280 cm, uno de 140 cm ocupa el 50%.
    El encuadre solo acerca o aleja todo junto. Devuelve None si no es una pintura con
    medidas o si no entra en la pared."""
    if product["category"] != "pintura" or not product["width_cm"] or not product["height_cm"]:
        return None
    sala, ancho, alto = config.LIVING, product["width_cm"], product["height_cm"]
    izquierda = sala["centro_x"] - ancho / 2
    for vista in sala["vistas"]:
        # Centrado; si es muy alto, baja lo justo para dejar pared libre arriba
        abajo = max(vista["centro_y"] + alto / 2, vista["y"] + sala["margen"] + alto)
        abajo = min(abajo, sala["limite_abajo"])
        libre = min(izquierda - vista["x"], abajo - alto - vista["y"], vista["x"] + vista["ancho"] - izquierda - ancho)
        if libre >= sala["margen"]:
            break
    else:
        return None  # No entró en ningún encuadre

    def porcentaje(parte, total):
        return round(parte / total * 100, 2)

    return {"imagen": sala["imagen"],
            "escena": {"izquierda": porcentaje(-vista["x"], vista["ancho"]), "arriba": porcentaje(-vista["y"], vista["alto"]),
                       "ancho": porcentaje(sala["ancho"], vista["ancho"]), "alto": porcentaje(sala["alto"], vista["alto"])},
            "izquierda": porcentaje(izquierda, sala["ancho"]), "ancho": porcentaje(ancho, sala["ancho"]),
            "abajo": porcentaje(sala["alto"] - abajo, sala["alto"])}


@app.route("/new_post", methods=["GET", "POST"])
@admin_required
def new_post():
    if request.method == "GET":
        return render_template("product_form.html", form={}, product=None)

    form, image, extras, error = leer_formulario()
    if error:
        flash(error, "error")
        return render_template("product_form.html", form=form, product=None), 400  # Conserva lo escrito

    alto, ancho, texto = medidas(form)
    db = get_db()
    cursor = db.execute(
        """INSERT INTO products (category, title, price, measures, height_cm, width_cm, technique, description,
                                 image_path, kind, stock)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (form["category"], form["title"], int(form["price"]), texto, alto, ancho, form["technique"],
         form["description"], guardar_foto(image), form["kind"], stock_de(form)))
    guardar_extras(cursor.lastrowid, extras)
    db.commit()
    flash("Obra publicada.", "success")
    return redirect(url_for("product", product_id=cursor.lastrowid))


@app.route("/producto/<int:product_id>/editar", methods=["GET", "POST"])
@admin_required
def edit_product(product_id):
    product = buscar_producto(product_id)
    if request.method == "GET":
        return render_template("product_form.html", form=product, product=product, photos=fotos_de(product_id))

    form, image, extras, error = leer_formulario(product)
    if error:
        flash(error, "error")
        return render_template("product_form.html", form=form, product=product, photos=fotos_de(product_id)), 400

    alto, ancho, texto = medidas(form)
    image_path = guardar_foto(image) if image else product["image_path"]  # Sin foto nueva, queda la actual
    db = get_db()
    db.execute(
        """UPDATE products SET category = ?, title = ?, price = ?, measures = ?, height_cm = ?, width_cm = ?,
           technique = ?, description = ?, image_path = ?, kind = ?, stock = ? WHERE id = ?""",
        (form["category"], form["title"], int(form["price"]), texto, alto, ancho, form["technique"],
         form["description"], image_path, form["kind"], stock_de(form, product), product_id))
    for photo_id in request.form.getlist("remove_photo"):
        db.execute("DELETE FROM product_photos WHERE id = ? AND product_id = ?", (photo_id, product_id))
    guardar_extras(product_id, extras)
    db.commit()
    flash("Cambios guardados.", "success")
    return redirect(url_for("product", product_id=product_id))


@app.route("/producto/<int:product_id>/stock", methods=["POST"])
@admin_required
def change_stock(product_id):
    """Cambia cuántas quedan. En las únicas, 0 es vendida y 1 es a la venta."""
    product = buscar_producto(product_id)
    stock = leer_stock(request.form.get("stock", ""))
    if stock is None or (product["kind"] == "unica" and stock > 1):
        flash("El stock tiene que ser un número entero, por ejemplo 6.", "error")
    else:
        db = get_db()
        db.execute("UPDATE products SET stock = ? WHERE id = ?", (stock, product_id))
        db.commit()
        flash("Stock guardado." if product["kind"] == "utilitaria" else "Cambio guardado.", "success")
    return redirect(url_for("catalog", category=product["category"]))


@app.route("/producto/<int:product_id>/eliminar", methods=["POST"])
@admin_required
def delete_product(product_id):
    product = buscar_producto(product_id)
    db = get_db()
    db.execute("DELETE FROM products WHERE id = ?", (product_id,))
    db.commit()
    flash("Obra eliminada.", "success")
    return redirect(url_for("catalog", category=product["category"]))


# Cuentas

def email_valido(email):
    return re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) is not None


def iniciar_sesion(user_id):
    """Abre la sesión y pasa a la cuenta lo que había en el carrito."""
    carrito = Counter(session.get("cart", []))
    session.clear()
    session["user_id"] = user_id
    app.session_interface.regenerate(session)  # Nuevo número de sesión, por seguridad
    db = get_db()
    for product_id, cantidad in carrito.items():
        # El SELECT saltea las obras que ya no existen
        db.execute("""INSERT INTO cart (user_id, product_id, quantity) SELECT ?, id, ? FROM products WHERE id = ?
                      ON CONFLICT (user_id, product_id) DO UPDATE SET quantity = excluded.quantity""",
                   (user_id, cantidad, product_id))
    db.execute("UPDATE users SET last_seen = CURRENT_TIMESTAMP WHERE id = ?", (user_id,))
    db.commit()


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("index"))
    if request.method == "POST":
        user = get_db().execute("SELECT * FROM users WHERE username = ?",
                                (request.form.get("username", ""),)).fetchone()
        if user is None or not check_password_hash(user["hash"], request.form.get("password", "")):
            flash("Nombre de usuario y/o contraseña inválidos.", "error")
            return redirect(url_for("login"))
        iniciar_sesion(user["id"])
        return redirect(url_for("index"))
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("index"))
    if request.method == "GET":
        return render_template("register.html", form={})

    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")
    promos = 1 if request.form.get("accepts_promos") else 0

    error = None
    if not username:
        error = "Tenés que ingresar un nombre."
    elif email and not email_valido(email):
        error = "El email no es válido."
    elif promos and not email:
        error = "Para recibir promociones necesitamos tu email."
    elif len(password) < 8:
        error = "La contraseña tiene que tener al menos 8 caracteres."
    elif password != request.form.get("confirmation"):
        error = "Las contraseñas no coinciden."
    else:
        try:
            db = get_db()
            cursor = db.execute("INSERT INTO users (username, hash, email, accepts_promos) VALUES (?, ?, ?, ?)",
                                (username, generate_password_hash(password), email or None, promos))
            db.commit()
        except sqlite3.IntegrityError:
            error = "Ese nombre de usuario ya está en uso."
    if error:
        flash(error, "error")
        return render_template("register.html", form=request.form), 400

    iniciar_sesion(cursor.lastrowid)
    flash("Registro exitoso. ¡Bienvenido!", "success")
    return redirect(url_for("index"))


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/cuenta", methods=["GET", "POST"])
def account():
    if g.user is None:
        return redirect(url_for("login"))
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        promos = 1 if request.form.get("accepts_promos") else 0
        if email and not email_valido(email):
            flash("El email no es válido.", "error")
        elif promos and not email:
            flash("Para recibir promociones necesitamos tu email.", "error")
        else:
            db = get_db()
            db.execute("UPDATE users SET email = ?, accepts_promos = ? WHERE id = ?",
                       (email or None, promos, g.user["id"]))
            db.commit()
            flash("Datos guardados.", "success")
        return redirect(url_for("account"))
    descuento, motivo = descuento_de(g.user)
    return render_template("account.html", descuento=descuento, motivo=motivo, dias=config.DIAS_ANTIGUEDAD,
                           porcentaje=config.DESCUENTO_ANTIGUEDAD)


@app.route("/baja/<token>", methods=["GET", "POST"])
def unsubscribe(token):
    """Enlace de los mails para dejar de recibirlos, sin iniciar sesión."""
    try:
        user_id = URLSafeSerializer(config.SECRET_KEY, salt="baja").loads(token)
    except BadSignature:
        abort(404)
    if request.method == "POST":
        db = get_db()
        db.execute("UPDATE users SET accepts_promos = 0 WHERE id = ?", (user_id,))
        db.commit()
        flash("Listo, no te vamos a mandar más promociones.", "success")
        return redirect(url_for("index"))
    return render_template("unsubscribe.html")


# Carrito y descuentos

def descuento_de(user):
    """Devuelve (porcentaje, motivo). No se suman: vale el mayor."""
    if user is None:
        return 0, ""
    ahora = datetime.utcnow()
    descuento, motivo = 0, ""
    if ahora - datetime.strptime(user["date"], "%Y-%m-%d %H:%M:%S") >= timedelta(days=config.DIAS_ANTIGUEDAD):
        descuento, motivo = config.DESCUENTO_ANTIGUEDAD, config.MOTIVO_ANTIGUEDAD
    regreso_vigente = user["comeback_until"] and user["comeback_until"] >= ahora.strftime("%Y-%m-%d %H:%M:%S")
    if regreso_vigente and config.DESCUENTO_REGRESO > descuento:
        descuento, motivo = config.DESCUENTO_REGRESO, config.MOTIVO_REGRESO
    return descuento, motivo


def cantidades_del_carrito():
    """Devuelve {id de la obra: cantidad}. Con cuenta, el carrito vive en la base; sin cuenta, en la sesión."""
    if g.user is None:
        return Counter(session.get("cart", []))  # La sesión repite el id por cada unidad: [5, 5, 8]
    filas = get_db().execute("SELECT product_id, quantity FROM cart WHERE user_id = ? ORDER BY date_added", (g.user["id"],))
    return {fila["product_id"]: fila["quantity"] for fila in filas}


def guardar_en_carrito(product_id, cantidad):
    """Agrega la obra o, si ya estaba, cambia su cantidad."""
    if g.user:
        db = get_db()
        db.execute("""INSERT INTO cart (user_id, product_id, quantity) VALUES (?, ?, ?)
                      ON CONFLICT (user_id, product_id) DO UPDATE SET quantity = excluded.quantity""",
                   (g.user["id"], product_id, cantidad))
        db.commit()
    else:
        carrito = session.get("cart", [])
        lugar = carrito.index(product_id) if product_id in carrito else len(carrito)
        otras = [i for i in carrito if i != product_id]
        session["cart"] = otras[:lugar] + [product_id] * cantidad + otras[lugar:]


def se_puede_pedir(product):
    """Las utilitarias se pueden encargar aunque no haya stock. Las únicas, no."""
    return product["stock"] > 0 or product["kind"] == "utilitaria"


def leer_cantidad():
    """La cantidad pedida, de 1 a 99. Devuelve None si no es válida."""
    texto = request.form.get("quantity", "1")
    return int(texto) or None if re.fullmatch(r"[0-9]{1,2}", texto) else None


def leer_carrito():
    """Busca los datos actuales de cada obra, separa lo que hay de lo que se encarga y calcula el total."""
    db = get_db()
    items = []
    for product_id, cantidad in cantidades_del_carrito().items():
        product = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if product is None:
            continue
        if product["kind"] == "unica":
            cantidad = 1
        en_stock = min(cantidad, product["stock"])
        encargo = cantidad - en_stock if product["kind"] == "utilitaria" else 0
        items.append({"product": product, "cantidad": cantidad, "en_stock": en_stock, "encargo": encargo,
                      "disponible": se_puede_pedir(product), "importe": product["price"] * (en_stock + encargo)})
    subtotal = sum(item["importe"] for item in items)
    porcentaje, motivo = descuento_de(g.user)
    ahorro = round(subtotal * porcentaje / 100)
    return {"items": items, "subtotal": subtotal, "porcentaje": porcentaje, "motivo": motivo,
            "ahorro": ahorro, "total": subtotal - ahorro}


@app.route("/cart")
def cart():
    return render_template("cart.html", **leer_carrito())


@app.route("/cart/agregar/<int:product_id>", methods=["POST"])
def add_to_cart(product_id):
    product, cantidad = buscar_producto(product_id), leer_cantidad()
    if not se_puede_pedir(product):
        flash("Esa obra ya no está disponible.", "error")
    elif product_id in cantidades_del_carrito():
        flash("Esa obra ya está en tu carrito.")
    elif cantidad is None:
        flash("La cantidad tiene que ser un número del 1 al 99.", "error")
        return redirect(url_for("product", product_id=product_id))
    else:
        guardar_en_carrito(product_id, cantidad if product["kind"] == "utilitaria" else 1)
    return redirect(url_for("cart"))


@app.route("/cart/cantidad/<int:product_id>", methods=["POST"])
def change_quantity(product_id):
    cantidad = leer_cantidad()
    if cantidad is None:
        flash("La cantidad tiene que ser un número del 1 al 99.", "error")
    elif product_id in cantidades_del_carrito() and buscar_producto(product_id)["kind"] == "utilitaria":
        guardar_en_carrito(product_id, cantidad)
    return redirect(url_for("cart"))


@app.route("/cart/quitar/<int:product_id>", methods=["POST"])
def remove_from_cart(product_id):
    if g.user:
        db = get_db()
        # El user_id evita que alguien toque el carrito de otra persona
        db.execute("DELETE FROM cart WHERE user_id = ? AND product_id = ?", (g.user["id"], product_id))
        db.commit()
    else:
        session["cart"] = [i for i in session.get("cart", []) if i != product_id]
    return redirect(url_for("cart"))


@app.route("/cart/vaciar", methods=["POST"])
def empty_cart():
    if g.user:
        db = get_db()
        db.execute("DELETE FROM cart WHERE user_id = ?", (g.user["id"],))
        db.commit()
    else:
        session.pop("cart", None)
    return redirect(url_for("cart"))


def detalle_de_encargo(item):
    """Aclara en el mensaje qué parte del pedido hay que hacer."""
    if not item["encargo"]:
        return ""
    if not item["en_stock"]:
        return " (por encargo)"
    return f" ({item['en_stock']} en stock y {item['encargo']} por encargo)"


@app.route("/checkout", methods=["POST"])
def checkout():
    """Arma el pedido y abre WhatsApp. El carrito no se vacía, por si se arrepiente."""
    carrito = leer_carrito()
    disponibles = [item for item in carrito["items"] if item["disponible"]]
    if not disponibles:
        flash("No hay obras disponibles en tu carrito.", "error")
        return redirect(url_for("cart"))

    solo_encargos = all(item["encargo"] and not item["en_stock"] for item in disponibles)
    message = f"Hola, quiero {'encargar' if solo_encargos else 'comprar'} los siguientes productos:\n"
    for item in disponibles:
        por = f" x {item['cantidad']}" if item["product"]["kind"] == "utilitaria" else ""
        message += f"- {item['product']['title']}{por}: {pesos(item['importe'])}{detalle_de_encargo(item)}\n"
    if carrito["ahorro"]:
        message += f"\nSubtotal: {pesos(carrito['subtotal'])}\n"
        message += f"Descuento del {carrito['porcentaje']}%: -{pesos(carrito['ahorro'])}\n"
        message += f"Motivo del descuento: {carrito['motivo']}\n"
    message += f"\nTotal{' con descuento' if carrito['ahorro'] else ''}: {pesos(carrito['total'])}\n"
    return redirect(f"https://wa.me/{config.WHATSAPP}?text={quote(message)}")


#  Comando de la terminal

@app.cli.command("cambiar-clave")
@click.argument("username")
def cambiar_clave(username):
    """Cambia la contraseña de un usuario: python -m flask cambiar-clave NOMBRE"""
    clave = getpass("Nueva contraseña (no se ve al escribir): ")
    if len(clave) < 8 or clave != getpass("Repetila: "):
        raise click.ClickException("Tiene que tener 8 caracteres o más y coincidir.")
    db = get_db()
    if db.execute("UPDATE users SET hash = ? WHERE username = ?",
                  (generate_password_hash(clave), username)).rowcount != 1:
        raise click.ClickException("No existe ese usuario.")
    db.commit()
    click.echo("Contraseña cambiada.")


if __name__ == "__main__":
    app.run(debug=config.DEBUG)
