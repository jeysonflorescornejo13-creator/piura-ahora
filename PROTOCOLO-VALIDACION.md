# Protocolo previo de validación independiente · fase E

Se fija este protocolo antes de inspeccionar campos de verificación o comparar resultados. El motor, las máscaras y la rejilla quedan congelados en el commit 0ac9918. Los SHA-256 exactos y los parámetros ejecutables están en [protocolo-e.json](protocolo-e.json). El 26 de diciembre de 2026 usado en A–D queda excluido de la evaluación independiente. Sirve solo para probar equivalencia de lectores, integridad y detección de fallos.

## Selección y horizonte

- Diez ventanas preseleccionadas, separadas por al menos dos semanas, con fechas, horarios UTC y motivos fijados en el JSON. Nueve ventanas recorren meses y horas distintos por calendario. La décima está anclada a un periodo diario de precipitación documentada en Piura. La noticia de precipitación diaria no clasifica cada píxel ni cada instante. No se reemplazan ventanas después de medir el rendimiento. Se informa cada ausencia y exclusión. [COEN/INDECI, 2/12/2026](https://portal.indeci.gob.pe/wp-content/uploads/2026/12/BOLET%C3%8DN-INFORMATIVO-MONITOREO-DE-PELIGROS-Y-PERSPECTIVAS-N%C2%B0336-del-02-12-2026.pdf#page=5)
- Cada ventana requiere tres archivos de entrada nominales −20, −10 y 0 min, más seis objetivos +10/+20/+30/+40/+50/+60 min. Las etiquetas son slots de inicio UTC. Se toma el punto medio real de cada escena y se admite un desajuste máximo de 45 s respecto del horizonte. Un objetivo faltante sigue faltante.
- Las entradas se separan explícitamente de los objetivos. Se fija la emisión en el máximo de LastModified S3 de las tres entradas más 120 s como supuesto de adquisición y procesamiento. El cálculo usa solo las entradas y valida los horarios y DQF de fase D. No se reconoce como utilizable un horizonte ya vencido al emitir. Se reporta por separado el margen simulado entre emisión y validación. La latencia de un servicio continuo exige medición real.
- Rejilla y núcleo UTM de D, con 2 km por celda. Estratos oeste/este definidos por el corte UTM E = 600.000 m como referencias espaciales, sin atribuir elevación a cada píxel. Las ventanas de meses secos son candidatas a baja nubosidad. La condición observada se clasifica a partir de la fracción fría y la variación espacial del propio IR. La categoría «nubes sin lluvia» exige medición independiente de precipitación en lugar e intervalo compatibles.

## Comparación

- Tres métodos congelados, persistencia, traslación global por correlación de fase y flujo denso con advección de fase D. No se sustituye una traslación inválida por persistencia. Si falla alguno, se registra la falla y no se inventa una comparación. Por fecha/horizonte se calcula cobertura propia de cada método respecto de la observación válida y cobertura común respecto de todo el núcleo. La comparación pareada usa la intersección de los cuatro campos, solo cuando cobertura común ≥60 %. Las exclusiones siguen contando para evaluar disponibilidad.
- Métrica primaria MAE de temperatura de brillo en K. Secundarias RMSE en K, correlación espacial de Pearson y distancia entre centroides en km para el subconjunto de píxeles con CMI ≤243,15 K, cuando ambos subconjuntos reúnen al menos 20 píxeles. Se calcula además CSI e índice de destreza de fracciones FSS de la máscara fría en ventanas de 3×3 y 9×9 píxeles (6 y 18 km). Se exige 80 % de soporte común por ventana. Los denominadores nulos se conservan sin resultado. Las máscaras frías representan un rasgo IR. [NCAR MET, métricas de vecindad](https://met.readthedocs.io/en/latest/Users_Guide/appendixC.html)
- Se conservan métricas por fecha, horizonte y estrato, con igual peso por día en la síntesis. Se analiza cambio de fracción fría entre captura base y objetivo solo después de generar estimaciones. Bootstrap pareado por día, 20.000 muestras, semilla fija, límite superior unilateral con α familiar 0,05 repartido entre 12 comparaciones (seis horizontes y dos referencias). La inferencia es diagnóstica con el tamaño inicial.

## Criterios por horizonte

Todos los criterios son necesarios para recomendar pasar un horizonte a revisión técnica.

1. Diez fechas comparables, cobertura común mediana ≥75 % y umbral común individual de 60 %.
2. Reducción media de MAE ≥5 % frente a cada referencia, al menos siete fechas con menor MAE frente a cada una y límite superior del bootstrap de la diferencia <0 K frente a ambas.
3. Ninguna fecha con degradación de MAE >2 K frente a persistencia. En cada estrato, al menos ocho fechas con 512 píxeles comunes en el estrato y MAE medio del flujo dentro de 0,5 K del mejor baseline.
4. FSS a 18 km con al menos tres fechas comparables y media del flujo dentro de 0,02 del mejor baseline.
5. Cualquier horizonte que supere la parte cuantitativa requiere revisión humana independiente antes de un piloto. El resultado de esta fase permanece en evaluación local.

Fuentes de datos y método de adquisición: [NOAA NODD en AWS](https://registry.opendata.aws/noaa-goes/) y [rejilla ABI NOAA STAR](https://www.star.nesdis.noaa.gov/atmospheric-composition-training/satellite_data_goes_imager_projection.php).
