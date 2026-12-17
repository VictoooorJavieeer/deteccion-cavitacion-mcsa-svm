# Firmware ADC-20261125-1

El ADC mantiene MCP3202 single-ended, 4000 pares/s, SPI a 800 kHz, canales CH0/CH1 y protocolo CVL1 de 16 bytes por muestra.

Cambios: estado publicado por la tarea ADC en una cola de un elemento cada 256 pares. La red consulta esa copia sin tomar el mutex del muestreo. Tanto el formateo JSON como el ACK TCP de inicio quedan fuera del mutex del ADC. Se conserva la numeración por tiempo real: los huecos se registran, no se rellenan.

Mandos: GPIO0/BOOT requiere liberación previa y pulsación de 2 s con captura y enlace activos. J4 arranca apagado y se desactiva si falta el pulso del PC durante 1,5 s. Se conserva PARAR, paro Wi-Fi, LEDs GPIO25/26 y salida GPIO32. SVM V1/V2 siguen offline.

La consola de arranque muestra `#FIRMWARE: ADC-20261125-1`. La telemetría UDP conserva sus campos e incorpora `firmware` y `saltos_adc_arranque`; este contador acumula saltos desde el arranque de adquisición autónoma, no solamente durante la captura del PC.

Antes de cargar: detener la bomba, cerrar monitor serie y panel, y usar el montaje de programación verificado previamente. `CARGAR_MUESTREO.cmd` compila primero y luego llama al cargador existente sin stub a 115200 baudios, COM11. No cambia credenciales Wi-Fi.

Después de cargar: BOOT suelto y RESET; comprobar la versión en consola. Retirar el puente USB para las pruebas del banco, como en el montaje existente. Realizar primero una captura normal a 60 Hz, sin cavitación, y guardar. Comparar intervalos, índices faltantes y bloques perdidos con los CSV previos. La compilación por sí sola no demuestra que desaparezcan los saltos: se necesita esa captura física. La variación de corriente sigue siendo exploratoria y no diagnóstico validado.

Respaldo del código anterior: `Respaldo_muestreo_20261125/main_antes.cpp`. No representa una lectura del firmware instalado físicamente.
