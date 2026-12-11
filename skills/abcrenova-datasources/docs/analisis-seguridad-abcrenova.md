# Análisis de seguridad — abcrenova.com

**Fecha:** 11 de diciembre de 2026
**Alcance:** revisión externa (caja negra, solo lectura) del sitio público `https://www.abcrenova.com/`, su backend en Supabase, el endpoint de chat `/ficha-chat.php` y la configuración del hosting (Bluehost compartido).
**Autorización:** revisión realizada con el propietario del sitio confirmando ser dueño del dominio.
**Metodología:** solo peticiones `GET`/`HEAD`/`OPTIONS` y una petición `POST` benigna al chat (funcionalidad pública normal). **No se realizaron pruebas de escritura** (`INSERT`/`UPDATE`/`DELETE`) contra la base de datos de producción ni fuzzing agresivo, por ser potencialmente destructivas; se marcan como pendientes de verificación manual por el propietario.

---

## Resumen ejecutivo

| # | Hallazgo | Severidad |
|---|----------|-----------|
| 1 | Falta de Row Level Security (RLS) efectiva en la tabla `publicaciones_brokerpro` de Supabase: expone las ~1,200 filas completas, incluyendo registros no autorizados por el broker | **Alta** |
| 2 | No se pudo verificar si el rol `anon` también puede escribir (`INSERT`/`UPDATE`/`DELETE`) en esa tabla u otras | **Alta (sin confirmar)** |
| 3 | `data.json` (6.5 MB) expone el catálogo completo de ~8,569 propiedades sin control de acceso, incluyendo contenido que no pasa por el filtro de autorización de Supabase | Media |
| 4 | Ausencia de cabeceras de seguridad HTTP (CSP, HSTS, X-Frame-Options, Referrer-Policy, Permissions-Policy) | Media |
| 5 | El sitio responde igual por HTTP (sin cifrar) que por HTTPS; no hay redirección forzada a HTTPS | Media |
| 6 | Divulgación de información del hosting: cabecera personalizada `host-header` (Base64 de `shared.bluehost.com`) y hostname interno de Bluehost visible en el certificado TLS | Baja |
| 7 | La clave de Supabase es de tipo público (`sb_publishable_...`, equivalente a `anon`) — correcto, pero depende totalmente de que existan políticas RLS, que es justo lo que falla en el hallazgo 1 | Informativo |
| 8 | `ficha-chat.php` recibe `message`/`history` del usuario y los envía a un asistente (LLM); no se evaluó resistencia a inyección de prompt más allá de una prueba básica | Baja / a profundizar |
| 9 | Certificado TLS vence en 7 días (18-dic-2026); es un AutoSSL de Bluehost que debería renovarse solo, pero conviene confirmarlo | Informativo |

---

## Hallazgo 1 — RLS insuficiente en `publicaciones_brokerpro` (Alta)

**Qué hace la app:** el frontend consulta Supabase así:
```
GET /rest/v1/publicaciones_brokerpro
    ?estado=eq.publicado&naturaleza=eq.inmueble&prioridad=eq.alta&autoriza_abc=eq.true
    &select=ref,tipo,operacion,colonia,zona,precio,...
apikey: sb_publishable_tFE3FEHVzT354mwNka7jEA_I5Hqmnu2
```
Esos filtros (`estado`, `prioridad`, `autoriza_abc`) son los que deciden qué debería ser público, **según la lógica de negocio**: solo publicaciones "publicado", "prioridad alta" y con autorización explícita del broker (`autoriza_abc=true`).

**El problema:** esos parámetros los envía el navegador. Nada impide llamar directamente a la misma API quitando los filtros, usando la misma `apikey` que ya está en el HTML público. Se comprobó:

```
GET /rest/v1/publicaciones_brokerpro?select=id,naturaleza,estado,autoriza_abc,usuario_id,presupuesto_min,presupuesto_max,telefono_publico
→ Content-Range: 0-999/1204   (1204 filas totales, paginadas de 1000 en 1000)
```

Entre los resultados aparecen filas con `"autoriza_abc": false` — es decir, **publicaciones que el broker explícitamente no autorizó mostrar**, pero que de todas formas son legibles por cualquiera con la clave pública (visible en el propio HTML del sitio).

**Datos expuestos sin que debieran:**
- `telefono_publico` del broker en registros no autorizados.
- `usuario_id` (UUID) de cada publicación — correlacionable entre filas, permite mapear qué usuario/broker publicó cada inmueble aunque no lo haya autorizado.
- Columnas `presupuesto_min`/`presupuesto_max` (sugieren que la tabla también guarda solicitudes de compradores/leads, no solo inmuebles en venta).
- Todo el histórico (`created_at`, `updated_at`, contadores `visitas`, `descargas_pdf`, etc.) de las 1,204 filas, sin paginación oculta ni límite — solo el límite por defecto de PostgREST (1000 filas/página), fácilmente recorrible.

**Causa raíz:** la tabla no tiene una política RLS para `SELECT` que replique en el servidor las condiciones `estado/prioridad/autoriza_abc/naturaleza`, o la tiene pero es demasiado permisiva (`USING (true)`). El control de acceso vive solo en el query string que construye el JavaScript — eso es UX, no seguridad.

**Impacto:** fuga de datos que el negocio marca como privados (autorización de broker, teléfonos, posibles leads de compradores), accesible por cualquier persona sin autenticación, con una sola petición HTTP.

**Remediación:**
1. En el dashboard de Supabase → Authentication → Policies, habilitar RLS en `publicaciones_brokerpro` si no está activo.
2. Crear una política `SELECT` para el rol `anon` que fuerce en el servidor exactamente las condiciones que hoy solo aplica el JS:
   ```sql
   CREATE POLICY "lectura_publica_autorizada"
   ON publicaciones_brokerpro FOR SELECT
   TO anon
   USING (
     estado = 'publicado'
     AND naturaleza = 'inmueble'
     AND prioridad = 'alta'
     AND autoriza_abc = true
   );
   ```
3. Quitar `usuario_id` y `telefono_publico` del `select=` que pide el frontend si no son necesarios para renderizar la tarjeta (usar una *view* pública sin esas columnas es más seguro que confiar en que el cliente nunca las pida).
4. Repetir esta revisión en cada tabla expuesta vía PostgREST (ver hallazgo 2).

---

## Hallazgo 2 — Permisos de escritura no verificados (Alta, pendiente de confirmar)

No se intentó `INSERT`/`UPDATE`/`DELETE` con la clave pública porque hubiera modificado datos reales de producción sin una confirmación explícita en el momento. **Esto debe revisarse manualmente**, ya que si el rol `anon` tiene permiso de escritura en `publicaciones_brokerpro` (o en cualquier otra tabla), cualquier persona podría:
- Crear publicaciones falsas que aparezcan en el sitio.
- Modificar precios, teléfonos o descripciones de publicaciones existentes.
- Borrar registros.

**Cómo revisarlo sin riesgo:** en Supabase → Authentication → Policies, ver si existen políticas `INSERT`, `UPDATE` o `DELETE` para los roles `anon` o `authenticated` en estas tablas. Si no las necesita el cliente directamente (lo normal es que las escrituras pasen por el backend/PHP con su propia autenticación), **no deberían existir políticas de escritura para `anon`**.

---

## Hallazgo 3 — `data.json` sin control de acceso (Media)

`https://www.abcrenova.com/data.json` es un archivo estático de **6.5 MB** con **8,569 registros** del catálogo completo (`id, tipo, categoría, operación, colonia, zona, municipio, precio, recámaras, baños, texto descriptivo completo, amenidades, cp, coordenadas, etc.`), descargable por cualquiera sin autenticación ni rate limiting visible.

No es tan sensible como el hallazgo 1 (es el catálogo que de todos modos se muestra en el sitio), pero:
- Permite a un competidor o scraper descargar **todo el inventario** de un solo golpe, incluyendo campos internos como `es_inventario`, `es_requerimiento`, `precio_revisar`, `tipo_registro`, `cvp` que probablemente no deberían ser públicos (parecen banderas internas de operación/calidad de dato).
- Al ser un archivo plano sin filtros de "autorizado para publicar", podría estar mostrando los mismos registros no autorizados que el hallazgo 1, si `data.json` se genera sin aplicar ese filtro.

**Remediación:** revisar qué proceso genera `data.json` y confirmar que respeta las mismas reglas de autorización/estado que la API; quitar del archivo público las columnas internas (`precio_revisar`, `cvp`, `tipo_registro`, etc.) que no se usan en el frontend.

---

## Hallazgo 4 — Cabeceras de seguridad ausentes (Media)

La respuesta de `https://www.abcrenova.com/` no incluye ninguna de estas cabeceras:

```
Content-Security-Policy        (ausente)
Strict-Transport-Security      (ausente)
X-Frame-Options                (ausente)
X-Content-Type-Options         (ausente en home; sí presente en /ficha-chat.php)
Referrer-Policy                (ausente)
Permissions-Policy             (ausente)
```

**Impacto:**
- Sin `X-Frame-Options`/`CSP frame-ancestors`: el sitio puede ser embebido en un `<iframe>` de otro dominio (riesgo de clickjacking, por ejemplo para engañar a un usuario a hacer clic en el widget de WhatsApp o el chat de Charlie).
- Sin `CSP`: si en algún punto existiera una inyección XSS (por ejemplo vía datos de `data.json` o respuestas del chat mal escapadas), no hay una segunda capa que la mitigue.
- Sin `HSTS`: un usuario que escriba `abcrenova.com` sin `https://` queda expuesto a un posible downgrade/MITM la primera vez (ver hallazgo 5).

**Remediación (fácil de aplicar vía `.htaccess`, ya que es Apache/Bluehost):**
```apache
Header always set X-Frame-Options "SAMEORIGIN"
Header always set X-Content-Type-Options "nosniff"
Header always set Referrer-Policy "strict-origin-when-cross-origin"
Header always set Strict-Transport-Security "max-age=31536000; includeSubDomains"
Header always set Content-Security-Policy "default-src 'self'; script-src 'self' https://www.googletagmanager.com 'unsafe-inline'; connect-src 'self' https://blnmtabhbioaajtocikg.supabase.co https://www.google-analytics.com; img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'"
```
(la política de CSP exacta hay que afinarla probando en modo *report-only* primero, para no romper el GTM/WhatsApp/chat).

---

## Hallazgo 5 — Sin redirección forzada a HTTPS (Media)

```
curl http://www.abcrenova.com/   → HTTP/1.1 200 OK  (sirve el sitio completo en claro, no redirige)
```

El sitio responde con contenido completo por HTTP plano en vez de redirigir con 301/302 a `https://`. Cualquier enlace, bookmark o escritura manual sin `https://` deja al usuario navegando sin cifrar hasta que haga clic en un enlace interno que ya use HTTPS.

**Remediación**, en `.htaccess`:
```apache
RewriteEngine On
RewriteCond %{HTTPS} off
RewriteRule ^ https://%{HTTP_HOST}%{REQUEST_URI} [L,R=301]
```

---

## Hallazgo 6 — Divulgación de información del hosting (Baja)

- Cabecera no estándar `host-header: c2hhcmVkLmJsdWVob3N0LmNvbQ==` presente en **todas** las respuestas (home, API de chat). Decodificada en Base64 es `shared.bluehost.com`. No es una vulnerabilidad explotable por sí sola, pero confirma a cualquier atacante que el sitio vive en hosting compartido de Bluehost, útil para enfocar un ataque (p. ej. buscar vecinos de hosting o técnicas específicas de Bluehost).
- El certificado TLS (AutoSSL de Bluehost) incluye en su SAN el hostname interno `website-edec67ab.fze.bjo.mybluehost.me` y subdominios de panel (`cpanel.`, `webmail.`, `autodiscover.`, etc.). Es el comportamiento normal de Bluehost AutoSSL y no se puede evitar fácilmente sin pasar a un certificado dedicado; se documenta solo como dato de huella digital.

**Remediación:** esa cabecera `host-header` normalmente la añade un plugin/mu-plugin o configuración del hosting; si no cumple ninguna función necesaria, se puede quitar desde el panel de Bluehost o `.htaccess` (`Header unset host-header`). Impacto bajo, prioridad opcional.

---

## Hallazgo 7 — Tipo de clave de Supabase (Informativo, correcto)

```js
const SUPA_KEY = 'sb_publishable_tFE3FEHVzT354mwNka7jEA_I5Hqmnu2';
```
Es el nuevo formato de clave **pública** de Supabase (equivalente a la antigua `anon` key), diseñada para exponerse en el cliente. **Esto está bien** — el problema no es que la clave sea visible, sino que las políticas RLS detrás de ella (hallazgo 1) no están restringiendo correctamente lo que esa clave puede leer. Se confirmó, por contraste, que la tabla `propiedades_propietarios` **sí** parece estar bien protegida: la misma clave, sin los filtros de la app, devuelve 0 filas (`Content-Range: */0`), indicio de una política RLS correctamente restrictiva o de un valor por defecto que deniega. También existe una tabla `contactos` accesible (no da 404) pero que no devuelve filas al rol anónimo — señal de que ahí también hay protección.

---

## Hallazgo 8 — Endpoint de chat `/ficha-chat.php` (Baja / a profundizar)

El widget "Charlie" (`/assets/charlie-dock.js`) envía al endpoint:
```
POST /ficha-chat.php
{ ref, message, history, personalidad, propiedad: {...}, landing: {...} }
```
Observaciones:
- El propio código fuente del widget documenta que hay **límite por IP y captura de leads** — buena práctica ya implementada.
- `OPTIONS /ficha-chat.php` devuelve `405 Method Not Allowed` (no implementa CORS preflight, lo cual está bien si no se necesita consumir desde otros orígenes).
- Una prueba benigna con una referencia inexistente devolvió correctamente un error controlado (`"codigo":"ref_no_encontrado"`), sin stack traces ni rutas de servidor — buena señal de manejo de errores.
- **No se profundizó** en resistencia a inyección de prompt (el `message`/`history` del usuario llegan a un LLM) ni en si el histórico de conversación se puede usar para hacer que "Charlie" revele instrucciones internas, el contenido de `CTX`/`landing` de otra ficha, o ejecute acciones no previstas. Esto merece una revisión dedicada si el chat tiene acceso a herramientas internas (menciona "escritura, valor de la tierra, mercado" como "herramientas"), ya que ahí sí podría haber una superficie real de prompt injection.

**Recomendación:** si "Charlie" tiene function-calling/tools con acceso a datos internos, validar que esas herramientas no puedan ser inducidas a devolver datos de otros usuarios o ejecutar acciones de escritura a partir de texto del usuario.

---

## Hallazgo 9 — Vigencia del certificado TLS (Informativo)

```
notBefore=19-sep-2026   notAfter=18-dic-2026   (Let's Encrypt, vía Bluehost AutoSSL)
```
A la fecha de este análisis (11-dic-2026) el certificado vence en **7 días**. Los certificados AutoSSL de Bluehost normalmente se renuevan automáticamente antes de vencer, pero dado lo ajustado del plazo conviene confirmar en el panel de Bluehost que la renovación automática está funcionando, para evitar una advertencia de "sitio no seguro" en el navegador si falla.

---

## Lo que se revisó y está bien (sin hallazgos)

- `.htaccess` → `403 Forbidden` (correctamente bloqueado).
- Archivos sensibles comunes (`wp-config.php`, `.git/`, `.DS_Store`, `phpinfo.php`, `composer.json`, backups) → `404`, no expuestos.
- `.env` y `.sql` → bloqueados por una regla del servidor (`406 Not Acceptable`) incluso para rutas que no existen; es una protección genérica de Bluehost por extensión, no un indicio claro de que el archivo exista y sea legible.
- La API key de Supabase es del tipo público correcto, no la `service_role` (que sí sería crítico si estuviera expuesta).
- `propiedades_propietarios` y `contactos` no devuelven datos a peticiones sin los filtros esperados — indicio de RLS correctamente aplicada ahí.
- El endpoint de chat no filtra información de error sensible (rutas, stack traces) en sus respuestas.

---

## Prioridad de remediación sugerida

1. **Ahora:** revisar y corregir las políticas RLS de `publicaciones_brokerpro` (hallazgo 1) y confirmar que no hay permisos de escritura abiertos para `anon` (hallazgo 2) — es lo único con fuga de datos real confirmada.
2. **Esta semana:** añadir cabeceras de seguridad y forzar HTTPS (hallazgos 4 y 5) vía `.htaccess`; revisar qué columnas expone `data.json` (hallazgo 3).
3. **Cuando haya tiempo:** limpiar la cabecera `host-header` (hallazgo 6), confirmar auto-renovación del certificado (hallazgo 9), y si el chat usa herramientas con datos internos, hacer una revisión de prompt injection dedicada (hallazgo 8).

---

*Este análisis se hizo desde afuera, sin credenciales ni acceso al código fuente del servidor ni al panel de Supabase/Bluehost, por lo que algunos hallazgos (especialmente el 2) deben confirmarse directamente ahí.*
