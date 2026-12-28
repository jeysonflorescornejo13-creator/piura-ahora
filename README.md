# Piura Ahora · Visor meteorológico

Visor regional de las ocho provincias de Piura. Con el archivo local preparado, muestra capturas reales de GOES‑19 con hora y edad. El modo demo sigue disponible para practicar. El acceso a radar y avisos dirige al portal oficial de SENAMHI.

El [manual operativo](PUBLICACION.md) cubre el compilado estático, la descarga de archivo y el actualizador regional.

## Abrir y probar

Desde esta carpeta, con Node.js 22.12 o posterior:

```powershell
npm.cmd ci
npm.cmd run dev
```

Abrir la dirección local que muestra Vite. Para verificar el compilado y lanzar la prueba automatizada:

```powershell
npm.cmd run build
npm.cmd run test:ui
```

La prueba usa Edge o Chrome ya instalado. En otra plataforma o ubicación, establecer la variable PIURA_BROWSER con la ruta del ejecutable Chromium. No se descargan navegadores. La prueba guarda capturas en Pruebas/Fase B y abre el servidor solo en 127.0.0.1 mientras dura la ejecución. Para revisar manualmente el compilado, usar npm.cmd run preview.

## Cartografía y continuidad

- public/mapa-piura.geojson incluye costa, tierra, ríos, lagos y las ocho provincias. La aplicación lo sirve estáticamente y no carga teselas externas.
- tools/recortar_mapa.py permite regenerar el recorte. Los originales, versiones, créditos, hashes y comandos de regeneración están documentados en [Cartografía fase B](../Referencias/04%20Cartografía%20fase%20B.md). Las licencias de la base y de Leaflet se copian al compilado.
- src/demo.ts contiene la secuencia ilustrativa. src/map.ts implementa la vista cartográfica. src/main.ts controla selección, tiempo y estado. La preferencia guardada es el identificador de zona del selector en almacenamiento local.
- [Preparar, verificar y actualizar observaciones reales](OBSERVACIONES.md) · [Contrato de datos GOES](CONTRATO-GOES.md).
- [Laboratorio archivado](ESTIMACION-LOCAL.md) · [Rejilla y controles de movimiento](REJILLA-MOVIMIENTO.md).
- [Protocolo independiente](PROTOCOLO-VALIDACION.md) · [Repetición de la evaluación](VALIDACION-LOCAL.md). La política vigente mantiene el visor en observaciones.
