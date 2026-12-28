# Estimación experimental de movimiento

El motor funciona en CPU y usa tres escenas GOES‑19 C13 ya adquiridas por el flujo de observaciones. Lee temperatura y DQF del NetCDF local. La vista de estimaciones tiene su propio manifiesto y un almacén ignorado por Git. El [contrato de observaciones](CONTRATO-GOES.md) conserva estimates como lista vacía.

## Repetir el ensayo archivado

Desde la carpeta raíz de Piura Ahora, con el entorno de fase A y la rueda OpenCV local:

```powershell
$env:PYTHONPATH = 'Temporales/Fase D opencv'
$pythonPiura = 'Temporales/Fase A venv/Scripts/python.exe'
& $pythonPiura 'Proyecto/tools/estimar_movimiento.py' --archive-at '2026-12-26T19:46:36.000Z' --evidence 'Pruebas/Fase D'
& $pythonPiura 'Proyecto/tools/estimar_movimiento.py' --evidence 'Pruebas/Fase D'
if ($LASTEXITCODE -ne 2) { throw 'Se esperaba suspensión para el archivo antiguo.' }
& $pythonPiura 'Proyecto/tests/verificar_movimiento.py'
```

La prueba requiere tanto el ensayo archivado generado como la comprobación de suspensión local guardada. Para repetir la suspensión con los archivos actuales, ejecutar el mismo comando sin --archive-at. El código de salida 2 indica una suspensión esperada. Si el actualizador C tiene una captura reciente y conserva el NetCDF y su recibo, el modo local puede leer directamente su manifiesto. La alternativa --report acepta un inventario local de descargas verificadas. El motor D no necesita acceder a la red.

Para instalar la dependencia de nuevo, usar Python 3.14.6 y la rueda Windows x64 de OpenCV 4.13.0.92 archivada en Temporales/Fase D ruedas, verificando tamaño y SHA-256 contra [OpenCV.json](../Pruebas/Fase%20D/OpenCV.json). Instalar con pip install --no-index --no-deps --target 'Temporales/Fase D opencv' y pasar la ruta de la rueda. NumPy 2.5.5 se reutiliza del entorno A. [Distribución PyPI](https://pypi.org/project/opencv-python-headless/4.13.0.92/).

## Revisar en el navegador local

Desde Proyecto, activar el laboratorio solo en loopback:

```powershell
npm.cmd run build
$env:PIURA_LAB = '1'
npm.cmd run preview -- --port 4173 --strictPort
```

- /laboratorio.html muestra el ensayo archivado.
- /laboratorio.html?modo=local muestra la suspensión de estimaciones recientes que fija la política de fase E.
- npm.cmd run test:motion comprueba el bloqueo del endpoint sin habilitación, la visualización de horizonte, el rechazo de datos incompatibles y la separación respecto del visor. La prueba configura la habilitación por sí misma.
- Las capas de fase D permanecen limitadas a revisión local. Antes de un piloto externo deben cumplirse los criterios independientes de fase E y las aprobaciones de publicación.

## Contrato del motor

- /estimaciones/{archive,local}/manifest.json sirve schema_version 1, scope local_experiment, modo, estado, motivo de suspensión, tiempos de emisión y cálculo UTC, ID y hora base, tres entradas y seis horizontes como máximo.
- Cada horizonte tiene kind SAT_CLOUD_ESTIMATE, valid_at exacto desde la captura base, horizon_min, fracción válida del núcleo, EPSG:3857 de presentación, coordenadas del PNG y estado ready, expired o insufficient_coverage. Solo ready incluye asset_url, checksum y size. El visor valida el contrato y no acepta un horizonte fuera de +10…+60.
- El archivo Campos-*.npz conserva kelvin numérico recortado al núcleo. Incluye observación, persistencia, traslación cuando pasa su control, flujo denso por horizonte y componentes del vector este/norte en m/s. Los inválidos se conservan como NaN. El NPZ no es un recurso del visor.
- La estimación archivada usa un reloj histórico posterior al fin de descarga de las entradas. computed_at indica cuándo se calculó realmente. En modo reciente, el navegador vuelve a comprobar caducidad y edad durante toda la consulta.

[Rejilla, halo y controles](REJILLA-MOVIMIENTO.md) · [Resultados de fase D](../Referencias/06%20Verificación%20fase%20D.md)
