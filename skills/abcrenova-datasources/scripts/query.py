#!/usr/bin/env python3
"""
query.py — hace la petición real a un "entry point" de datos de abcrenova.com
(o solo la muestra) y presenta la respuesta de forma legible.

Catálogo construido a partir de `entry-points-datos-abcrenova.md` (análisis
externo del 11-dic-2026). Sitio propio del usuario, confirmado como dueño.

Uso:
  python3 query.py list
  python3 query.py show <id>
  python3 query.py get  <id> [--param clave=valor ...] [--raw] [--limit N]
  python3 query.py curl <id>      # imprime el curl equivalente, sin ejecutarlo

Reglas de seguridad de este script (no se pueden saltar con flags):
  - Los endpoints marcados metodo="POST" NUNCA se ejecutan. `get`/`curl` sobre
    ellos solo imprimen el comando; no hay forma de enviarlos desde aquí.
    Son los que capturan datos reales de leads/usuarios (nombre, teléfono,
    correo, contraseña) — ejecutarlos crearía registros reales o dispararía
    correos/cotizaciones de verdad.
  - Los endpoints GET sí se ejecutan porque son de solo lectura (no cambian
    nada en el servidor ni en Supabase).
"""
import argparse
import json
import sys
import urllib.parse
import urllib.request
import urllib.error

BASE = "https://www.abcrenova.com"
SUPA_URL = "https://blnmtabhbioaajtocikg.supabase.co"
SUPA_KEY = "sb_publishable_tFE3FEHVzT354mwNka7jEA_I5Hqmnu2"  # clave pública (anon), ya expuesta en el HTML del sitio

# ---------------------------------------------------------------------------
# Catálogo de entry points. "ruta" puede llevar {param} para sustituir con --param.
# ---------------------------------------------------------------------------
ENDPOINTS = {
    # --- Supabase (leído directo por el navegador) --------------------------
    "supa-propietarios": {
        "metodo": "GET",
        "descripcion": "Supabase: propiedades de propietarios directos, activas y vigentes.",
        "url": SUPA_URL + "/rest/v1/propiedades_propietarios"
               "?activo=eq.true&fecha_vencimiento=gte.{hoy}"
               "&select=id_custom,nombre,tipo_propiedad,operacion,colonia,zona,municipio,"
               "precio,recamaras,banos,terreno_m2,construccion_m2,descripcion,"
               "amenidades_texto,cochera,activo,fecha_vencimiento,estado,plan"
               "&order=fecha_publicacion.desc",
        "headers": {"apikey": SUPA_KEY, "Accept": "application/json"},
        "params": {"hoy": "fecha ISO; si no se da se usa la de hoy"},
    },
    "supa-brokerpro": {
        "metodo": "GET",
        "descripcion": "Supabase: publicaciones de Broker Pro, filtradas por la app "
                        "(publicado + prioridad alta + autorizado). OJO: estos filtros "
                        "los pone el cliente, no el servidor — ver hallazgo de seguridad.",
        "url": SUPA_URL + "/rest/v1/publicaciones_brokerpro"
               "?estado=eq.publicado&naturaleza=eq.inmueble&prioridad=eq.alta&autoriza_abc=eq.true"
               "&select=ref,tipo,operacion,colonia,zona,precio,superficie,recamaras,"
               "baños,estacionamientos,amenidades,descripcion,telefono_publico,"
               "broker_nombre_publico,fecha_publicacion"
               "&order=fecha_publicacion.desc",
        "headers": {"apikey": SUPA_KEY, "Accept": "application/json"},
        "params": {},
    },
    "supa-brokerpro-raw": {
        "metodo": "GET",
        "descripcion": "Igual que supa-brokerpro pero SIN los filtros de negocio — "
                        "útil para auditar qué deja ver realmente la política RLS "
                        "actual (no para uso normal del sitio).",
        "url": SUPA_URL + "/rest/v1/publicaciones_brokerpro"
               "?select=id,naturaleza,estado,autoriza_abc,usuario_id,"
               "presupuesto_min,presupuesto_max,telefono_publico",
        "headers": {"apikey": SUPA_KEY, "Accept": "application/json", "Prefer": "count=exact"},
        "params": {},
    },

    # --- Archivos JSON estáticos ---------------------------------------------
    "data-json": {
        "metodo": "GET",
        "descripcion": "Catálogo completo del sitio (8,569 registros, 6.5 MB).",
        "url": BASE + "/data.json",
        "headers": {},
        "params": {},
    },
    "colonias-lista": {
        "metodo": "GET",
        "descripcion": "Lista de colonias (usada en avalúo, cuánto vale/rentar mi casa).",
        "url": BASE + "/observatorio/colonias_lista.json",
        "headers": {},
        "params": {},
    },
    "historicos-inversion": {
        "metodo": "GET",
        "descripcion": "Histórico de precios por zona (brokerspro/inversiones.php).",
        "url": BASE + "/api/historicos_inversion.json",
        "headers": {},
        "params": {},
    },
    "oportunidades-inversion": {
        "metodo": "GET",
        "descripcion": "Oportunidades de inversión por zona (brokerspro/inversiones.php).",
        "url": BASE + "/api/oportunidades_inversion.json",
        "headers": {},
        "params": {},
    },

    # --- Endpoints PHP de solo lectura ----------------------------------------
    "api-notarias": {
        "metodo": "GET",
        "descripcion": "Listado de notarías (notaria.php).",
        "url": BASE + "/api/notarias.php",
        "headers": {}, "params": {},
    },
    "api-notarias-geo": {
        "metodo": "GET",
        "descripcion": "Notarías en formato geojson (mapa.php).",
        "url": BASE + "/api/notarias.php?geo=1",
        "headers": {}, "params": {},
    },
    "api-catastro": {
        "metodo": "GET",
        "descripcion": "Polígonos de catastro dentro de un bbox del mapa.",
        "url": BASE + "/api/catastro.php?bbox={bbox}",
        "headers": {}, "params": {"bbox": "lonMin,latMin,lonMax,latMax"},
    },
    "api-mapa": {
        "metodo": "GET",
        "descripcion": "Puntos del mapa dentro de un query, o detalle con ?id=.",
        "url": BASE + "/api/mapa.php?{query}",
        "headers": {}, "params": {"query": "querystring completo, p.ej. id=123 o lat=...&lng=...&radio=..."},
    },
    "api-lugares": {
        "metodo": "GET",
        "descripcion": "Autocompletado de direcciones (usa sesión de Google Places).",
        "url": BASE + "/api/lugares.php?q={q}",
        "headers": {}, "params": {"q": "texto de búsqueda"},
    },
    "api-mis-publicaciones": {
        "metodo": "GET",
        "descripcion": "Inventario propio para el comparador (compara-3/).",
        "url": BASE + "/api/api_mis_publicaciones.php",
        "headers": {}, "params": {},
    },
    "api-informe-pago": {
        "metodo": "GET",
        "descripcion": "Estado de un informe pagado, por token (cuanto-vale-mi-casa/).",
        "url": BASE + "/api/api_informe_pago.php?t={token}",
        "headers": {}, "params": {"token": "token del informe"},
    },

    # --- Endpoints de escritura (POST) — NUNCA se ejecutan desde aquí --------
    "registro-trial": {
        "metodo": "POST",
        "descripcion": "Alta de broker nuevo en Broker Pro (nombre, inmobiliaria, "
                        "celular, correo, password, entidad, ciudad, promo).",
        "url": BASE + "/api/registro-trial.php",
        "headers": {}, "params": {},
        "body_ejemplo": {"nombre": "", "inmobiliaria": "", "celular": "", "correo": "",
                          "password": "", "entidad": "", "ciudad": "", "promo": ""},
    },
    "escritura-evaluar": {
        "metodo": "POST",
        "descripcion": "Simulación de gastos de escrituración.",
        "url": BASE + "/brokerspro/escritura-evaluar.php",
        "headers": {}, "params": {}, "body_ejemplo": {"datos": {}},
    },
    "api-avaluo-solicitud": {
        "metodo": "POST",
        "descripcion": "Solicitud de avalúo (avaluo.php).",
        "url": BASE + "/api_avaluo_solicitud.php",
        "headers": {}, "params": {}, "body_ejemplo": {"payload": {}},
    },
    "api-diagnostico": {
        "metodo": "POST",
        "descripcion": "Wizard 'cuánto vale mi casa'.",
        "url": BASE + "/api/api_diagnostico.php",
        "headers": {}, "params": {}, "body_ejemplo": {"payload": {}},
    },
    "api-renta": {
        "metodo": "POST",
        "descripcion": "Wizard 'cuánto rentar mi casa'.",
        "url": BASE + "/api/api_renta.php",
        "headers": {}, "params": {}, "body_ejemplo": {"payload": {}},
    },
    "api-compara": {
        "metodo": "POST",
        "descripcion": "Comparador de hasta 3 propiedades.",
        "url": BASE + "/api/api_compara.php",
        "headers": {}, "params": {}, "body_ejemplo": {},
    },
    "alerta-landing": {
        "metodo": "POST",
        "descripcion": "Suscripción a alertas desde una landing (captura contacto).",
        "url": BASE + "/api/alerta-landing.php",
        "headers": {}, "params": {}, "body_ejemplo": {},
    },
    "coleba-necesidades": {
        "metodo": "POST",
        "descripcion": "Cotizador de póliza jurídica — paso 1 (renta_mensual, fiador).",
        "url": BASE + "/api/api_coleba_necesidades.php",
        "headers": {}, "params": {}, "body_ejemplo": {"renta_mensual": 0, "fiador": None},
    },
    "coleba-cotizar": {
        "metodo": "POST",
        "descripcion": "Cotizador de póliza jurídica — cotización completa.",
        "url": BASE + "/api/api_coleba.php",
        "headers": {}, "params": {}, "body_ejemplo": {},
    },
    "api-presupuesto": {
        "metodo": "POST",
        "descripcion": "Envío de cotización por correo (email, nombre, titulo, cotización).",
        "url": BASE + "/api/api_presupuesto.php",
        "headers": {}, "params": {}, "body_ejemplo": {"email": "", "nombre": "", "titulo": ""},
    },
    "coleba-expediente-crear": {
        "metodo": "POST",
        "descripcion": "Crea expediente de póliza con datos de contacto completos "
                        "(rol, nombre, email, teléfono).",
        "url": BASE + "/api/api_coleba_expediente_crear.php",
        "headers": {}, "params": {}, "body_ejemplo": {"cotizacion": {}, "contacto": {}},
    },
    "ficha-chat": {
        "metodo": "POST",
        "descripcion": "Chat 'Charlie' (LLM) + captura de leads.",
        "url": BASE + "/ficha-chat.php",
        "headers": {}, "params": {},
        "body_ejemplo": {"ref": "LANDING-inicio", "message": "", "history": [],
                          "personalidad": None, "propiedad": {}, "landing": {}},
    },
}


def listar():
    print(f"{'ID':28} {'MÉTODO':7} DESCRIPCIÓN")
    for k, v in ENDPOINTS.items():
        print(f"{k:28} {v['metodo']:7} {v['descripcion']}")


def resolver_url(ep, overrides):
    url = ep["url"]
    params = dict(ep.get("params", {}))
    for k, v in overrides.items():
        params[k] = v
    if "{hoy}" in url and "hoy" not in overrides:
        import datetime
        overrides = dict(overrides)
        overrides["hoy"] = datetime.datetime.now(datetime.UTC).isoformat()
    try:
        resuelta = ep["url"].format(**overrides)
    except KeyError as e:
        faltante = str(e).strip("'")
        raise SystemExit(f"Falta el parámetro --param {faltante}=... para este endpoint.")
    # Separa esquema+host+path de la query para no destrozar el "?" y "&" al
    # codificar caracteres no-ASCII (p.ej. "baños") que algunos endpoints llevan.
    partido = urllib.parse.urlsplit(resuelta)
    query_segura = urllib.parse.quote(partido.query, safe="=&,.:%")
    return urllib.parse.urlunsplit((partido.scheme, partido.netloc, partido.path,
                                     query_segura, partido.fragment))


def mostrar(id_):
    ep = ENDPOINTS[id_]
    print(f"ID:          {id_}")
    print(f"Método:      {ep['metodo']}")
    print(f"Descripción: {ep['descripcion']}")
    print(f"URL:         {ep['url']}")
    if ep.get("headers"):
        print(f"Headers:     {ep['headers']}")
    if ep.get("params"):
        print(f"Parámetros:  {ep['params']}")
    if ep.get("body_ejemplo") is not None:
        print(f"Body ejemplo:\n{json.dumps(ep['body_ejemplo'], indent=2, ensure_ascii=False)}")
    if ep["metodo"] == "POST":
        print("\n⚠️  Este endpoint ESCRIBE datos reales (leads, cotizaciones, altas de "
              "usuario). Este script nunca lo ejecuta; usa 'curl' para ver el comando "
              "y decide tú si lo envías manualmente, con datos de prueba claramente "
              "marcados y sabiendo que puede quedar guardado en producción.")


def construir_curl(id_, params):
    ep = ENDPOINTS[id_]
    url = resolver_url(ep, params)
    partes = ["curl", "-s", "-X", ep["metodo"], f"'{url}'"]
    for k, v in ep.get("headers", {}).items():
        partes += ["-H", f"'{k}: {v}'"]
    if ep["metodo"] == "POST":
        partes += ["-H", "'Content-Type: application/json'"]
        body = ep.get("body_ejemplo", {})
        partes += ["-d", f"'{json.dumps(body, ensure_ascii=False)}'"]
    return " ".join(partes)


def hacer_get(id_, params, raw, limit):
    ep = ENDPOINTS[id_]
    if ep["metodo"] != "GET":
        print(construir_curl(id_, params))
        print("\n⚠️  No se ejecuta: es un endpoint de escritura (POST). "
              "Arriba tienes el curl equivalente, sin enviarlo.")
        return
    url = resolver_url(ep, params)
    headers = {"User-Agent": "Mozilla/5.0 (abcrenova-datasources skill)",
               "Accept": "application/json, */*;q=0.8"}
    headers.update(ep.get("headers", {}))
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = resp.read()
    except urllib.error.HTTPError as e:
        cuerpo = e.read().decode("utf-8", errors="replace")
        print(f"HTTP {e.code} {e.reason}")
        print(cuerpo[:2000])
        return
    except urllib.error.URLError as e:
        print(f"Error de red: {e.reason}")
        return
    texto = data.decode("utf-8", errors="replace")
    if raw:
        print(texto)
        return
    try:
        obj = json.loads(texto)
    except json.JSONDecodeError:
        print(texto[: (limit or 2000)])
        return
    if isinstance(obj, list):
        print(f"[{len(obj)} elementos]")
        for item in obj[: (limit or 5)]:
            print(json.dumps(item, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(obj, ensure_ascii=False, indent=2)[: (limit or 4000) * 10 if limit else None])


def main():
    p = argparse.ArgumentParser(description="Consulta los entry points de datos de abcrenova.com")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list")

    sp_show = sub.add_parser("show")
    sp_show.add_argument("id")

    sp_curl = sub.add_parser("curl")
    sp_curl.add_argument("id")
    sp_curl.add_argument("--param", action="append", default=[])

    sp_get = sub.add_parser("get")
    sp_get.add_argument("id")
    sp_get.add_argument("--param", action="append", default=[])
    sp_get.add_argument("--raw", action="store_true")
    sp_get.add_argument("--limit", type=int, default=None)

    args = p.parse_args()

    if args.cmd == "list":
        listar()
        return

    if args.id not in ENDPOINTS:
        raise SystemExit(f"ID desconocido: {args.id}. Usa 'list' para ver los disponibles.")

    if args.cmd == "show":
        mostrar(args.id)
        return

    params = {}
    if hasattr(args, "param"):
        for item in args.param:
            if "=" not in item:
                raise SystemExit(f"--param debe ser clave=valor, recibí: {item}")
            k, v = item.split("=", 1)
            params[k] = v

    if args.cmd == "curl":
        print(construir_curl(args.id, params))
        return

    if args.cmd == "get":
        hacer_get(args.id, params, args.raw, args.limit)
        return


if __name__ == "__main__":
    main()
