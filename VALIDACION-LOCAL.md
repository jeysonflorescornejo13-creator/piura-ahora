# Repetir la validación independiente

El protocolo y motor de fase D ya están congelados. La validación opera con los 90 recortes numéricos del archivo local en Datos/Fase E/recortes y el inventario Pruebas/Fase E/Catalogo.json.

Desde la raíz de Piura Ahora:

```powershell
$env:PYTHONPATH='Temporales/Fase D opencv'
$pythonPiura='Temporales/Fase A venv/Scripts/python.exe'
& $pythonPiura 'Proyecto/tests/verificar_validacion.py'
& $pythonPiura 'Proyecto/tools/validar_movimiento.py'
```

El evaluador comprueba el protocolo y los SHA-256 congelados. Genera JSON, CSV y mapas de diagnóstico en Pruebas/Fase E. `--no-maps` permite repetir los archivos numéricos sin reescribir las figuras. No hay acceso de red al evaluar.

Para reconstruir la adquisición con un presupuesto nuevamente autorizado, usar h5py 3.16.0 verificado en el directorio auxiliar de E, incluirlo en PYTHONPATH junto con OpenCV y ejecutar Proyecto/tools/adquirir_validacion.py. El lector comprueba identidad ETag, rangos HTTP 206, equivalencia con el NetCDF de control y límites de transferencia. Mantener el registro de la adquisición original y utilizar una copia de trabajo del conjunto si se pretende reconstruirlo. El comando se detiene si ya existe el registro Descargas.jsonl, para evitar repetir gastos de red inadvertidamente.

La [política actual](politica-estimaciones.json) permite consultar únicamente el ensayo archivado en loopback cuando se habilita el laboratorio. El visor principal sigue mostrando las observaciones, con el manifiesto separado.
