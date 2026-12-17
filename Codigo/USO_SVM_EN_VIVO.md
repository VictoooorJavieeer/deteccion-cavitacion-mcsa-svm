# Observación experimental SVM V4

Reabrir ABRIR_PANEL.cmd. No necesita cargar firmware. El programa usa la V4 congelada y verifica su SHA256 contra evaluacion_svm_v4.json.

Tras iniciar captura y arrancar la bomba en el montaje supervisado habitual, esperar normalidad estable confirmada y pulsar Normal confirmado. Mantener ese primer tramo al menos 9 s, preferentemente 20 s. La referencia usa cinco segundos desde dos segundos después de la marca; espera dos segundos adicionales antes de aceptarla. Si la normalidad se termina antes, cancela la calibración. Después de aceptada no se reajusta con etiquetas posteriores.

La barra SVM muestra Normal según SVM, Posible cavitación según SVM o Lecturas insuficientes. Los intervalos de un segundo requieren al menos cuatro subventanas válidas de 512 muestras, extensión de 0,5 s y separación máxima 0,3 s. Cada subventana usa las ocho características de corriente normalizadas por la referencia y el modelo congelado. La decisión es mayoría de subventanas (fracción positiva ≥ 0,5). No rellena huecos. La fase de subventanas queda anclada en la primera referencia; no se reinicia usando las etiquetas de cavitación.

Las etiquetas humanas y las predicciones se guardan por separado. Terminar tramo antes de mover válvulas evita etiquetar automáticamente una transición como normal. El SVM observa también esos periodos, sin asignarles condición real. No usa las etiquetas posteriores para aprender o forzar la respuesta.

El archivo asociado termina en _svm_v4_live.csv. Registra hora PC, tiempo CSV, estado, fracción positiva, cantidad de subventanas y SHA256. La referencia se registra en ese mismo CSV cuando queda lista. Al terminar la captura, el Excel incorpora los registros cerrados en SVM en vivo observado.

Recepción y clasificación corren en hilos separados con cola acotada. Si el observador se atrasa, registra su estado; el panel no muestra una clasificación antigua como actual. Los descartes de su cola se contabilizan aparte de los bloques perdidos por la placa. Si no carga el modelo o falla el observador, la adquisición continúa y muestra SVM no disponible. Los metadatos guardan cierre, hash y estado del observador.

El observador no entrena modelos ni ajusta el variador. Con firmware ADC-20261130-LED-SVM-1, el receptor comunica su salida a los LED mediante comandos específicos. J4 sigue manual. Con firmware anterior los LED siguen el indicador RMS. Véase USO_LED_SVM.md. Aprender referencia mantiene su cálculo RMS independiente; no reemplaza la referencia inicial del SVM.

Verificado con replay por bloques de capturas reales, referencia idéntica a offline, abstención ante índices inválidos, pruebas de interfaz sin hardware y cierre de CSV. Pendiente de comprobación con la placa conectada en tiempo real. Las pruebas previas son preliminares y no validan control automático ni seguridad.
