# Diseño: MCP remoto de ags-scraper

Fecha: 2026-12-07. Estado: pendiente de aprobación.

## Intención

Consultar el Periódico Oficial y el catastro de Aguascalientes desde el celular,
para uso personal, usando la app de Claude. Es la primera etapa; una app propia
queda para después.

## Alcance

- Sí: un servidor MCP remoto, de solo lectura, agregado como conector en Claude.
- No: app móvil propia, leer el contenido de los PDF, cuentas de usuario.
- Evitar: reescribir los clientes o responder tantos datos que no se puedan usar
  desde el teléfono (una página de búsqueda pesa cerca de 590 KB).

## Enfoques

| Enfoque | A favor | En contra |
| --- | --- | --- |
| A. MCP en Vercel (**elegido**) | Disponible sin depender de la Mac | Depende de que el gobierno acepte peticiones desde la nube |
| B. MCP en la Mac con túnel | Sale desde la conexión de casa | La Mac debe estar encendida |

## Prueba realizada (2026-12-07)

Una función desechable en Vercel (proyecto `ags-probe`) y la misma consulta
desde la Mac:

- Periódico Oficial: responde con resultados desde ambos lados.
- Catastro: el puerto 6080 responde desde ambos lados, pero el servicio devuelve
  error 500 "Service may be stopped". Se vio en los municipios 1, 5 y 11. No se
  sabe si es temporal o si el servicio cambió; listar servicios pide token.

## Diseño

- Herramientas: `buscar_periodico`, `detalle_periodico` (incluye enlaces al PDF y
  al visor), `buscar_direccion`, `buscar_colonias`, `buscar_calles`.
- Las búsquedas devuelven 10 resultados por defecto, con el total y la opción de
  pedir otra página.
- Reutiliza `PeriodicoOficialClient` y `ViceaClient`.
- Dependencia nueva: SDK oficial `mcp` para Python, solo para el servidor. La
  librería y los CLI siguen sin dependencias.
- Transporte HTTP sin estado, desplegado en Vercel.
- Acceso sin inicio de sesión, en una ruta secreta guardada como variable de
  entorno. Quien tenga la URL puede usar el servidor.
- Si el catastro falla, la herramienta lo dice en español y no devuelve una lista
  vacía como si no hubiera resultados.

## Terminado cuando

Desde la app de Claude en el celular se puede buscar en el Periódico Oficial y
abrir un PDF. El catastro cuenta como terminado si su servicio vuelve; mientras
tanto, basta con que avise que no está disponible.

## A criterio de quien construya

Estructura de archivos, formato de las respuestas y manejo de tiempos de espera.
