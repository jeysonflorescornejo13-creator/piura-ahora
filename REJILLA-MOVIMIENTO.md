# Rejilla y reglas de validez · fase D

Criterios para comprobar funcionamiento técnico del motor. La evaluación de precisión, el ajuste por evento y la decisión sobre uso público corresponden a la fase E.

| Decisión | Parámetro |
|---|---|
| Coordenadas de cálculo | WGS 84 / UTM 17S (EPSG:32717), 2.000 m por celda. El núcleo se obtiene de la envolvente regional de fase A proyectada en UTM, redondeada hacia afuera a múltiplos de 2.000 m. Las columnas crecen al este y las filas al sur. |
| Halo | 116 km por lado, exactamente 58 celdas. El tope técnico de 30 m/s recorre 108 km en 60 min. Los 8 km restantes dan margen al muestreo bilineal y a la integración. El halo no garantiza que haya información válida. |
| Entrada y tiempo | Últimas tres escenas GOES‑19 C13 contiguas, separadas 540 a 660 s. Se usa el intervalo real entre los puntos medios del barrido. Cada escena requiere al menos 95 % de píxeles válidos en el rectángulo núcleo. El CMI en K se lee del NetCDF y solo DQF 0 ingresa al cálculo. |
| Frescura | En modo local reciente, suspender si el punto medio más reciente tiene más de 20 min de edad, el barrido aún no termina o falta confirmación de adquisición local antes de emitir. Para el ensayo archivado se usa un reloj histórico explícito, posterior al fin de descarga de las tres entradas. La fecha de cálculo real se registra por separado. |
| Estimación del campo | Farnebäck bidireccional en dos pares, entrada normalizada de 180 a 320 K de forma fija y realce espacial fijo de detalle con gaussiana σ = 4 celdas, ponderada por la máscara. Las imputaciones internas del solver quedan excluidas por los controles de soporte. Pedir textura local de al menos 1 K de desviación típica en ventana 9×9, máscara DQF erosionada cuatro celdas, error ida-vuelta de hasta 1,5 px y velocidad de hasta 30 m/s. Comparar ambos pares tras llevar el anterior a las posiciones de la última captura y exigir discrepancia vectorial de hasta 8 m/s. Promediar con doble peso al par reciente. |
| Traslación global de control | Correlación de fase con ventana de Hann, control de respuesta mínimo 0,12 y mismo tope de velocidad. Persistencia y traslación se guardan exclusivamente para comparación offline. |
| Advección | Trazar hacia atrás con el campo fijo y un esquema del punto medio, en pasos máximos de 120 s. Si el trayecto pierde soporte o sale del dominio, mantener el resultado inválido. El muestreo bilineal exige soporte para todos los vecinos con peso efectivo. |
| Horizontes | +10, +20, +30, +40, +50 y +60 min desde la última captura. Un horizonte requiere 60 % de cobertura válida en el núcleo. Suprimir los horizontes vencidos al emitir y suspender la vista reciente al vencer la ventana de frescura. |
| Uso | Estimación experimental del desplazamiento del patrón infrarrojo. La cobertura es una fracción del área computable, no una probabilidad. El método no modela nacimiento o disipación de nubes ni precipitación superficial, y puede verse afectado por el paralaje y el cambio de altura. |

Los umbrales son parámetros técnicos provisionales de admisión para esta fase. No dependen de la medición de error contra capturas futuras. El color utiliza la escala IR de fase C. El lienzo del navegador se reamuestra a Web Mercator después del cálculo. La vista experimental usa un almacén y manifiesto separados de las observaciones.

[Descripción UTM 17S](https://epsg.io/32717) · [Farnebäck en OpenCV](https://docs.opencv.org/4.x/dc/d6b/group__video__track.html) · [Correlación de fase en OpenCV](https://docs.opencv.org/4.x/d7/df3/group__imgproc__motion.html).
