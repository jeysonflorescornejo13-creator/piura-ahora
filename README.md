# Piura Ahora en GitHub Pages

Visor satelital de las ocho provincias de Piura. Identifica observaciones y huecos, muestra la hora de Perú y avisa cuando una captura queda antigua. Fuente NOAA GOES‑19 C13 reproyectada, recortada y atribuida.

[Abrir el visor publicado](https://jeysonflorescornejo13-creator.github.io/piura-ahora/)

## Primera publicación

1. Usa GitHub Free en un repositorio público que contenga las fuentes de esta edición. La carpeta .github/workflows debe quedar en la rama predeterminada.
2. En el repositorio, abre Settings → Pages → Build and deployment → Source y elige GitHub Actions.
3. En Actions → Piura Ahora → Run workflow, elige la rama predeterminada. Al finalizar el paso Deploy, el entorno github-pages muestra la URL HTTPS para visitantes. El flujo usa el token temporal de GitHub y no necesita secretos.
4. Comprueba en vista móvil que la portada abre sin iniciar sesión, que la animación avanza y que una captura posterior se incorpora sin recargar. Compara observed_at en observaciones/manifest.json y el identificador de ejecución del trabajo de GitHub. La laptop puede estar apagada.

## Operación

- El flujo intenta consultar NOAA cada cinco minutos, con un desfase de dos minutos respecto al reloj UTC. NOAA puede publicar a una cadencia distinta. El resumen de cada ejecución muestra la hora de captura y si llegó una imagen nueva. Tiene un tope de 16 MB en bloques por ejecución, más el catálogo. GitHub puede retrasar u omitir corridas. Si detecta cambios o se cumplen 20 minutos desde la revisión publicada, vuelve a desplegar el sitio. Si falla sin imágenes verificadas, permanece el despliegue anterior. Cada pestaña visible comprueba novedades cada minuto.
- En Actions → Piura Ahora puedes ver ejecución, volumen, estado de NOAA y errores, o disparar un ciclo manual. Si GitHub pausa la programación tras 60 días sin actividad, vuelve a habilitarla en Actions. No configures runners de pago ni facturación para usar esta ruta.
- En Android, abre el menú del navegador y usa Instalar aplicación o Añadir a pantalla de inicio, si aparece. En iOS, abre en Safari y busca Compartir → Añadir a pantalla de inicio. La app requiere conexión para capturas nuevas.
- Para corregir un despliegue, reejecuta el flujo desde la rama predeterminada tras corregir el código. Si la fuente está interrumpida, deja visible la fecha de la última captura. No copies archivos NetCDF, claves ni datos de contacto al repositorio público.

[Programación de GitHub Actions](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) · [Límites de GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits) · [Datos abiertos NOAA GOES](https://registry.opendata.aws/noaa-goes/)
