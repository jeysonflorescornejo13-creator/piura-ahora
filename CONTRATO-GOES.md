# Contrato de observaciones GOES‑19 · v1

El cliente consulta GET /observaciones/manifest.json en el mismo origen. Las imágenes se sirven desde /observaciones/frames/{sha256}.png. El navegador recibe únicamente metadatos y PNG regionales. El procesador Python consulta los objetos NOAA, aplica la máscara y publica el manifiesto después de verificar y guardar las imágenes. El servidor usa no-store para el manifiesto e inmutabilidad para PNG con nombre por contenido.

## Manifiesto

| Campo | Tipo y significado |
|---|---|
| schema_version | Entero 1. Contrato validado por el visor. |
| mode | archive para una secuencia capturada y conservada localmente, live para la ingesta del catálogo. El visor muestra la edad en ambos casos. |
| generated_at, last_checked_at, last_success_at | UTC ISO 8601 con milisegundos y Z. Último cálculo, última revisión, y última revisión con resultados válidos y sin error. last_success_at puede ser nulo. |
| status, unavailable_reason | ok, degraded o unavailable. La razón es nula cuando el proceso termina correctamente. El cliente conserva en memoria el último conjunto correcto ante fallo de actualización. |
| latest_obs_id, observations | Identificador de la captura más reciente o nulo. Lista ordenada de hasta 13 escenas, durante un máx. de 120 min, una por intervalo nominal de 10 min. Los huecos se derivan de los intervalos ausentes. |
| estimates | Lista vacía en fase C. |
| source_metadata | ID, nombre, atribución, enlace NOAA, método S3 HTTPS anónimo, fecha de revisión de términos, intervalo nominal 600 s, responsable y versión de la escala IR. |

## Observación

| Campo | Tipo y significado |
|---|---|
| id, source_id, kind | Nombre del objeto GOES sin .nc, goes19-abi-c13 y SAT_OBS. |
| observed_at | Punto medio del barrido de disco completo, en UTC. Es una referencia aproximada para Piura. La interfaz convierte a America/Lima y calcula la edad respecto de ese instante. |
| scan_start_at, scan_end_at, created_at | Tiempos leídos del NetCDF y cotejados con los tres tiempos codificados en el nombre de objeto. |
| available_at, first_seen_at, fetched_at | Marca LastModified de S3, primera consulta en que el flujo local vio el objeto, y fin de descarga local. Pueden ser nulos si falta evidencia. LastModified no equivale al primer instante de visibilidad. Una verificación de un archivo previo no altera su hora de adquisición. |
| units, coverage, validity, quality_flags | K de origen, cobertura regional con halo, valid o partial. Se aceptan píxeles con DQF 0 y CMI finito. Se guardan los conteos, dimensiones del recorte original y rango numérico medido. |
| native_crs, rendered_crs | Atributos vistos en el grid_mapping CF del NetCDF. La imagen se reamuestra a EPSG:3857 con paso de 2.000 m en esa proyección. |
| raster_bounds, projected_bounds | Oeste, sur, este, norte por borde exterior. raster_bounds en longitud/latitud WGS84 para Leaflet. projected_bounds en metros EPSG:3857. |
| size, asset_url, checksum | Ancho, alto, bytes. Ruta relativa con el SHA-256 incrustado y PNG indexado de hasta 250.000 bytes. El navegador verifica bytes, hash y dimensiones antes de mostrarlo. |
| source_url, source_bytes, source_sha256 | URL NOAA, tamaño del objeto completo y SHA-256 cuando se leyó el objeto completo. Con descarga regional, source_sha256 es nulo. |
| acquisition | Omitido para objetos completos. Para recorte regional incluye method = https_ranges, ETag fijado entre bloques, receipt_sha256 de las ternas [inicio, fin, SHA-256] ordenadas y serializadas como JSON compacto, y charged_bytes reservados para los intentos de transferencia. |
| issued_at, valid_at, horizon_min, algorithm_version | Los tres primeros son nulos para observaciones. ir-c13-v1 identifica la versión de procesamiento visual, sin extrapolación. |

La presentación clasifica temperaturas en °C mediante umbrales fijos −60, −40, −20, 0 y 20. Los valores inválidos son transparentes. La temperatura de brillo IR puede representar nubosidad y superficies. La intensidad de precipitación requiere otro producto. La leyenda no expresa una categoría de riesgo.

El recorte toma centros de píxel en una rejilla de visualización EPSG:3857. Transforma esos centros a la rejilla ABI del archivo, lee solo la ventana necesaria y usa el vecino más cercano junto con su DQF. El dominio incluye las ocho provincias y el halo provisional de fase A. El muestreo de 2 km es de visualización. El paralaje nuboso puede desplazar estructuras elevadas sobre el mapa.
