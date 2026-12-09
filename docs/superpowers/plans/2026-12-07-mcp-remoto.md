# MCP remoto de ags-scraper: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Consultar el Periódico Oficial y el catastro desde la app de Claude en el celular.

**Architecture:** `ags_scraper/mcp_server.py` expone los clientes existentes como herramientas MCP y construye una app ASGI sin estado. `index.py` la publica en Vercel bajo una ruta secreta.

**Tech Stack:** Python 3.13, SDK `mcp==2.3.0` (`from mcp.server import MCPServer`), Vercel, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-07-mcp-remoto-design.md`

## Global Constraints

- La librería y los CLI siguen con Python 3.9+ y solo librería estándar; `ags_scraper/__init__.py` no importa `mcp_server`.
- Código en inglés; mensajes al usuario en español; sin comentarios innecesarios.
- Solo lectura; los datos del gobierno no requieren credenciales.
- Búsquedas: 10 resultados por defecto, con total y opción de otra página.
- Un fallo de la fuente se reporta como error, nunca como lista vacía.
- No hacer commit salvo que el usuario lo pida.
- El secreto de la ruta no entra a git ni al despliegue como archivo.

## Review Focus

- `calle` o `nombre` en blanco: error que pide el dato, sin consultar todo.
- `numero` o `cve_colonia` con comillas (la librería los inserta sin escapar en el `where`): se rechazan sin consultar.
- Fecha o tipo de publicación inválidos: error legible en español.
- Tiempo de espera o corte de red (`OSError`): "no está disponible", sin traza.
- `pagina` mayor que la última: lista vacía con el total correcto.

## Hallazgo que cambia el plan (2026-12-07)

`indiceActual` es el primer registro (1, 501, 1001), no el número de página. El
orden del servidor no es por fecha: para "reglamento" (1495 resultados), lo de
2026 está en el tercer bloque. Para mostrar primero lo más reciente hay que traer
todos los bloques y ordenar.

---

### Task 1: Corregir la paginación del Periódico Oficial

**Files:**
- Modify: `ags_scraper/periodico.py` (`buscar`), `AGENTS.md` (endpoints clave)
- Create: `tests/__init__.py`, `tests/test_periodico.py`

**Interfaces:**
- Produces: `buscar(..., pagina=n)` envía `indiceActual = (n - 1) * RESULTS_PER_PAGE + 1`.

- [x] **Step 1:** Escribir `test_page_is_sent_as_record_offset`: reemplazar `client._post` por un fake que guarde el payload y devuelva `{"d": ""}`; afirmar `indiceActual` igual a `1`, `501` y `1001` para `pagina` 1, 2 y 3, y `1` para `pagina=0`.
- [x] **Step 2:** `python3 -m unittest tests.test_periodico -v` → FAIL (`2 != 501`).
- [x] **Step 3:** Aplicar la fórmula y documentar en `AGENTS.md` que `indiceActual` es el primer registro.
- [x] **Step 4:** Repetir el comando → PASS. Verificar en vivo que `python3 poe.py search -t reglamento -p 3 -n 3` muestra periódicos distintos a los de `-p 1`.

### Task 2: Herramientas del Periódico Oficial

**Files:**
- Create: `ags_scraper/mcp_server.py`, `requirements.txt` (`mcp==2.3.0`), `tests/test_mcp_periodico.py`

**Interfaces:**
- Produces: `build_server(poe=None, vicea_factory=ViceaClient) -> MCPServer`.
- Herramienta `buscar_periodico(titulo="", contenido="", fecha_ini="", fecha_fin="", tipo_publicacion="", pagina=1, limite=10)` → `{"total", "pagina", "paginas", "resultados": [{"id", "fecha", "numero", "tomo", "edicion", "seccion", "extracto", "pdf"}]}`.
- Herramienta `detalle_periodico(id_periodico: int, pagina=1)` → `{"id", "pdf", "total", "pagina", "documentos": [{"titulo", "tipo", "dependencia", "pagina_pdf", "visor"}]}`, 25 por página.
- `MAX_BLOCKS = 5`; `limite` se acota a 1..25; `extracto` son los primeros 300 caracteres de `Contenido`.
- Fallos: `ToolError` (`mcp.server.mcpserver.exceptions`).

- [x] **Step 1:** Preparar el entorno: `uv venv -p 3.13 .venv && uv pip install -p .venv/bin/python -r requirements.txt`.
- [x] **Step 2:** Escribir las pruebas con un cliente falso, invocando `await server.call_tool(name, args)` y leyendo `json.loads(result.content[0].text)`:
  - `test_newest_first_across_blocks`: `Total=1001`, la fecha más nueva en el bloque 3; es `resultados[0]` y se pidieron `pagina` 1, 2 y 3.
  - `test_defaults_to_10_and_pages`: con 12 registros, `len == 10`, `paginas == 2`; `pagina=2` trae 2.
  - `test_page_past_end_is_empty_with_total`: `pagina=9` → `resultados == []`, `total == 12`.
  - `test_too_broad_asks_for_dates`: `Total=2501` → `ToolError` que contiene `"fechas"`.
  - `test_invalid_date_is_readable`: `buscar` lanza `ValueError("Fecha inválida ...")` → `ToolError` que contiene `"Fecha inválida"`.
  - `test_network_failure_says_unavailable`: `buscar` lanza `TimeoutError` → `ToolError` que contiene `"no está disponible"`.
  - `test_detail_links_to_pdf_page`: `visor` termina en `#page=<Pagina>`.
  - `test_unknown_issue_is_error`: `detalle` devuelve `[]` → `ToolError`.
- [x] **Step 3:** `.venv/bin/python -m unittest tests.test_mcp_periodico -v` → FAIL (módulo inexistente).
- [x] **Step 4:** Implementar. El cliente por defecto es `PeriodicoOficialClient(timeout=45)`; las descripciones de las herramientas van en español.
- [x] **Step 5:** Repetir → PASS.

### Task 3: Herramientas del catastro

**Files:**
- Modify: `ags_scraper/mcp_server.py`, `ags_scraper/vicia.py` (`informacion_direccion`)
- Create: `tests/test_mcp_catastro.py`

**Interfaces:**
- `ViceaClient.informacion_direccion(calle, numero, asentamiento=None, limit=50)` pasa `limit` a `buscar_direccion`.
- `vicea_factory(municipio, timeout=45)`.
- `buscar_direccion(calle, numero, colonia="", municipio="aguascalientes")` → `{"total", "resultados": [{"domicilio", "mapa", "predios"}]}`, máximo 10.
- `buscar_colonias(nombre, municipio="aguascalientes")` y `buscar_calles(nombre, municipio="aguascalientes", cve_colonia="")` → `{"total", "resultados": [atributos]}`, máximo 25.
- `numero` válido: `[0-9A-Za-z -]{1,10}`; `cve_colonia`: solo dígitos.

- [x] **Step 1:** Escribir las pruebas:
  - `test_service_stopped_is_error_not_empty`: el fake lanza `RuntimeError("Error de ArcGIS: ...")` en las tres herramientas → `ToolError` que contiene `"catastro"` y `"no está disponible"`.
  - `test_network_failure_says_unavailable`: `OSError` → igual.
  - `test_no_matches_is_empty_list`: `[]` → `total == 0`.
  - `test_blank_name_is_rejected`: `calle="  "` y `nombre=""` → `ToolError`, cero llamadas al fake.
  - `test_quotes_are_rejected`: `numero="1' OR '1'='1"` y `cve_colonia="1'"` → `ToolError`, cero llamadas.
  - `test_unknown_municipality_is_readable`: `municipio="x"` con `ViceaClient` real → `ToolError` que contiene `"Municipio no reconocido"`.
- [x] **Step 2:** `.venv/bin/python -m unittest tests.test_mcp_catastro -v` → FAIL.
- [x] **Step 3:** Implementar; `mapa` usa `ViceaClient.url_maps` con el centroide, o `None`.
- [x] **Step 4:** `.venv/bin/python -m unittest discover -v` → PASS.

### Task 4: App HTTP y despliegue

**Files:**
- Modify: `ags_scraper/mcp_server.py`, `.gitignore`, `README.md`
- Create: `index.py`, `.python-version` (`3.13`), `.vercelignore`, `tests/test_mcp_http.py`

**Interfaces:**
- `build_app(secret: str) -> Starlette`: ruta `/{secret}/mcp`, `stateless_http=True`, `json_response=True`, `transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False)` (sin esto el SDK responde 421 al dominio de Vercel). `ValueError` si `len(secret) < 32`.
- `index.py`: `app = build_app(os.environ["MCP_SECRET"])`.
- `.vercelignore` excluye `pyproject.toml` (para que Vercel instale `requirements.txt`), `tests/`, `docs/`, `pdfs/`, `skills/`, `.venv/`, `.mcp-url`.
- `.gitignore` agrega `.mcp-url` y `.vercel`.

- [x] **Step 1:** Escribir pruebas con `starlette.testclient.TestClient(app, base_url="https://x.vercel.app")`: `initialize` en `/{secret}/mcp` → 200; en `/mcp` → 404; `tools/list` devuelve exactamente las cinco herramientas; `build_app("corto")` lanza `ValueError`.
- [x] **Step 2:** Correr → FAIL; implementar; correr `discover` → PASS.
- [x] **Step 3:** Generar el secreto con `openssl rand -hex 24`, crear el proyecto `ags-scraper-mcp` con `vercel link`, guardar `MCP_SECRET` como variable de producción, desplegar con `vercel deploy --prod` y escribir la URL completa en `.mcp-url`.
- [x] **Step 4:** Sin token de protección, contra el dominio de producción: `initialize` → 200, `/mcp` → 404, `buscar_periodico` con `titulo="reglamento"` devuelve resultados y `buscar_colonias` devuelve resultados o el aviso de no disponible.
- [x] **Step 5:** Documentar en `README.md` las herramientas, el despliegue y cómo agregar el conector.
- [ ] **Step 6 (usuario):** En claude.ai, agregar un conector personalizado con la URL de `.mcp-url`, sin inicio de sesión; en el celular, buscar un reglamento y abrir un PDF.
