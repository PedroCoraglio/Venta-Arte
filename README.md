# Venta Arte

Página web para mostrar y vender las pinturas y la cerámica de la artista Virginia Simonetti. La administradora publica y edita sus obras desde el celular; los visitantes las recorren, arman un carrito y concretan la compra por WhatsApp.

Empezó como mi proyecto final de **CS50x (Harvard)** y después la seguí mejorando para que se pueda usar de verdad.

## Qué hace

**Para quien visita**
- Catálogo de pinturas y cerámica, con una página para cada obra.
- Galería con varias fotos de cada obra.
- **Vista a escala:** cada pintura se muestra colgada sobre un sillón de 2 metros, según sus medidas reales, para darse una idea del tamaño.
- Carrito sin necesidad de cuenta. Al registrarse o iniciar sesión, el carrito pasa a la cuenta.
- Piezas utilitarias por cantidad, con opción de encargarlas cuando no hay stock.
- Compra por WhatsApp con un mensaje ya armado: obras, precios, descuento, motivo y total.
- Descuentos automáticos: por antigüedad de la cuenta y una promoción de regreso enviada por mail.
- Sección "Sobre mí" y un blog.

**Para la administradora**
- Publicar, editar y borrar obras, marcarlas como vendidas y llevar el stock de las piezas utilitarias.
- Subir una foto principal y hasta 8 fotos más.
- Escribir y borrar entradas del blog.

## Tecnologías
- **Python** con **Flask** y Flask-Session
- **SQLite** como base de datos
- **Jinja2**, **HTML**, **CSS** y **Bootstrap 5** (diseño pensado primero para celular)
- **JavaScript** para el formulario de obras
- **unittest** para las pruebas automáticas

## Cosas que aprendí y apliqué
- **Seguridad:** los permisos de administradora se controlan en el servidor (`@admin_required`), los formularios llevan un código CSRF, las contraseñas se guardan con hash y las claves secretas están fuera del código (`.env`).
- **Fotos subidas:** se revisan por su contenido, no solo por la extensión, y se guardan con un nombre único.
- **Base de datos relacional:** una tabla de obras y otra de fotos, relacionadas de uno a muchos. Hay migraciones con respaldo para cambiar la base sin perder datos.
- **Código reutilizable:** publicar y editar comparten la misma función de validación.
- **Pruebas automáticas:** 19 pruebas que usan una base temporal, sin tocar los datos reales.

## Estructura
| Archivo | Para qué sirve |
|---|---|
| `app.py` | Rutas y lógica de la página |
| `config.py` | Ajustes: descuentos, medidas de la vista a escala, etc. |
| `templates/` | Las páginas (Jinja2) |
| `static/` | Estilos, fotos y el dibujo del living (`living.svg`) |
| `enviar_recordatorios.py` | Mails de promoción para quienes hace un mes que no entran |
| `migrar*.py` | Cambios que se le hicieron a la base de datos |
| `tests.py` | Pruebas automáticas |
| `CAMBIOS.md` | Qué cambió respecto de la primera versión |

## Cómo correrla
```
python -m venv venv
venv\Scripts\pip install -r requirements.txt
copy .env.example .env
venv\Scripts\python app.py
```
Antes de arrancar, completá `SECRET_KEY` y `WHATSAPP` en `.env`. Después abrí http://localhost:5000.

> **Nota:** la base de datos (`project.db`) no está en el repositorio, porque tiene datos de usuarios reales.

## Autor
Pedro Coraglio
