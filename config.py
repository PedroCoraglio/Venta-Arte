"""Ajustes de la página. Lo secreto se lee del archivo .env, no se escribe acá."""
import os

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

DATABASE = os.path.join(BASE_DIR, "project.db")
IMAGE_DIR = os.path.join(BASE_DIR, "static", "images")

SECRET_KEY = os.environ.get("SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError("Falta SECRET_KEY en el archivo .env (mirá .env.example)")

DEBUG = os.environ.get("FLASK_DEBUG") == "1"
SITE_URL = os.environ.get("SITE_URL", "http://localhost:5000").rstrip("/")
WHATSAPP = os.environ.get("WHATSAPP", "")

# --- Descuentos: valores de ejemplo, cambialos por los que decidan ---
DIAS_ANTIGUEDAD = 365          # Días de registrado para tener descuento
DESCUENTO_ANTIGUEDAD = 10      # Porcentaje
MOTIVO_ANTIGUEDAD = "cuenta con más de un año de antigüedad"  # Si cambiás los días, cambiá el texto
DIAS_AUSENCIA = 30             # Días sin entrar para recibir el mail
DESCUENTO_REGRESO = 10         # Porcentaje que ofrece el mail
DIAS_VALIDEZ_REGRESO = 15      # Días que dura ese descuento
MOTIVO_REGRESO = "promoción de regreso enviada por mail"
# Los descuentos no se suman: se aplica el mayor.

# --- Mail ---
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT") or 587)
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
MAIL_FROM = os.environ.get("MAIL_FROM", "") or SMTP_USER

# --- Vista de las pinturas en un living ---
# Para usar una foto real: guardala en static/ (vertical, proporción 4:5), poné su nombre
# acá y ajustá los números midiendo algo conocido, como el ancho del sillón.
LIVING = {
    "imagen": "living.svg",
    "ancho": 280,          # Cuántos cm reales entran a lo ancho de la imagen
    "alto": 350,           # ... y a lo alto
    "centro_x": 140,       # Dónde va el centro del cuadro, en cm desde la izquierda
    "limite_abajo": 205,   # El cuadro no baja de acá (el sillón empieza en 220)
    "margen": 10,          # Pared libre que queda como mínimo en los bordes
    # Encuadres, del más cercano al más lejano. Se usa el primero donde entra el cuadro.
    # x, y: esquina de arriba a la izquierda. centro_y: altura a la que se cuelga. Todo en cm.
    "vistas": [
        {"x": 45, "y": 72, "ancho": 190, "alto": 237.5, "centro_y": 140},
        {"x": 0, "y": 0, "ancho": 280, "alto": 350, "centro_y": 125},
    ],
}
