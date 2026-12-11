---
name: abcrenova-datasources
description: Consulta en vivo cualquiera de los "entry points" de datos de abcrenova.com (el sitio propio del usuario) documentados en docs/entry-points-datos-abcrenova.md — tablas de Supabase, archivos JSON estáticos y endpoints PHP de solo lectura — y muestra la respuesta real. Para los endpoints que escriben datos (POST: registro de brokers, leads, cotizaciones, chat) solo imprime el curl equivalente, nunca los ejecuta. Usar cuando el usuario pida ver, probar, auditar o depurar de dónde sale o hacia dónde entra la información del sitio abcrenova.com, o pida llamar a uno de sus endpoints por nombre.
---

# abcrenova-datasources

Herramienta para el propio sitio `abcrenova.com` (confirmado por el usuario como su dueño). Encapsula el catálogo de "entry points" descubierto en el análisis externo (`docs/entry-points-datos-abcrenova.md` y `docs/analisis-seguridad-abcrenova.md`, dentro de esta skill) para no tener que reconstruir cada URL/curl a mano.

**Nota:** a diferencia de `periodico-oficial` y `vicia-catastro`, esta skill no consulta una fuente pública oficial — consulta el backend del propio sitio del usuario (Supabase + endpoints PHP en Bluehost), con fines de auditoría/depuración de su propio proyecto. La `apikey` de Supabase embebida en `scripts/query.py` es la clave pública (`anon`), la misma que ya está expuesta en el HTML del sitio; no es un secreto.

## Cuándo usarla

- El usuario pregunta "qué devuelve tal endpoint", "muéstrame los datos de X", "prueba la tabla de Supabase de propietarios", "enséñame el curl de registro de brokers", etc.
- Se quiere auditar de nuevo algún hallazgo del análisis de seguridad (p. ej. volver a comprobar si `publicaciones_brokerpro` sigue devolviendo filas no autorizadas).
- Se quiere depurar por qué una sección del sitio no carga datos (p. ej. columnas de Supabase que cambiaron de nombre).

## Cómo usarla

Todo pasa por `scripts/query.py` (solo librería estándar de Python 3, no requiere instalar nada):

```bash
# Ver todos los entry points disponibles, con su método (GET/POST) y descripción
python3 scripts/query.py list

# Ver el detalle de uno (URL completa, headers, parámetros, body de ejemplo) sin llamarlo
python3 scripts/query.py show <id>

# Hacer la petición real y mostrar la respuesta (solo funciona en los GET de solo lectura)
python3 scripts/query.py get <id> [--param clave=valor ...] [--limit N] [--raw]

# Imprimir el curl equivalente sin ejecutarlo nunca (útil para los POST)
python3 scripts/query.py curl <id> [--param clave=valor ...]
```

- `--limit N`: cuántos elementos de una lista mostrar (por defecto 5). Con `--raw` se imprime el cuerpo tal cual, sin parsear ni recortar.
- `--param clave=valor`: para endpoints cuya URL lleva un placeholder, p. ej. `api-mapa` necesita `--param query='id=123'`, `api-catastro` necesita `--param bbox=...`, `api-informe-pago` necesita `--param token=...`.

### Los endpoints de escritura (POST) nunca se ejecutan desde aquí

`registro-trial`, `alerta-landing`, `api-presupuesto`, `ficha-chat`, `coleba-*`, etc. capturan datos reales (nombre, teléfono, correo, contraseña de broker) o disparan correos/cotizaciones de verdad. `get`/`curl` sobre ellos **solo imprimen el comando curl** con un body de ejemplo (`body_ejemplo`); el script no tiene ninguna bandera para forzar su envío. Si el usuario quiere probar uno de verdad, debe copiar y ejecutar el curl él mismo, con datos de prueba claramente marcados, sabiendo que puede quedar guardado en producción — eso es una decisión suya, no de esta skill.

## Mantenimiento del catálogo

Toda la lista de endpoints vive en el diccionario `ENDPOINTS` al inicio de `scripts/query.py`. Si el usuario agrega una página nueva al sitio con su propio `fetch(...)`, documentar primero en `entry-points-datos-abcrenova.md` y luego añadir la entrada correspondiente aquí (mismo patrón: `metodo`, `descripcion`, `url`, `headers`, `params`, y `body_ejemplo` si es POST).

## Nota de un hallazgo descubierto al construir esta skill

Al probar `supa-brokerpro` se encontró que la tabla `publicaciones_brokerpro` usa la columna `baños` (con tilde), mientras que el `multizona.js` que corre hoy en el sitio pide `banos` (sin tilde) — eso hace que Supabase responda `400` (`column ... does not exist`) y la carga de publicaciones de Broker Pro en la portada falle silenciosamente (el propio código la atrapa con `catch` y solo deja un `console.warn`). Vale la pena corregir el nombre de la columna en `multizona.js` para que esa sección vuelva a cargar.
