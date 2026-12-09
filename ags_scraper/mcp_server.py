"""Servidor MCP de solo lectura sobre los clientes de ags-scraper (requiere ``mcp``)."""

from __future__ import annotations

import json
import math
import re
from contextlib import contextmanager
from http.client import HTTPException
from typing import Any, Dict, Iterator, List, Optional

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.applications import Starlette

from .periodico import RESULTS_PER_PAGE, PeriodicoOficialClient
from .vicia import ViceaClient

MAX_BLOCKS = 5
MAX_LIMIT = 25
DETAIL_PAGE_SIZE = 25
EXCERPT_LENGTH = 300
TIMEOUT = 45
ADDRESS_LIMIT = 10
MIN_SECRET_LENGTH = 32
EXTERIOR_NUMBER = re.compile(r"[0-9A-Za-z -]{1,10}")

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=True)


@contextmanager
def _source(name: str) -> Iterator[None]:
    unavailable = f"{name} no está disponible ahora"
    try:
        yield
    except json.JSONDecodeError as exc:
        raise ToolError(f"{unavailable}: respuesta ilegible.") from exc
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    except (OSError, RuntimeError, HTTPException) as exc:
        raise ToolError(f"{unavailable}: {exc}") from exc


def _issue(record: Dict[str, Any]) -> Dict[str, Any]:
    number = record["IdPeriodico"]
    return {
        "id": number,
        "fecha": str(record.get("FechaPublicacion", ""))[:10],
        "numero": record.get("Numero"),
        "tomo": record.get("Tomo"),
        "edicion": record.get("Edicion"),
        "seccion": record.get("Seccion"),
        "extracto": (record.get("Contenido") or "")[:EXCERPT_LENGTH],
        "pdf": PeriodicoOficialClient.url_pdf(number),
    }


def _add_periodico_tools(server: MCPServer, client: PeriodicoOficialClient) -> None:
    @server.tool(annotations=READ_ONLY)
    def buscar_periodico(
        titulo: str = "",
        contenido: str = "",
        fecha_ini: str = "",
        fecha_fin: str = "",
        tipo_publicacion: str = "",
        pagina: int = 1,
        limite: int = 10,
    ) -> Dict[str, Any]:
        """Busca en el Periódico Oficial de Aguascalientes, de lo más reciente a lo más antiguo.

        Fechas en formato dd/mm/yyyy. tipo_publicacion acepta nombres como
        'decreto', 'reglamento' o 'edicto'. La búsqueda por contenido (texto
        completo) es lenta e intermitente; prefiere titulo.
        """
        filters = {
            "titulo": titulo,
            "contenido": contenido,
            "fecha_ini": fecha_ini,
            "fecha_fin": fecha_fin,
            "tipo_publicacion": tipo_publicacion,
        }
        with _source("El Periódico Oficial"):
            records: List[Dict[str, Any]] = client.buscar(pagina=1, **filters)
            total = records[0].get("Total", len(records)) if records else 0
            blocks = math.ceil(total / RESULTS_PER_PAGE)
            if blocks > MAX_BLOCKS:
                raise ToolError(
                    f"Hay {total} coincidencias. Acota la búsqueda con fechas "
                    "(fecha_ini, fecha_fin) o con un título más específico."
                )
            for block in range(2, blocks + 1):
                records = records + client.buscar(pagina=block, **filters)
        records = sorted(records, key=lambda r: str(r.get("FechaPublicacion", "")), reverse=True)
        size = min(max(limite, 1), MAX_LIMIT)
        page = max(pagina, 1)
        return {
            "total": total,
            "pagina": page,
            "paginas": math.ceil(len(records) / size),
            "resultados": [_issue(r) for r in records[(page - 1) * size:page * size]],
        }

    @server.tool(annotations=READ_ONLY)
    def detalle_periodico(id_periodico: int, pagina: int = 1) -> Dict[str, Any]:
        """Documentos dentro de un periódico, con enlace al PDF y a la página de cada uno."""
        with _source("El Periódico Oficial"):
            records = client.detalle(id_periodico)
        if not records:
            raise ToolError(f"No encontré el periódico {id_periodico}.")
        page = max(pagina, 1)
        shown = records[(page - 1) * DETAIL_PAGE_SIZE:page * DETAIL_PAGE_SIZE]
        return {
            "id": id_periodico,
            "pdf": PeriodicoOficialClient.url_pdf(id_periodico),
            "total": len(records),
            "pagina": page,
            "documentos": [
                {
                    "titulo": r.get("NombreDocumento"),
                    "tipo": r.get("TipoPublicacion"),
                    "dependencia": r.get("Dependencia"),
                    "pagina_pdf": r.get("Pagina"),
                    "visor": PeriodicoOficialClient.url_visor(id_periodico, r.get("Pagina") or 1),
                }
                for r in shown
            ],
        }


def _required(value: str, name: str) -> str:
    value = value.strip()
    if not value:
        raise ToolError(f"Falta el dato: {name}.")
    return value


def _listing(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"total": len(items), "resultados": items}


def _add_catastro_tools(server: MCPServer, factory: Any) -> None:
    source = "El catastro (visor VICEA)"

    @server.tool(annotations=READ_ONLY)
    def buscar_direccion(
        calle: str, numero: str, colonia: str = "", municipio: str = "aguascalientes"
    ) -> Dict[str, Any]:
        """Domicilios del catastro por calle y número, con sus predios y clave catastral."""
        calle = _required(calle, "calle")
        numero = _required(numero, "numero")
        if not EXTERIOR_NUMBER.fullmatch(numero):
            raise ToolError("Número exterior inválido: usa solo letras, dígitos, espacios o guiones.")
        with _source(source):
            found = factory(municipio, timeout=TIMEOUT).informacion_direccion(
                calle, numero, colonia.strip() or None, limit=ADDRESS_LIMIT
            )
        return _listing([
            {
                "domicilio": item["attributes"],
                "mapa": ViceaClient.url_maps(**item["centroide"]) if item["centroide"] else None,
                "predios": item["predios"],
            }
            for item in found
        ])

    @server.tool(annotations=READ_ONLY)
    def buscar_colonias(nombre: str, municipio: str = "aguascalientes") -> Dict[str, Any]:
        """Colonias o fraccionamientos del catastro cuyo nombre contiene el texto."""
        nombre = _required(nombre, "nombre")
        with _source(source):
            found = factory(municipio, timeout=TIMEOUT).buscar_asentamientos(nombre, limit=MAX_LIMIT)
        return _listing([f.get("attributes", {}) for f in found])

    @server.tool(annotations=READ_ONLY)
    def buscar_calles(
        nombre: str, municipio: str = "aguascalientes", cve_colonia: str = ""
    ) -> Dict[str, Any]:
        """Calles del catastro cuyo nombre contiene el texto, opcionalmente en una colonia."""
        nombre = _required(nombre, "nombre")
        cve_colonia = cve_colonia.strip()
        if cve_colonia and not re.fullmatch(r"[0-9]+", cve_colonia):
            raise ToolError("Clave de colonia inválida: solo dígitos.")
        with _source(source):
            found = factory(municipio, timeout=TIMEOUT).buscar_vialidades(
                nombre, cve_colonia or None, limit=MAX_LIMIT
            )
        return _listing([f.get("attributes", {}) for f in found])


def build_server(
    poe: Optional[PeriodicoOficialClient] = None,
    vicea_factory: Any = ViceaClient,
) -> MCPServer:
    server = MCPServer("ags-scraper")
    _add_periodico_tools(server, poe or PeriodicoOficialClient(timeout=TIMEOUT))
    _add_catastro_tools(server, vicea_factory)
    return server


def build_app(secret: str) -> Starlette:
    if len(secret) < MIN_SECRET_LENGTH:
        raise ValueError(f"MCP_SECRET debe tener al menos {MIN_SECRET_LENGTH} caracteres.")
    return build_server().streamable_http_app(
        streamable_http_path=f"/{secret}/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
