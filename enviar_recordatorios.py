"""Manda un mail con descuento a quienes hace un mes que no entran.

  python enviar_recordatorios.py            -> solo muestra a quién le escribiría
  python enviar_recordatorios.py --enviar   -> los manda de verdad

Está pensado para que la computadora o el servidor lo ejecute una vez por día.
"""
import smtplib
import sqlite3
import sys
from email.message import EmailMessage

from itsdangerous import URLSafeSerializer

import config

# Un solo mail por ausencia: si ya le escribimos desde su última visita, no se repite.
CONSULTA = """
    SELECT id, username, email FROM users
    WHERE email IS NOT NULL AND accepts_promos = 1 AND is_admin = 0
      AND COALESCE(last_seen, date) <= datetime('now', ?)
      AND (reminder_sent_at IS NULL OR reminder_sent_at < COALESCE(last_seen, date))
"""


def armar_mail(user):
    token = URLSafeSerializer(config.SECRET_KEY, salt="baja").dumps(user["id"])
    mail = EmailMessage()
    mail["Subject"] = f"Te esperamos con un {config.DESCUENTO_REGRESO}% de descuento"
    mail["From"] = config.MAIL_FROM
    mail["To"] = user["email"]
    mail.set_content(
        f"Hola {user['username']}:\n\n"
        f"Hace un tiempo que no pasás por la página de Virginia Simonetti.\n"
        f"Si iniciás sesión en los próximos {config.DIAS_VALIDEZ_REGRESO} días, "
        f"tenés un {config.DESCUENTO_REGRESO}% de descuento en tu compra.\n\n"
        f"{config.SITE_URL}\n\n"
        f"Para no recibir más estos mails: {config.SITE_URL}/baja/{token}\n")
    return mail


def main():
    db = sqlite3.connect(config.DATABASE)
    db.row_factory = sqlite3.Row
    users = db.execute(CONSULTA, (f"-{config.DIAS_AUSENCIA} days",)).fetchall()
    if "--enviar" not in sys.argv:
        print(f"Prueba: le escribiría a {len(users)} persona(s).")
        for user in users:
            print(f"- {user['username']} <{user['email']}>")
        return
    if not users:
        print("No hay nadie a quien escribirle.")
        return
    if not config.SMTP_HOST or not config.MAIL_FROM:
        sys.exit("Faltan los datos de mail en el archivo .env")

    enviados = 0
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=30) as smtp:
        if config.SMTP_USER:
            smtp.starttls()
            smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
        for user in users:
            try:
                smtp.send_message(armar_mail(user))
            except (smtplib.SMTPException, ValueError) as e:
                print(f"No se pudo escribir al usuario {user['id']}: {e}")
                continue
            db.execute("UPDATE users SET reminder_sent_at = CURRENT_TIMESTAMP, comeback_until = datetime('now', ?) WHERE id = ?",
                       (f"+{config.DIAS_VALIDEZ_REGRESO} days", user["id"]))
            db.commit()
            enviados += 1
    print(f"Mails enviados: {enviados}")


if __name__ == "__main__":
    main()
