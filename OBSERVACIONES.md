# Reproducir y actualizar observaciones locales

Desde la raíz de Piura Ahora, con el entorno aislado que contiene netCDF4 1.7.6, NumPy 2.5.5 y pyproj 3.7.2:

```powershell
& 'Temporales/Fase A venv/Scripts/python.exe' 'Proyecto/tools/actualizar_goes.py' --report 'Pruebas/Fase C/Transferencia.json'
```

Inicia el visor desde Proyecto:

```powershell
npm.cmd run build
npm.cmd run preview -- --port 4173 --strictPort
```

La dirección local es http://127.0.0.1:4173/. El mismo almacén funciona con npm.cmd run dev. El directorio Proyecto/.observaciones queda fuera de Git. Los PNG y el manifiesto se regeneran desde el inventario y los NetCDF locales. El modo demo se abre con el botón del visor o con /?demo=1.

## Capturas actuales por recorte regional

El [manual operativo](PUBLICACION.md) describe --live --regional. Ese modo lee bloques HTTPS con identidad ETag, limita la transferencia, evita guardar escenas completas y reutiliza imágenes ya comprobadas.

## Alternativa de fase C con NetCDF completo

El comando siguiente consulta NOAA y permite un máximo de 250 MB adicionales en esa ejecución. Usar únicamente después de autorizar **un nuevo presupuesto de descarga**. El presupuesto de la prueba del 26/12/2026 se utilizó para el archivo inicial.

```powershell
& 'Temporales/Fase A venv/Scripts/python.exe' 'Proyecto/tools/actualizar_goes.py' --live --budget-bytes 250000000 --watch-minutes 10
```

Con --budget-bytes 0 se puede consultar el catálogo y reutilizar archivos sin descargar escenas. Existen límites del catálogo, timeout, reintento, presupuesto acumulado por ejecución, clave de bloqueo por almacén y publicación atómica del manifiesto. Durante la revisión C, --live se probó con un almacén temporal separado para conservar el archivo de 120 minutos. El navegador sondea el manifiesto cada 60 s cuando está visible y con conexión. Una captura con 30 min o más de edad queda rotulada como anterior en modo live. El modo archivo conserva siempre su rótulo aunque la captura sea reciente.

El worker puede ejecutarse una vez o durante un intervalo acotado en la terminal. Se detiene al terminar ese intervalo. Si una interrupción abrupta deja actualizacion.lock, comprueba primero que el PID guardado ya no esté ejecutando la actualización antes de retirar el archivo. El caché se conserva para repetir pruebas. El almacenamiento y la ventana de un servicio permanente se revisarán antes del piloto.

## Comprobaciones

```powershell
# Desde la raíz de Piura Ahora con la muestra de fase C.
& 'Temporales/Fase A venv/Scripts/python.exe' 'Proyecto/tests/verificar_goes.py'

# Desde Proyecto con el archivo regenerado.
npm.cmd run build
npm.cmd run test:goes
npm.cmd run test:ui
```

Los archivos de prueba registran transferencia, integridad, geometría, fallos y capturas en [Pruebas/Fase C](../Pruebas/Fase%20C/). Los resultados de la aplicación corresponden a Edge local, con emulación móvil y de desconexión.
