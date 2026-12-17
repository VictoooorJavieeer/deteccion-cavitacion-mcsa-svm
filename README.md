# Monitoreo experimental de posible cavitación mediante MCSA y SVM

Proyecto desarrollado por **Víctor Godoy y Francisca Lagos**, de Ingeniería en Electrónica y Sistemas Inteligentes, INACAP.

El sistema analiza la corriente de una fase del motor de una bomba, extrae características de la señal y utiliza un clasificador SVM para generar avisos comprensibles para el operario. Conserva las mediciones, las predicciones y un historial de pruebas en Excel.

La motivación surgió de bajas de presión e interrupciones de agua observadas en un condominio. Esto orientó el estudio del monitoreo de bombas; no se confirmó que la cavitación fuera la causa de esos eventos.

## Qué contiene esta entrega

Esta carpeta reúne la versión final utilizada en la etapa experimental, los informes ES1–ES4, el diseño electrónico y mecánico, las fotografías del banco y los registros disponibles. Para ejecutar la versión final **se utiliza el modelo V4 ya entrenado**. No es necesario volver a entrenarlo ni cargar versiones anteriores del firmware.

Los archivos con nombres como `entrenar_svm_v3.py` también contienen funciones de características y normalización que importa el programa final. No deben eliminarse solamente por su nombre.

**Alcance:** los avisos identifican condiciones compatibles con los patrones estudiados. La anticipación respecto de una referencia hidráulica independiente todavía no está cuantificada. El SVM no cambia automáticamente la frecuencia ni ordena detener la bomba; el mando permanece bajo decisión del operario. Los datos insuficientes no se consideran funcionamiento normal confirmado.

## Accesos principales

- [Manual de replicación](Manual_replicacion.docx).
- [Informe final ES4](Informes/ES4_Cavitacion_SVM_Lagos_Godoy..pdf).
- [Panel utilizado en la etapa final](Codigo/scripts/panel_tiempo_real.py).
- [Firmware del ESP32](Codigo/src/main.cpp).
- [Clasificación SVM en vivo](Codigo/scripts/svm_en_vivo.py).
- [Generación del historial de Excel](Codigo/scripts/excel_automatico.py).
- [Modelo final y evaluación](Codigo/Validacion_10_pruebas/).
- [Mediciones originales de las pruebas (descarga en Releases)](https://github.com/VictoooorJavieeer/deteccion-cavitacion-mcsa-svm/releases/tag/datos-experimentales-v1.0).
- [Reproducir el entrenamiento V4](Codigo/REPRODUCIR_ENTRENAMIENTO.md).
- [Proyecto de PCB en Proteus](Proteus/DETECCION_CAVITACION_MCSA_SVM.pdsprj).
- [Archivos CADCAM de la PCB](Proteus/DETECCION_CAVITACION_MCSA_SVM%20-%20CADCAM/).
- [Esquema de conexión al banco](Plano%20QElectroTech/Esquema_Cavitacion_PCB_Banco.qet).
- [Diseño mecánico y archivos de impresión](3D/).

## Organización de las carpetas

```text
GitHub/
├── README.md
├── REVISION_ENTREGA.md
├── .gitignore
├── Manual_replicacion.docx
├── Informes/                         # Informes ES1, ES2, ES3 y ES4
├── Proteus/                          # PCB, esquemas y recursos del diseño
├── Plano QElectroTech/               # Conexionado del prototipo y el banco
├── 3D/                              # Carcasa, tapa, clip DIN y botones
├── Fotos banco de pruebas utilizado/
└── Codigo/
    ├── platformio.ini
    ├── requirements.txt             # Dependencias completas para esta entrega
    ├── preparar_datos.py            # Prepara una captura archivada para revisión
    ├── src/
    │   ├── main.cpp
    │   └── wifi_config.example.h    # Plantilla sin credenciales reales
    ├── scripts/                     # Panel, adquisición, SVM y exportación
    ├── Validacion_10_pruebas/        # Modelos V3/V4, intermedios y evaluaciones
    ├── Datos y mediciones de prueba/ # Archivos experimentales conservados
    └── Historial de bomba/          # Libros de resultados y mantenimiento
```

`Codigo/Registros_Protoboard/` es la carpeta de trabajo que utilizan los programas. Se crea al preparar datos o comenzar nuevas capturas y se excluye de Git para evitar duplicar los registros publicados. No confundirla con la carpeta que conserva las mediciones originales.

## Mediciones originales de las pruebas

Los 559 archivos originales (442 CSV y 117 JSON) se distribuyen en un ZIP desde [GitHub Releases](https://github.com/VictoooorJavieeer/deteccion-cavitacion-mcsa-svm/releases/tag/datos-experimentales-v1.0), debido a su tamaño. La entrega incluye un inventario SHA-256 para comprobar su integridad. Los modelos y sus evaluaciones permanecen en `Codigo/Validacion_10_pruebas/`.

Descargar `Mediciones_originales_Cavitacion.zip` y extraerlo dentro de `Codigo`, de modo que los registros queden en `Codigo/Datos y mediciones de prueba/`. Después, utilizar `preparar_datos.py` según las instrucciones de este README. Si el repositorio es privado, la descarga requiere una cuenta con acceso autorizado.

## Banco y arquitectura

| Elemento | Implementación documentada |
| --- | --- |
| Conjunto motor-bomba | Pedrollo PK60, bomba de impulsor periférico y motor trifásico |
| Variador | Delta VFD004EL21A |
| Sensor | SCT-013-005, 5 A / 1 V, sobre una sola fase |
| Acondicionamiento | MCP6002 y polarización próxima a 1,65 V |
| Convertidor | MCP3202 de 12 bits; CH0 para señal y CH1 para VBIAS |
| Adquisición | ESP32; lectura secuencial de ambos canales |
| Frecuencia nominal | 4.000 pares de lecturas/s; 250 µs entre pares |
| Visualización espectral | Ventanas de 2.048 muestras; FFT y PSD |
| Clasificación | SVM RBF en el computador; subventanas de 512 muestras |
| Aviso por segundo | Al menos 4 subventanas válidas, cobertura ≥ 0,5 s y separación ≤ 0,3 s; fracción positiva ≥ 0,5 |
| Registro | CSV, JSON y libros de Excel |

Mientras no se aplique una calibración documentada, la señal y el RMS se expresan en **cuentas ADC**. La PSD se expresa en cuentas ADC²/Hz. La fracción de predicciones positivas corresponde a una votación, no a una probabilidad calibrada de cavitación.

## Instalación del software en Windows

Se utilizó Python 3.12 de 64 bits. Desde PowerShell, ubicarse dentro de `Codigo` y ejecutar:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

No hace falta activar el entorno. Usar el mismo ejecutable `.venv\Scripts\python.exe` para los pasos siguientes. El archivo `requirements.txt` reúne las dependencias del panel, SVM y Excel; `scripts/requirements.txt` es la lista original y no incluye todas esas funciones.

Las versiones fijadas se basan en el entorno y las versiones registradas para el proyecto. No se ha validado una instalación nueva en otro computador. El modelo serializado depende de su entorno de software; conservar su evaluación y comprobar su hash antes de utilizarlo.

Los archivos `.cmd` existentes conservan rutas al Python del computador original. Para otra instalación, usar los comandos de este README; no es necesario modificar el código del panel.

## Revisar una captura archivada sin conectar el banco

Este recorrido comprueba las predicciones y etiquetas que ya se guardaron. No vuelve a medir la bomba ni reentrena el SVM.

Desde `Codigo`:

```powershell
.\.venv\Scripts\python.exe preparar_datos.py
.\.venv\Scripts\python.exe scripts\revisar_svm_live.py adc_continuo_20261130_111308_163598
```

El primer comando copia únicamente los cuatro archivos de la captura de ejemplo desde `Datos y mediciones de prueba` hacia `Registros_Protoboard`. Conserva los originales y no reemplaza un archivo de trabajo diferente que ya exista.

El segundo revisa metadatos, etiquetas y predicciones, y actualiza `Validacion_10_pruebas/evaluacion_svm_en_vivo.json` en la copia de trabajo. Es conveniente conservar intacta una copia de la entrega antes de recalcular resultados.

Para preparar todas las mediciones disponibles, con espacio suficiente en disco:

```powershell
.\.venv\Scripts\python.exe preparar_datos.py --todos
```

### Resultado de referencia

La captura del 30/11/2026 a las 11:13, con exclusión de 2 s en los bordes de las etiquetas, contiene **47 intervalos evaluables de un segundo**:

| Conteo | Resultado |
| --- | ---: |
| Verdaderos negativos (VN) | 30 |
| Falsos positivos (FP) | 0 |
| Falsos negativos (FN) | 2 |
| Verdaderos positivos (VP) | 15 |
| Exactitud | 95,7 % |
| Sensibilidad | 88,2 % |
| F1 | 93,8 % |

Estos valores corresponden a esa captura y a sus etiquetas. Los períodos sin etiqueta comparable o con lecturas insuficientes se informan por separado. No representan el cumplimiento porcentual del objetivo general ni una fiabilidad garantizada para otras bombas.

El desarrollo retrospectivo seleccionado del V4 obtuvo 52 VN, 4 FP, 1 FN y 27 VP: 94,0 % de exactitud en 84 intervalos. Es una etapa distinta de la captura anterior; sus resultados no se deben mezclar.

## Modelo final

El programa espera encontrar juntos:

```text
Codigo/Validacion_10_pruebas/svm_v4_offline.joblib
Codigo/Validacion_10_pruebas/evaluacion_svm_v4.json
```

Huella SHA-256 del modelo conservado:

```text
b6319d4b277a3d4b1edf5c47b1dde70f687d1fc6764884e10fb625183e43d918
```

El observador comprueba esta huella frente a `modelo_v4_sha256` en la evaluación. Preparar una referencia normal durante la captura **no reentrena el modelo**.

Se incluyen los archivos intermedios V3 necesarios para reproducir el entrenamiento V4. La reproducción comprobada obtuvo el mismo modelo y la misma evaluación originales. Seguir [Reproducir el entrenamiento](Codigo/REPRODUCIR_ENTRENAMIENTO.md) para trabajar sobre una copia. Esta reproducción parte de las características V3 archivadas; no reconstruye todas las etapas históricas desde la señal cruda.

## Cargar el firmware en el ESP32

Usar PlatformIO con la configuración incluida en `Codigo/platformio.ini`. La plataforma del proyecto está fijada en `espressif32@7.1.3`.

1. Copiar `src/wifi_config.example.h` como `src/wifi_config.h` y completar los datos de la red local de 2,4 GHz. Este último archivo es privado y está excluido de Git.
2. Revisar el puerto de carga en `platformio.ini`. `COM11` corresponde al equipo original, no a todos los computadores.
3. Comprobar el adaptador USB-UART de lógica 3,3 V y la conexión del prototipo de acuerdo con el manual.
4. Entrar manualmente en programación mediante BOOT y RESET, según el procedimiento del módulo.
5. Desde `Codigo`, con PlatformIO disponible, compilar y cargar:

```powershell
pio run
pio run --target upload
```

La versión del firmware identifica la adquisición y la vinculación de los indicadores. El clasificador SVM sigue ejecutándose en el computador.

## Ejecutar el panel y guardar un ensayo

Desde `Codigo`:

```powershell
.\.venv\Scripts\python.exe scripts\panel_tiempo_real.py
```

`panel_principal.py` es una base importada por el panel final; para este recorrido se utiliza `panel_tiempo_real.py`.

Seguir el [manual](Manual_replicacion.docx) para las verificaciones eléctricas y del banco. Colocar computador y ESP32 en la misma red y buscar la placa desde el panel. Los servicios del proyecto son TCP 3333 para datos, UDP 3334 para descubrimiento y UDP 3335 para telemetría.

El responsable confirma las condiciones iniciales del banco. Durante el inicio se prepara la referencia del SVM; el programa no confirma por sí mismo que la bomba esté hidráulicamente normal. Las etiquetas humanas y las predicciones se guardan por separado.

Las pruebas documentadas incluyeron cierres parciales de una válvula **antes de la bomba, en aspiración**, durante aproximadamente 10–15 s. Ese antecedente no define un tiempo seguro universal ni un grado de cierre reproducible: la apertura histórica no se cuantificó. En una nueva prueba, el responsable debe establecer y registrar las posiciones, los límites y las condiciones permitidas. No cerrar totalmente la aspiración para reproducir un tiempo.

Al terminar, cerrar los tramos, detener la captura y esperar al guardado de CSV y JSON. No atribuir las interrupciones de adquisición al Wi-Fi sin ensayos específicos.

## Excel e indicadores

Los libros conservados pueden abrirse directamente en [Historial de bomba](Codigo/Historial%20de%20bomba/). Para regenerarlos con los registros de la copia de trabajo, cerrar primero Excel y ejecutar:

```powershell
.\.venv\Scripts\python.exe scripts\excel_automatico.py
```

El programa crea o actualiza `Validacion_10_pruebas/Registro_automatico_10_ensayos.xlsx` y copia el historial a `Historial de bomba/Funcionamiento de bomba.xlsx`.

| Indicación con fuente SVM confirmada | Interpretación |
| --- | --- |
| Verde fijo | Señal clasificada sin alerta según la referencia |
| Rojo fijo | Aviso de posible cavitación según el SVM |
| Rojo intermitente | Datos insuficientes o información sin actualizar |
| Ambos parpadeando | Preparación de referencia |
| Ambos apagados | Espera, falta de referencia/predicción o captura terminada |

La interpretación depende del firmware y de la fuente de los LED informada por telemetría. Un color aislado no confirma cavitación. El aviso pide revisar la bomba y evaluar la intervención manual del operario.

## Documentación y reproducción física

Los informes explican el diseño, los ensayos, las fórmulas y sus límites. Proteus contiene el proyecto electrónico, las imágenes de esquemas y una carpeta CADCAM con capas Gerber, taladros y netlist IPC; QElectroTech contiene el conexionado del banco. Antes de fabricar otra placa, confirmar que la exportación corresponde a la revisión que se desea reproducir. La carpeta `3D` reúne los archivos editables Fusion y las exportaciones STL.

La carcasa final documentada es V7. No mezclar automáticamente tapas y botones de distintas variantes; revisar el conjunto utilizado y el ajuste antes de imprimir. El manual advierte una discrepancia de identificación de pines en J5: comprobar el esquema y la continuidad con la placa desenergizada, no deducir la polaridad por la posición del conector.

El [manual de replicación](Manual_replicacion.docx) utiliza las rutas actuales de esta carpeta GitHub, incluidos los pasos para preparar las copias locales de los registros.

## Preparación para publicar en GitHub

- Usar GitHub Desktop o Git para que se respeten las exclusiones de `.gitignore`. Arrastrar carpetas al navegador no aplica esas exclusiones automáticamente.
- No publicar `wifi_config.h`, los binarios compilados de `.pio` ni credenciales reales. La plantilla de configuración sí forma parte de la entrega.
- Las mediciones originales suman aproximadamente 1,5 GiB. Hay archivos CSV mayores de 25 MiB; la carga desde el navegador está limitada a 25 MiB por archivo. Ninguno de los archivos revisados supera 100 MiB. [Límites oficiales de GitHub](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github).
- Definir con el profesor si el repositorio será público o privado y compartir después su enlace en el informe.
- Los commits deben registrar cambios y aportes reales de cada integrante. No reconstruir un historial ficticio de trabajos anteriores.

## Autoría

Víctor Godoy tuvo responsabilidad principal en PCB, soldadura y diagramas electrónicos. Francisca Lagos tuvo responsabilidad principal en el código y la impresión 3D. Ambos participaron en todas las etapas, las pruebas y la elaboración de los informes.

La carpeta no incorpora una licencia de código abierto elegida por los autores. La eventual licencia y la visibilidad del repositorio deben definirse antes de anunciar permisos de reutilización. Los programas comerciales y las bibliotecas conservan sus propias licencias.
