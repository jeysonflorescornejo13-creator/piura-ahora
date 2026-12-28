# Piura Ahora en GitHub Pages

Visor satelital de las ocho provincias de Piura. Identifica observaciones y huecos, muestra la hora de Perú y avisa cuando una captura queda antigua. Fuente NOAA GOES‑19 C13 reproyectada, recortada y atribuida. Incluye una capa cartográfica OpenStreetMap y un módulo separado de movimiento experimental de nubes.

[Abrir el visor publicado](https://jeysonflorescornejo13-creator.github.io/piura-ahora/)

## Primera publicación

1. Usa GitHub Free en un repositorio público que contenga las fuentes de esta edición. La carpeta .github/workflows debe quedar en la rama predeterminada.
2. En el repositorio, abre Settings → Pages → Build and deployment → Source y elige GitHub Actions.
3. En Actions → Piura Ahora → Run workflow, elige la rama predeterminada. Al finalizar el paso Deploy, el entorno github-pages muestra la URL HTTPS para visitantes. El flujo usa el token temporal de GitHub y no necesita secretos.
4. Comprueba en vista móvil que la portada abre sin iniciar sesión, que la animación avanza y que una captura posterior se incorpora sin recargar. Compara observed_at en observaciones/manifest.json y el identificador de ejecución del trabajo de GitHub. La laptop puede estar apagada.

## Operación

- Cloudflare Workers está previsto como disparador principal cada diez minutos (minutos 03, 13, 23, 33, 43 y 53 UTC). GitHub mantiene una consulta por hora como respaldo, al minuto 48. NOAA tiene su propia cadencia. El tope del recorte es de 16 MB más el catálogo por ejecución.
- Las corridas automáticas comparan la hora de la captura más reciente con la última publicada. Si no hay una captura posterior, omiten la compilación y el despliegue. Los cambios de código y la publicación manual conservan su operación habitual. Si falla la fuente, se conserva el sitio anterior. Cada pestaña visible comprueba novedades cada minuto.
- El mapa combina la imagen GOES con una capa de calles OSM que se puede ocultar con «Calles». Las teselas se solicitan solo para la vista que abre la persona y quedan en la caché del navegador; no se precargan áreas. © OpenStreetMap contributors. El servicio comunitario es gratuito, de mejor esfuerzo y puede cambiar o limitar acceso; si falla, el visor conserva las fronteras y etiquetas de Piura. Revisa la [política de teselas OSM](https://operations.osmfoundation.org/policies/tiles/).
- «Movimiento de nubes · experimental» abre `laboratorio.html`. El workflow guarda hasta seis recortes UTM calibrados en su caché, calcula solo con tres capturas recientes y publica una capa aparte. Si no hay soporte suficiente o la captura supera 20 minutos, publica un estado suspendido sin ráster estimado. No es un pronóstico validado y no calcula lluvia superficial. El módulo nunca se mezcla con las observaciones GOES.
- OpenCV Headless se instala solo dentro del runner gratuito de GitHub Actions. El paquete se fija en `requirements-motion.txt` y entra en la caché de `setup-python`; no hace falta instalarlo en la laptop.
- En Actions → Piura Ahora, las ejecuciones llamadas «Piura Ahora · cloudflare» vienen del disparador externo. El resumen indica la hora de captura, si es nueva y si se publicó. La hora de comprobación que recibe el visor corresponde al manifiesto publicado.
- En Android, abre el menú del navegador y usa Instalar aplicación o Añadir a pantalla de inicio, si aparece. En iOS, abre en Safari y busca Compartir → Añadir a pantalla de inicio. La app requiere conexión para capturas nuevas.
- Para corregir un despliegue, reejecuta el flujo desde la rama predeterminada tras corregir el código. Si la fuente está interrumpida, deja visible la fecha de la última captura. No copies archivos NetCDF, claves ni datos de contacto al repositorio público.

[Programación de GitHub Actions](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) · [Límites de GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits) · [Datos abiertos NOAA GOES](https://registry.opendata.aws/noaa-goes/)


## Configurar el disparador externo

1. En GitHub → Settings de tu cuenta → Developer settings → Personal access tokens → Fine-grained tokens, crea un token con vencimiento, limitado a este repositorio y con el permiso de repositorio **Actions → Read and write**. Metadata viene incluido.
2. En el plan gratuito de Cloudflare Workers, crea `piura-ahora-scheduler` con el código de `deploy/cloudflare/worker.mjs`. La configuración para desplegar con Wrangler está en `deploy/cloudflare/wrangler.toml`. Desactiva el subdominio workers.dev y las URL de vista previa, y conserva el disparo programado.
3. En el Worker → Settings → Variables and Secrets, añade `GITHUB_ACTIONS_TOKEN` como **Secret**. Pega el token exclusivamente ahí. Antes de que expire, reemplázalo con otro de los mismos permisos y revoca el anterior.
4. En Settings → Triggers, verifica el horario `3,13,23,33,43,53 * * * *` en UTC. Puede tardar hasta 15 minutos en activarse.
5. Para verificar, observa corridas consecutivas «Piura Ahora · cloudflare» en Actions sin dispararlas manualmente. Comprueba que publica dos capturas reales con horas distintas y que una corrida con la misma hora de captura omite Deploy. Deja abierto el visor y comprueba que pasa a la captura más reciente sin recargar.

[Permisos para workflow_dispatch](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event) · [Secretos de Workers](https://developers.cloudflare.com/workers/configuration/secrets/) · [Programación de Workers](https://developers.cloudflare.com/workers/configuration/cron-triggers/)

## Avisos oficiales de Piura

La aplicación solicita `avisos.json` al mismo sitio. El flujo lo genera con `python tools/actualizar_avisos.py --output dist-public/avisos.json` en los despliegues de Pages. SENAMHI puede devolver datos incompletos, quedarse sin conexión o bloquear solicitudes desde servicios externos. Cualquiera de esos casos deja los enlaces oficiales disponibles. El flujo satelital conserva su cadencia y sus reglas de publicación.

Para revisar localmente, ejecuta `python tools/actualizar_avisos.py` y `npm run dev` desde el proyecto. Abre la sección Lluvia y avisos. El lector meteorológico usa Shapely, instalado con `python -m pip install -r requirements-avisos.txt` dentro del entorno del proyecto. Los avisos de quebradas se filtran por departamento y se cruzan con la fecha del boletín para mostrar el horario en Perú. Si el horario coincide con un aviso de 24 horas, el fin se calcula sumando esa duración oficial.

[Geoservicios de SENAMHI](https://idesep.senamhi.gob.pe/portalidesep/idesep_componente_catalogo_geoservicios_wfs.jsp) · [Boletín de quebradas](https://www.senamhi.gob.pe/servicios/?p=aviso-activacion-quebrada)
