# Operar Piura Ahora de forma independiente

Para el lanzamiento gratuito, usa [GitHub Pages y GitHub Actions](PAGES.md). El documento conserva también las instrucciones del piloto local y la alternativa de un servidor administrado por el propietario.

El visor estático conserva el mapa de las ocho provincias, la animación satelital, la intensidad de la capa y la hora y edad de captura. La versión inicial ofrece satélite y avisos oficiales. El radar y el laboratorio de 60 minutos quedan para versiones posteriores.

## Compilar y abrir el ZIP

Desde Proyecto y con Node.js ≥22.12, ejecuta:

```powershell
npm.cmd ci
npm.cmd run build:public
```

El sitio se genera en dist-public. Despliega ese directorio como sitio web estático. Reconstruirlo puede limpiar su contenido. Conserva la salida de capturas en un directorio separado para que una actualización de código no interrumpa la ingesta.

Para reconstruir el ZIP con la muestra real de fase C, prepara primero el archivo mediante [OBSERVACIONES.md](OBSERVACIONES.md). Desde Proyecto, ejecuta:

```powershell
python tools/empaquetar_publico.py --output '../Entregables/Piura Ahora - visor de archivo.zip'
```

El ZIP contiene ABRIR.txt. Una vez extraído, se abre con `python -m http.server 8000 --bind 127.0.0.1` y un navegador en http://127.0.0.1:8000/. El HTML directo mediante file:// dificulta las peticiones del visor. Las capturas archivadas funcionan en el servidor local sin Internet.

## Generar datos actuales

Desde la raíz con el entorno de prueba existente:

```powershell
$env:PYTHONPATH = (Resolve-Path 'Temporales/Fase E hdf').Path
& 'Temporales/Fase A venv/Scripts/python.exe' Proyecto/tools/actualizar_goes.py --live --regional --watch-minutes 8 --budget-bytes 16000000 --output Temporales/Piloto-estatico/observaciones
```

También funciona en un entorno Python con NumPy 2.5.5, netCDF4 1.7.6, pyproj 3.7.2 y h5py 3.16.0 en plataforma compatible. Sin --watch-minutes ejecuta una consulta. Con esa opción, intenta actualizar cada 90 s y termina al llegar al límite. El presupuesto se comparte en esa ejecución. Los catálogos XML tienen tope independiente y se contabilizan por separado. El primer arranque rellena hasta 120 minutos. Los ciclos siguientes reutilizan imágenes verificadas, producen PNG nuevos y reemplazan el manifiesto al final. Los PNG fuera de ventana tienen al menos 24 h de gracia antes de la limpieza en modo regional.

## Servir y programar

- Sirve los assets del compilado y monta el almacén de datos bajo observaciones, en el mismo origen. Expón únicamente observaciones/manifest.json y observaciones/frames/{sha256}.png. Desactiva el listado de directorios y las rutas temporales.
- Entrega el manifiesto como application/json con Cache-Control no-store y los PNG como image/png con caché inmutable y duración de un día. Activa HTTPS para la publicación. Prueba el montaje antes de cambiar DNS o abrir el acceso.
- Como piloto, usa un programador del sistema cada dos horas con --watch-minutes 119 y --budget-bytes 16000000. El tope teórico para bloques es 192 MB por día con 12 arranques. Añade el catálogo y la sobrecarga de red. En el primer intervalo puede haber más carga por rellenar el historial. Registra las líneas JSON y comprueba la edad a partir de observed_at. A 30 min el visor advierte que la última captura es anterior.
- Comprueba el contratiempo de una caída de NOAA y la recuperación del ciclo siguiente. Mantén el estado previo disponible y sirve su edad. Retira un bloqueo residual solo después de comprobar que su PID ya no ejecuta el actualizador.
- El programador, el servidor y el almacenamiento pueden operar sin ChatGPT, incluso en máquinas distintas con el montaje del almacén adecuado. El piloto local no es un servicio continuo. La publicación y el proveedor están pendientes de autorización.

La fuente GOES‑19 permite reutilización de datos NOAA NODD. Conserva la atribución NOAA/NESDIS y aclara que Piura Ahora aplica recorte, reproyección y color. [Registro NOAA GOES en AWS](https://registry.opendata.aws/noaa-goes/).
