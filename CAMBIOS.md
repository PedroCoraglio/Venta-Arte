# Qué cambió respecto de la versión original

## Cómo usarla
```
venv\Scripts\python.exe app.py
```
Abrí http://localhost:5000. Para correr las pruebas: `venv\Scripts\python.exe -m unittest tests`

Para cambiar la contraseña de un usuario: `venv\Scripts\python.exe -m flask cambiar-clave NOMBRE`

## Archivos
| Archivo | Para qué sirve |
|---|---|
| `app.py` | Las rutas y la lógica |
| `config.py` | Ajustes, incluidos los porcentajes de descuento |
| `.env` | Claves secretas (no se comparte ni se sube a GitHub) |
| `migrar.py` | Pasó la base vieja al formato nuevo. Ya se ejecutó |
| `migrar_2.py` | Sacó el peso y el estilo de las obras. Ya se ejecutó |
| `migrar_3.py` | Agregó las fotos adicionales y el alto y ancho de las pinturas. Ya se ejecutó |
| `migrar_4.py` | Agregó el tipo de obra, el stock y las cantidades del carrito. En el servidor hay que ejecutarlo una vez |
| `static/living.svg` | El living donde se muestran las pinturas a escala |
| `enviar_recordatorios.py` | Mails a quienes hace un mes que no entran |
| `tests.py` | Pruebas automáticas |

## Seguridad
- `@admin_required` controla el permiso en el servidor, no solo en los botones.
- El rol de administradora está en la base (`users.is_admin`).
- Las claves salieron del código. El modo debug está apagado.
- Los formularios llevan un código CSRF.
- Las fotos se revisan por su contenido y reciben un nombre único.

## Productos y carrito
- Una sola tabla `products` reemplaza a `paintings` y `ceramics`.
- El carrito guarda qué obra es, no una copia de sus datos.
- Las pinturas y las cerámicas únicas se venden una sola vez y no se encargan.
- Las cerámicas utilitarias llevan stock. Lo que se pide por encima del stock va por encargo.
- El stock no baja solo: se cambia desde el catálogo cuando la venta se concreta por WhatsApp.
- El carrito pasa a la cuenta al iniciar sesión y no se vacía al ir a WhatsApp.
- Cada obra tiene su enlace: `/producto/1`.
- Las obras ya no tienen peso ni estilo, la descripción es opcional y se pueden editar.
- Cada obra puede tener una foto principal y hasta 8 más.
- Las pinturas se muestran a escala sobre un sillón (ajustes en `LIVING`, en `config.py`).

## Descuentos y mails
- Los valores de `config.py` son de ejemplo.
- `enviar_recordatorios.py` solo muestra a quién escribiría. Con `--enviar` manda los mails.
- Falta completar los datos de mail en `.env` y programarlo para que corra una vez por día.

## Antes de publicarla
- Cambiar la contraseña de la administradora.
- Usar un servidor de producción y HTTPS, y poner la dirección real en `SITE_URL`.
- Limitar los intentos de inicio de sesión: hoy no hay un límite.
