# LED de PCB según SVM; J4 manual

Requiere firmware `ADC-20261130-LED-SVM-1` y el panel actualizado del mismo proyecto. Cargador: `CARGAR_LED_SVM.cmd`. Compila y después espera una tecla antes de escribir; el primer SUCCESS solo confirma compilación. Usar el montaje de programación habitual, con bomba detenida y sin el panel ni el monitor serie abiertos.

Tras Carga completada, BOOT suelto y RESET en PCB. Retirar el puente de programación para las pruebas del banco, como en el montaje existente. Abrir ABRIR_PANEL.cmd, iniciar captura y verificar la versión FW. La barra debe confirmar LED PCB según SVM; la telemetría confirma qué fuente gobierna los LED.

- Ambos apagados: espera de referencia o predicción, o captura detenida.
- Ambos parpadean: calibración inicial de la referencia SVM.
- Verde fijo: normal según SVM.
- Rojo fijo: posible cavitación según SVM.
- Rojo intermitente: lecturas insuficientes, fallo/atraso del observador o pérdida de actualización de LED.

El panel habilita el modo LED SVM solo cuando la placa declara la versión compatible. Envía estados periódicamente; la PCB supervisa su vigencia (2,5 s) desde una tarea independiente del envío TCP. No debe mantener verde por una predicción antigua. La calidad del PC comprueba también la edad de muestras y del intervalo clasificado. No se convierten etiquetas humanas en órdenes LED: se usa exclusivamente la salida del observador congelado.

J4 sigue manual. No se modificó la función vigilarMando: BOOT, pulso de enlace y paro manual conservan su comportamiento. El enlace de PC continúa siendo necesario; perderlo mantiene el comportamiento previo de desactivar J4. Los comandos nuevos L/W/B/N/C/U solo seleccionan indicadores; no activan ni detienen J4. El modelo conserva las limitaciones y falsas alarmas registradas.

Con firmware anterior el panel conserva adquisición y observación, pero no confirma vinculación LED SVM. Aprender referencia sigue calculando la referencia RMS independiente y no reemplaza el primer tramo Normal confirmado para la V4.

Verificación antes del banco: compilación, comandos de PC con trama interna de prueba, rechazo de datos antiguos, compatibilidad con versión anterior y telemetría de fuente LED. Pendiente de comprobación física de colores, parpadeo y marcha/paro manual después de cargar.

Respaldo de fuentes anteriores: Respaldo_led_svm_20261130. Los respaldos no son una lectura de la flash física.
