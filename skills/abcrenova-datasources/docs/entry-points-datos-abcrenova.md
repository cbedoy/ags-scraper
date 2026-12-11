# Entry points de datos — abcrenova.com

**Fecha:** 11 de diciembre de 2026
**Objetivo:** mapear de dónde sale y hacia dónde entra la información que mueve el sitio — qué páginas **leen** datos, cuáles **escriben/capturan** datos de visitantes, y en qué almacenes termina todo. Hecho por inspección externa del HTML/JS servido (caja negra), sin acceso al código del servidor.

---

## 1. Mapa general

```
                         ┌─────────────────────────┐
                         │   Supabase (Postgres)    │
                         │  blnmtabhbioaajtocikg    │
                         │  REST vía PostgREST       │
                         │  - propiedades_propietarios
                         │  - publicaciones_brokerpro
                         │  - contactos
                         └───────────▲──────────────┘
                                     │ leído directo desde el navegador
                                     │ (apikey pública en el HTML)
┌──────────────┐    sirve    ┌───────┴────────┐    escribe/lee   ┌────────────────────┐
│  Visitante   │────────────▶│  www.abcrenova  │◀─────────────────│  Backend PHP        │
│  (navegador) │◀────────────│  .com (Apache,  │─────────────────▶│  (Bluehost, mismo   │
└──────────────┘   HTML/JS   │  Bluehost)      │   archivos/BD    │  servidor)          │
                              └───────┬────────┘                   └──────┬──────────────┘
                                      │                                   │
                                      │ fetch() a archivos estáticos      │ genera / consume
                                      ▼                                   ▼
                     data.json, colonias_lista.json,            /api/*.php, /brokerspro/*.php,
                     observatorio/colonias_lista.json,           ficha-chat.php, api_avaluo_solicitud.php
                     historicos_inversion.json,                  (lógica de negocio, probablemente
                     oportunidades_inversion.json                llaman también a Supabase y/o a un LLM)
```

Hay **tres orígenes de datos** distintos que el sitio combina en pantalla (el propio código lo dice en un comentario: *"las 4 fuentes: data.json, propietarios, Broker Pro"*):

1. **Supabase** (base de datos en la nube, consultada directo desde el navegador).
2. **Archivos JSON/estáticos** servidos por el mismo Apache (`data.json`, `colonias_lista.json`, históricos, oportunidades).
3. **Endpoints PHP propios** (`/api/*.php`, `/brokerspro/*.php`, `ficha-chat.php`) que corren en el mismo servidor Bluehost y seguramente son los que alimentan/actualizan lo anterior.

---

## 2. Lectura: de dónde saca el sitio lo que muestra

### 2.1 Supabase — leído directo desde el navegador

Archivo: `index.html` (home), vía `/assets/multizona.js`.

| Tabla | Filtros que aplica el frontend | Qué muestra |
|---|---|---|
| `propiedades_propietarios` | `activo=eq.true & fecha_vencimiento=gte.hoy` | Propiedades de dueños directos, vigentes |
| `publicaciones_brokerpro` | `estado=eq.publicado & naturaleza=eq.inmueble & prioridad=eq.alta & autoriza_abc=eq.true` | Inmuebles publicados por brokers de la red, con prioridad alta |

```
GET https://blnmtabhbioaajtocikg.supabase.co/rest/v1/<tabla>?<filtros>&select=...
Header: apikey: sb_publishable_tFE3FEHVzT354mwNka7jEA_I5Hqmnu2
```
*(Nota de seguridad: estos filtros los decide el navegador, no el servidor — ver el documento de análisis de seguridad, hallazgo 1.)*

### 2.2 Archivos JSON estáticos (mismo servidor, sin auth)

| Archivo | Tamaño/alcance | Usado en |
|---|---|---|
| `/data.json` | 6.5 MB, 8,569 registros — catálogo completo | Home (buscador principal) |
| `/observatorio/colonias_lista.json` | lista de colonias | `avaluo.php`, `cuanto-vale-mi-casa/`, `cuanto-rentar-mi-casa/` |
| `/colonias_lista.json` | lista de colonias (ruta alterna, raíz) | `compara-3/` |
| `/api/historicos_inversion.json` | histórico de precios por zona | `brokerspro/inversiones.php` |
| `/api/oportunidades_inversion.json` | oportunidades de inversión por zona | `brokerspro/inversiones.php` |

### 2.3 Endpoints PHP de solo lectura (`GET`)

| Endpoint | Página que lo usa | Qué devuelve |
|---|---|---|
| `/api/notarias.php` (y `?geo=1`) | `mapa.php`, `notaria.php` | Listado/geodatos de notarías |
| `/api/catastro.php?bbox=` | `mapa.php` | Polígonos de catastro dentro de un cuadro del mapa |
| `/api/mapa.php?...` / `?id=` | `mapa.php` | Puntos del mapa / detalle de una propiedad (incluye `contacto`) |
| `/api/lugares.php?q=` / `?id=` | `mapa.php` | Autocompletado de direcciones (parece usar Google Places vía sesión propia `s=`) |
| `/api/api_mis_publicaciones.php` | `compara-3/` | Inventario propio para comparar |
| `/api/api_informe_pago.php?t=` | `cuanto-vale-mi-casa/` | Estado de un informe pagado (token) |

---

## 3. Escritura/captura: por dónde entra la información de los visitantes

Estos son los puntos reales de **entrada de datos** — formularios o flujos que mandan información del visitante al servidor. Son los que más importa vigilar (validación, rate limiting, a dónde se guardan).

| Endpoint (`POST`) | Página de origen | Datos que envía | Propósito aparente |
|---|---|---|---|
| `/api/registro-trial.php` | `brokerspro/registro.php` | `nombre, inmobiliaria, celular, correo, password, entidad, ciudad, promo` | Alta de un broker nuevo en "Broker Pro" (crea cuenta/contraseña) |
| `/brokerspro/escritura-evaluar.php` | `brokerspro/escritura.php` | `datos` (objeto, detalle de una operación) | Evaluación/simulación de gastos de escrituración |
| `/api/api_inversion.php`, `/api/api_inversion_scatter.php`, `/api/api_inversion_valor.php` | `brokerspro/inversiones.php` | `tipo, operacion, zona, ...` | Simulador de inversión/renta por zona |
| `api_avaluo_solicitud.php` | `avaluo.php` | `payload` (datos del avalúo solicitado) | Solicitud de avalúo |
| `/api/api_diagnostico.php` | `cuanto-vale-mi-casa/` | `payload` (datos del inmueble a valuar) | Wizard de "cuánto vale mi casa" |
| `/api/api_renta.php` | `cuanto-rentar-mi-casa/` | `payload` (datos del inmueble a rentar) | Wizard de "cuánto rentar mi casa" |
| `/api/api_compara.php` | `compara-3/` | `construirPayload()` (propiedades a comparar) | Comparador de hasta 3 propiedades |
| `/api/alerta-landing.php` | `lotes-en-preventa/`, `mejores-departamentos-aguascalientes/` | `d` (datos de contacto/alerta) | Suscripción a alertas desde landing pages |
| `/api/api_coleba_necesidades.php`, `/api/api_coleba.php` | `armatupoliza.php` | `renta_mensual, fiador`, luego `payload` completo | Cotizador de póliza jurídica (Coleba) |
| `/api/api_presupuesto.php` | `armatupoliza.php` | `email, nombre, titulo, cotización` | Envío de cotización por correo |
| `/api/api_coleba_expediente_crear.php` | `armatupoliza.php` | `cotizacion, contacto: {rol, nombre, email, telefono}` | Crea expediente de póliza con datos de contacto completos |
| `/ficha-chat.php` | Home, `consulta-legal.php`, `lotes-en-preventa/`, `mejores-departamentos-aguascalientes/`, cada ficha de propiedad | `ref, message, history, personalidad, propiedad, landing` | Chat "Charlie" (LLM) — además **captura leads** (nombre/WhatsApp) según el propio comentario del código fuente |

**Lectura importante:** casi todos estos endpoints reciben datos personales de contacto (nombre, correo, teléfono) en texto plano por `POST` a un `.php`. No pude ver qué hacen esos scripts del lado del servidor (no tengo acceso al código fuente PHP), pero por el flujo es casi seguro que:
- Insertan/actualizan filas en Supabase (probablemente en tablas distintas a las que lee el frontend, posiblemente `contactos`, que confirmé que existe pero no es legible públicamente — buena señal).
- O mandan correo/notificación directa (p. ej. `api_presupuesto.php` dice explícitamente "envía cotización por correo").

---

## 4. Resumen por tipo de dato personal capturado

| Dato | Dónde se captura |
|---|---|
| Nombre | registro de broker, alerta de landing, cotización de póliza, chat (si el usuario lo da) |
| Correo | registro de broker, cotización de póliza (`api_presupuesto.php`) |
| Teléfono/celular | registro de broker, expediente de póliza, alertas de landing, chat |
| Contraseña | **solo** en `registro-trial.php` (alta de broker) |
| Datos del inmueble propio (para valuar/rentar/comparar) | `api_diagnostico.php`, `api_renta.php`, `api_compara.php`, `api_avaluo_solicitud.php` |
| Historial de conversación con el chat | `ficha-chat.php` (el `history` se manda completo en cada mensaje; no se sabe si también se persiste en servidor) |

---

## 5. Lo que no se pudo determinar desde afuera

- Si los endpoints PHP (`/api/*.php`) escriben en Supabase, en MySQL local de Bluehost, o en ambos.
- Qué pasa con la contraseña enviada en `registro-trial.php` (si se hashea en servidor — no se puede saber sin ver el código PHP; **nunca debería llegar en texto plano** pero por HTTPS el canal sí va cifrado en tránsito, hallazgo del otro documento sobre forzar HTTPS aplica directo aquí).
- Si `ficha-chat.php` guarda las conversaciones en una tabla (para "captura de leads" como dice el comentario del JS) y si esa tabla tiene las mismas políticas RLS que las demás.
- El contenido real de `terrenos-por-colonia.php` y `catalogo-colonias.html` no mostró llamadas `fetch()` — probablemente son estáticos o renderizan los datos server-side (PHP) antes de enviar el HTML, en vez de pedirlos por JS.

---

## 6. Recomendación puntual para este mapa

Antes de tocar nada de seguridad, vale la pena que confirmes (o me compartas acceso de solo lectura al código PHP) para saber **dónde termina físicamente cada `POST`** de la sección 3: si todos alimentan Supabase, conviene auditar ahí mismo las tablas destino (probablemente `contactos`, y alguna de leads/cotizaciones que no vi en el frontend) con el mismo criterio de RLS que usamos en el análisis de seguridad.
