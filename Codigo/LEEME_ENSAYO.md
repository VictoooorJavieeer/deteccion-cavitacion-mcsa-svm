# Ensayo supervisado del Delta VFD-EL

Actualización del aviso de carga. El ESP32 calcula un promedio móvil de RMS
de bloques válidos en cinco segundos. Requiere al menos 4,5 segundos de cobertura
y 15 bloques. Avisa si la diferencia absoluta respecto de la referencia alcanza
5 % durante dos segundos y vuelve a normal al bajar a 3 %. Descarta los bloques
con tiempo irregular; una interrupción de más de un segundo entre bloques
válidos reinicia esa ventana. La señal débil, saturación, aprendizaje o reinicio
invalidan el aviso acumulado. El LED rojo fijo y el mensaje automático del panel
usan el estado que devuelve este firmware. El panel debe reabrirse después de
cargar. La telemetría puede demorar la actualización de pantalla.

El criterio se evalúa como aviso exploratorio de cambio de carga. El operador
decide el ajuste de frecuencia y el paro de J4 continúa bajo mando manual.

Esta carpeta contiene el firmware y el panel de ensayo. Usa los archivos de esta carpeta para cargar y abrir el panel. Para volver a la versión de medición, carga el firmware de `tiempo_real_sct`.

1. Con J4 separado del variador, carga el firmware de esta carpeta y reinicia la PCB. J4 arranca abierto.
2. Apaga la PCB para retirar el puente. Conecta la carga de prueba aislada a J4 y enciende la PCB con su fuente. Abre el panel y pulsa **Iniciar tiempo real**. Con la PCB ya arrancada, mantén BOOT durante dos segundos, sin tocar RESET. Verifica que se enciende el LED externo. Pulsa **Paro de ensayo J4 por Wi-Fi** y verifica que se apaga. Repite activando J4 y desconectando temporalmente el Wi-Fi. El firmware abre J4 tras 1,5 s sin recibir confirmaciones del enlace. Al reconectar debe permanecer abierto hasta una nueva pulsación física. Comprueba también el arranque con J4 abierto tras reiniciar. El panel informa el estado lógico del GPIO.
3. Para probar con el Delta, el encargado debe confirmar el modo NPN, la asignación de MI1 como marcha/paro mantenido, el cableado existente y que J4 puede accionar la entrada. El paro de emergencia del banco debe seguir independiente. La prueba con motor requiere la aprobación del encargado tras comprobar la respuesta del LED a la orden, a la pérdida de Wi-Fi y al reinicio.
4. En el panel de esta carpeta, inicia una captura. El botón **Registrar recomendación de reducir velocidad (ensayo manual)** deja un evento en el CSV de mando asociado. El operador cambia la frecuencia desde el Delta dentro del rango aprobado para el banco.

El panel registra una recomendación manual identificada como ensayo. La detección SVM y el mando automático quedan pendientes de datos etiquetados y validación independiente.
