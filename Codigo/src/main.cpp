
// GUÍA: este archivo lee la placa, envía los datos y maneja las luces y J4.
// El SVM se ejecuta en el computador; aquí se reciben sus resultados.

#include <Arduino.h>
#include <atomic>
#include <SPI.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/semphr.h>
#include <math.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include "wifi_config.h"

// 1. Conexión: permite que el computador reciba las lecturas por Wi-Fi.
WiFiServer servidorDatos(3333);
WiFiUDP descubrimiento;
WiFiClient clienteDatos;
std::atomic<bool> transmitiendo{false};
bool viaWifi = false;
bool errorEnvio = false;
bool redLista = false;
constexpr char VERSION_MUESTREO[] = "ADC-20261130-LED-SVM-1";

// 2. Pines: indican dónde están conectados el lector ADC y la salida J4.
constexpr uint8_t ADC_CS = 27;
constexpr uint8_t ADC_CLK = 18;
constexpr uint8_t ADC_MISO = 19;
constexpr uint8_t ADC_MOSI = 23;
constexpr uint8_t SALIDA_VFD = 32;
constexpr uint8_t BOTON_MARCHA = 0; // BOOT / SW2, usar solamente después del arranque.
static std::atomic<uint32_t> ultimoPulsoMando{0};
static std::atomic<bool> paroSolicitado{true};
static std::atomic<bool> j4Activo{false};

// 3. Marcha manual: BOOT permite activar J4; una orden de paro o perder el enlace lo desactiva.
// El SVM no decide la marcha ni el paro.
void vigilarMando(void*) {
    bool liberado=false;
    bool contando=false;
    uint32_t pulsadoDesde=0;
    for (;;) {
        const uint32_t ahora=millis();
        const uint32_t pulso=ultimoPulsoMando.load();
        const bool enlace=pulso!=0 && ahora-pulso<1500;
        const bool paro=paroSolicitado.exchange(false);
        const bool pulsado=digitalRead(BOTON_MARCHA)==LOW;
        if (paro || !enlace) {
            j4Activo=false;
            contando=false;
            liberado=false;
        }
        if (enlace && !paro) {
            if (!pulsado) { liberado=true; contando=false; }
            else if (liberado && !contando) { pulsadoDesde=ahora; contando=true; }
            else if (liberado && ahora-pulsadoDesde>=2000) {
                j4Activo=true;
                liberado=false;
                contando=false;
            }
        }
        digitalWrite(SALIDA_VFD,j4Activo.load()?HIGH:LOW);
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
// Luces de la placa y ritmo de lectura: se buscan 4.000 pares de lecturas por segundo.
constexpr uint8_t LED_VERDE = 25;
constexpr uint8_t LED_ROJO = 26;
constexpr uint32_t SPI_HZ = 800000;
constexpr uint32_t FS_OBJETIVO = 4000;
constexpr uint32_t PERIODO_US = 1000000 / FS_OBJETIVO;
constexpr size_t MUESTRAS = 8192;

// No hay valores ficticios de corriente ni calibracion en amperios.
// La referencia real se registra con el programa Python despues de medir VDD.
// Cada lectura guarda su momento, la señal del sensor y la referencia eléctrica.
struct Muestra {
    uint32_t tiempoUs;
    uint16_t ch0;
    uint16_t ch1;
    uint16_t desfaseUs;
    uint16_t lecturaUs;
};
static Muestra* datos = nullptr;
uint32_t secuenciaCaptura = 0;
uint32_t ultimoMensaje = 0;
bool detenerVista = false;

// 4. Medición del tamaño de la señal (RMS) y aviso básico de cambio de carga.
// Esta referencia de la placa es distinta de la referencia que usa el SVM en el computador.
// Se mide desde el arranque; la referencia se aprende solo por orden explicita.
enum EstadoLed { LED_PARADO, LED_REFERENCIA, LED_NORMAL, LED_VARIACION, LED_CALIDAD, LED_REFERENCIA_VENCIDA };
volatile EstadoLed estadoLed = LED_PARADO;
// Estados externos solo para indicadores. No se consultan desde vigilarMando/J4.
static std::atomic<bool> ledsDesdeSvm{false};
static std::atomic<int> estadoLedSvm{LED_PARADO};
static std::atomic<uint32_t> ultimoEstadoSvm{0};
// Aviso exploratorio de carga: promedio 5 s, cambio 5 % durante 2 s, retorno 3 %.
struct AvisoCarga {
    struct Punto { uint32_t tiempo; double rms; } puntos[96];
    unsigned primero=0, cantidad=0;
    double suma=0;
    uint32_t altoDesde=0;
    bool contando=false, activo=false;
    void reiniciar() {
        primero=cantidad=0;suma=0;altoDesde=0;contando=activo=false;
    }
    void actualizar(uint32_t ahora,double rms,double base) {
        if (cantidad && ahora-puntos[(primero+cantidad-1)%96].tiempo>1000000) reiniciar();
        while (cantidad && ahora-puntos[primero].tiempo>5000000) {
            suma-=puntos[primero].rms;primero=(primero+1)%96;--cantidad;
        }
        if (cantidad==96) {
            suma-=puntos[primero].rms;primero=(primero+1)%96;--cantidad;
        }
        puntos[(primero+cantidad)%96]={ahora,rms};++cantidad;suma+=rms;
        if (cantidad<15 || ahora-puntos[primero].tiempo<4500000 || base<=0) return;
        double cambio=fabs((suma/cantidad)/base-1.0);
        if (cambio>=.05) {
            if (!contando) { altoDesde=ahora;contando=true; }
            if (ahora-altoDesde>=2000000) activo=true;
        } else {
            contando=false;
            if (cambio<=.03) activo=false;
        }
    }
} avisoCarga;
struct IndicadorVariacion {
    unsigned n=0, bloques=0, referenciaBloques=32, altos=0, bajos=0;
    double suma=0, cuadrados=0, sumaRms=0, rmsBase=0;
    double rmsActual=0, sumaRms2=0;
    double sumaGrupoRms=0;
    static constexpr unsigned BLOQUES_POR_GRUPO=4;
    bool referenciaSolicitada=false;
    bool aprendizajeVencido=false;
    unsigned bloquesTiempoIrregular=0;
    bool inicioAprendizajePendiente=true;
    uint32_t inicioAprendizajeUs=0;
    static constexpr uint32_t LIMITE_APRENDIZAJE_US=30000000;
    uint32_t anteriorUs=0;
    bool tiempoMalo=false;
    bool extremo=false;
    // Borra la referencia RMS anterior para preparar una nueva.
    void iniciar(unsigned cantidad=32) {
        avisoCarga.reiniciar();
        n=bloques=altos=bajos=0; referenciaBloques=cantidad;
        suma=cuadrados=sumaRms=rmsBase=0;
        referenciaSolicitada=true;
        aprendizajeVencido=false;inicioAprendizajePendiente=true;
        bloquesTiempoIrregular=0;
        extremo=false;sumaGrupoRms=sumaRms2=0;anteriorUs=0;tiempoMalo=false;estadoLed=LED_REFERENCIA;
    }
    // Resta la referencia a la señal y resume su tamaño cada 256 lecturas.
    void muestra(uint16_t ch0,uint16_t ch1,uint32_t ahora) {
        if (referenciaSolicitada && inicioAprendizajePendiente) {
            inicioAprendizajeUs=ahora;inicioAprendizajePendiente=false;
        }
        if (anteriorUs) {
            uint32_t dt=ahora-anteriorUs;
            tiempoMalo=tiempoMalo || dt<225 || dt>275;
        }
        anteriorUs=ahora;
        double x=int(ch0)-int(ch1); suma+=x; cuadrados+=x*x; n++;
        extremo=extremo || ch0<=4 || ch0>=4091 || ch1<=4 || ch1>=4091;
        if (n<256) return;
        double media=suma/n;
        double rms=sqrt(fmax(0.0,cuadrados/n-media*media));
        rmsActual=rms;
        // RMS disponible sin aprender una referencia ni encender el verde.
        if (!referenciaSolicitada) {
            estadoLed=LED_PARADO;
            n=0;suma=cuadrados=0;extremo=false;tiempoMalo=false;
            return;
        }
        if (bloques<referenciaBloques && ahora-inicioAprendizajeUs>=LIMITE_APRENDIZAJE_US)
            aprendizajeVencido=true;
        if (aprendizajeVencido || tiempoMalo || extremo || rms<5.0) {
            if (aprendizajeVencido || extremo || rms<5.0) avisoCarga.reiniciar();
            // Un salto aislado invalida su bloque. Saturación o señal débil
            // sí invalidan lo acumulado: la carga pudo cambiar o apagarse.
            if (bloques<referenciaBloques && (extremo || rms<5.0)) {
                bloques=0;sumaRms=sumaRms2=sumaGrupoRms=0;
            }
            if (aprendizajeVencido) estadoLed=LED_REFERENCIA_VENCIDA;
            else if (extremo || rms<5.0) { altos=bajos=0;estadoLed=LED_CALIDAD; }
            else if (bloques<referenciaBloques) estadoLed=LED_REFERENCIA;
            else if (++bloquesTiempoIrregular>=8) {
                bloquesTiempoIrregular=8;altos=bajos=0;estadoLed=LED_CALIDAD;
            }
            n=0;suma=cuadrados=0;extremo=false;tiempoMalo=false;
            return;
        }
        bloquesTiempoIrregular=0;
        if (bloques<referenciaBloques) {
            estadoLed=LED_REFERENCIA;
            sumaRms+=rms;
            sumaGrupoRms+=rms;
            ++bloques;
            if (bloques%BLOQUES_POR_GRUPO==0) {
                double rmsGrupo=sumaGrupoRms/BLOQUES_POR_GRUPO;
                sumaRms2+=rmsGrupo*rmsGrupo;
                sumaGrupoRms=0;
            }
            if (bloques==referenciaBloques) {
                rmsBase=sumaRms/referenciaBloques;
                double grupos=referenciaBloques/BLOQUES_POR_GRUPO;
                double desviacion=sqrt(fmax(0.0,sumaRms2/grupos-rmsBase*rmsBase));
                if (desviacion>rmsBase*.10) {
                    bloques=0;sumaRms=sumaRms2=sumaGrupoRms=0;
                } else estadoLed=LED_NORMAL;
            }
        } else {
            avisoCarga.actualizar(ahora,rms,rmsBase);
            estadoLed=avisoCarga.activo ? LED_VARIACION : LED_NORMAL;
        }
        n=0; suma=cuadrados=0; extremo=false;tiempoMalo=false;
    }
} indicador;

// 5. Luces: usa el resultado del SVM si está habilitado y llega actualizado.
EstadoLed estadoIndicadores() {
    if (!ledsDesdeSvm.load()) return estadoLed;
    if (!transmitiendo) return LED_PARADO;
    if (millis()-ultimoEstadoSvm.load()>2500) return LED_CALIDAD;
    return EstadoLed(estadoLedSvm.load());
}

// Traduce el estado recibido en luces fijas, apagadas o parpadeantes.
void actualizarLeds() {
    EstadoLed estado=estadoIndicadores();
    bool referencia=estado==LED_REFERENCIA && (millis()/250)%2==0;
    digitalWrite(LED_VERDE, estado==LED_NORMAL || referencia);
    digitalWrite(LED_ROJO, estado==LED_VARIACION || referencia ||
                 ((estado==LED_CALIDAD || estado==LED_REFERENCIA_VENCIDA) && (millis()/125)%2==0));
}

void vigilarIndicadores(void*) {
    for (;;) {
        actualizarLeds();
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

void apagarIndicador() { estadoLed=LED_PARADO; actualizarLeds(); }

// 6. Pide un valor al MCP3202: canal 0 = sensor; canal 1 = referencia eléctrica.
uint16_t leerADC(uint8_t canal) {
    // 24 clocks: ceros iniciales + START, SGL=1, canal, MSBF=1.
    // CH0: 0x01 0xA0 0x00. CH1: 0x01 0xE0 0x00.
    // Nunca utiliza modo pseudodiferencial.
    digitalWrite(ADC_CS, LOW);
    SPI.transfer(0x01);
    uint8_t alto = SPI.transfer(canal == 0 ? 0xA0 : 0xE0);
    uint8_t bajo = SPI.transfer(0x00);
    digitalWrite(ADC_CS, HIGH);
    return ((alto & 0x0F) << 8) | bajo;
}

// 7. Lectura continua: un reloj marca cuándo leer; otra tarea recoge los valores.
// Timer hardware: ISR solo notifica. ADC en tarea dedicada al core 1.
// No recupera ticks atrasados leyendo en rafaga; indices reflejan huecos.
constexpr size_t TAM_BLOQUE = 256;
struct RegistroLive { uint32_t indice, tiempo; uint16_t ch0, ch1, desfase, duracion; };
static_assert(sizeof(RegistroLive) == 16, "Protocolo de 16 bytes");
struct BloqueLive { uint32_t secuencia, n, perdidos; RegistroLive filas[TAM_BLOQUE]; };
QueueHandle_t colaLive = nullptr;
// Instantánea de lectura, publicada por ADC una vez por bloque. La red nunca
// toma el mutex del ADC para formatear o consultar telemetría periódica.
struct EstadoPublicado {
    int estado;
    float rms, base;
    uint32_t saltos;
};
QueueHandle_t colaEstado = nullptr;
hw_timer_t* relojLive = nullptr;
TaskHandle_t tareaADC = nullptr;
SemaphoreHandle_t iniciarADC = nullptr, listoADC = nullptr, finADC = nullptr;
SemaphoreHandle_t mutexLive = nullptr;
volatile bool muestreandoLive = false;
BloqueLive bloqueLive;
bool continuo = false;
uint32_t indiceLive = 0, secuenciaLive = 0, perdidosLive = 0;
uint32_t saltosAdquisicion = 0;
int64_t inicioLive = 0;

// Guarda las lecturas reales y las agrupa para enviarlas al computador.
void adquirirLive(void*) {
    xSemaphoreTake(mutexLive, portMAX_DELAY);
    if (!muestreandoLive) { xSemaphoreGive(mutexLive); return; }
    int64_t ahora = esp_timer_get_time();
    // Slot real: si la CPU se atraso no inventar muestras intermedias.
    uint32_t slot = uint32_t((ahora-inicioLive)/PERIODO_US);
    if (slot) --slot;
    if (slot < indiceLive) { xSemaphoreGive(mutexLive); return; }
    saltosAdquisicion += slot-indiceLive;
    RegistroLive& r = bloqueLive.filas[bloqueLive.n++];
    r.indice = slot; indiceLive = slot+1; r.tiempo = uint32_t(ahora - inicioLive);
    r.ch0 = leerADC(0);
    r.desfase = uint16_t(min(int64_t(65535), esp_timer_get_time() - ahora));
    r.ch1 = leerADC(1);
    r.duracion = uint16_t(min(int64_t(65535), esp_timer_get_time() - ahora));
    indicador.muestra(r.ch0,r.ch1,r.tiempo);
    static unsigned hastaEstado=0;
    if (++hastaEstado == TAM_BLOQUE) {
        hastaEstado=0;
        const EstadoPublicado estado={int(estadoLed),float(indicador.rmsActual),
                                     float(indicador.rmsBase),saltosAdquisicion};
        xQueueOverwrite(colaEstado,&estado);
    }
    if (!transmitiendo) bloqueLive.n=0;
    if (bloqueLive.n == TAM_BLOQUE) {
        bloqueLive.secuencia = secuenciaLive++; bloqueLive.perdidos = perdidosLive;
        if (xQueueSend(colaLive, &bloqueLive, 0) != pdTRUE) perdidosLive++;
        bloqueLive.n = 0;
    }
    xSemaphoreGive(mutexLive);
}

// El reloj solo avisa que toca leer; no hace aquí los cálculos.
void IRAM_ATTR tickADC() {
    BaseType_t despertar = pdFALSE;
    if (tareaADC) vTaskNotifyGiveFromISR(tareaADC, &despertar);
    if (despertar) portYIELD_FROM_ISR();
}

// Mantiene las lecturas en una tarea aparte para que la red no las bloquee directamente.
void ejecutarADC(void*) {
    for (;;) {
        xSemaphoreTake(iniciarADC, portMAX_DELAY);
        ulTaskNotifyTake(pdTRUE, 0); // descarta notificaciones de sesion anterior
        // Una misma tarea abre, utiliza y cierra la transaccion SPI.
        SPI.beginTransaction(SPISettings(SPI_HZ, MSBFIRST, SPI_MODE0));
        xSemaphoreGive(listoADC);
        for (;;) {
            ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
            if (!muestreandoLive) break;
            adquirirLive(nullptr); // una lectura, nunca una por tick acumulado
        }
        SPI.endTransaction();
        xSemaphoreGive(finADC);
    }
}

// Calcula una comprobación para detectar datos dañados durante el envío.
uint32_t crcLive(const uint8_t* p, size_t n) {
    uint32_t crc = 0xffffffff;
    while (n--) { crc ^= *p++; for (int k=0;k<8;k++) crc = (crc >> 1) ^ (0xedb88320u & (0u-(crc&1u))); }
    return ~crc;
}

uint32_t origenIndice=0, origenTiempo=0;
bool origenPendiente=true;
// 8. Envío: prepara un grupo de lecturas con su número y su comprobación.
void enviarLive(const BloqueLive& original) {
    // Transport runs only in loop(); avoid large nested copies on its 8 KB stack.
    static BloqueLive b;
    b=original;
    if (b.n && origenPendiente) {
        origenIndice=b.filas[0].indice;origenTiempo=b.filas[0].tiempo;origenPendiente=false;
    }
    for (unsigned i=0;i<b.n;i++) {
        b.filas[i].indice-=origenIndice;b.filas[i].tiempo-=origenTiempo;
    }
    uint32_t cabecera[5] = {0x314c5643, b.secuencia, b.n, b.perdidos,
        crcLive(reinterpret_cast<const uint8_t*>(b.filas), b.n*sizeof(RegistroLive))};
    if (viaWifi) {
        if (errorEnvio) return;
        // El mismo marco CVL1, en una escritura TCP por bloque.
        static uint8_t trama[sizeof(cabecera)+sizeof(b.filas)];
        const size_t bytesMuestras=b.n*sizeof(RegistroLive);
        memcpy(trama,cabecera,sizeof(cabecera));
        memcpy(trama+sizeof(cabecera),b.filas,bytesMuestras);
        const size_t bytesTrama=sizeof(cabecera)+bytesMuestras;
        if (clienteDatos.write(trama,bytesTrama)!=bytesTrama) errorEnvio=true;
    } else {
        Serial.write(reinterpret_cast<uint8_t*>(cabecera), sizeof(cabecera));
        if (b.n) Serial.write(reinterpret_cast<const uint8_t*>(b.filas), b.n*sizeof(RegistroLive));
    }
}

// Prepara la memoria y el reloj para comenzar a medir.
void iniciarLive(bool wifi=false) {
    detenerVista = true;
    if (!colaLive) {
        colaLive=xQueueCreate(16,sizeof(BloqueLive));
        if (!colaLive) colaLive=xQueueCreate(8,sizeof(BloqueLive));
    }
    if (!mutexLive) mutexLive = xSemaphoreCreateMutex();
    if (!colaEstado) colaEstado=xQueueCreate(1,sizeof(EstadoPublicado));
    if (!iniciarADC) iniciarADC=xSemaphoreCreateBinary();
    if (!listoADC) listoADC=xSemaphoreCreateBinary();
    if (!finADC) finADC=xSemaphoreCreateBinary();
    if (!colaLive || !colaEstado || !mutexLive || !iniciarADC || !listoADC || !finADC) {
        Serial.println("#ERROR MEMORIA");return;
    }
    if (!tareaADC && xTaskCreatePinnedToCore(ejecutarADC,"adc_core1",4096,nullptr,
            configMAX_PRIORITIES-4,&tareaADC,1)!=pdPASS) {
        Serial.println("#ERROR TAREA ADC");return;
    }
    if (!relojLive) {
        // API Arduino-ESP32 2.x fijada por platformio.ini.
        relojLive=timerBegin(0,80,true);
        if (!relojLive) { Serial.println("#ERROR TIMER");return; }
        timerAlarmDisable(relojLive);timerStop(relojLive);
        timerAttachInterrupt(relojLive,&tickADC,true);
        timerAlarmWrite(relojLive,PERIODO_US,true);
    }
    xQueueReset(colaLive); bloqueLive.n = 0;
    indiceLive = secuenciaLive = perdidosLive = 0;
    saltosAdquisicion=0;
    xQueueReset(colaEstado);
    viaWifi=wifi;errorEnvio=false;transmitiendo=!wifi;
    if (viaWifi) { /* Wi-Fi sessions attach to autonomous acquisition. */ }
    else {
        Serial.println("#CONTINUO,921600,CVL1"); Serial.flush();
        Serial.end(); Serial.begin(921600); delay(300);
    }
    estadoLed=LED_PARADO; // Require an explicit stable reference, never learn at boot.
    muestreandoLive=true;
    xSemaphoreGive(iniciarADC);
    xSemaphoreTake(listoADC,portMAX_DELAY);
    inicioLive=esp_timer_get_time();
    timerWrite(relojLive,0);
    timerAlarmEnable(relojLive);timerStart(relojLive);
    continuo=true;

}

// Detiene la medición continua y envía las lecturas que todavía faltan.
void pararLive() {
    timerAlarmDisable(relojLive);timerStop(relojLive);
    // Espera la lectura en curso antes de transmitir el bloque parcial.
    xSemaphoreTake(mutexLive, portMAX_DELAY);
    muestreandoLive = false;
    xSemaphoreGive(mutexLive);
    xTaskNotifyGive(tareaADC);
    xSemaphoreTake(finADC,portMAX_DELAY);
    BloqueLive pendiente;
    while (xQueueReceive(colaLive, &pendiente, 0) == pdTRUE) enviarLive(pendiente);
    if (bloqueLive.n) {
        bloqueLive.secuencia = secuenciaLive++; bloqueLive.perdidos = perdidosLive;
        enviarLive(bloqueLive); bloqueLive.n = 0;
    }
    pendiente.secuencia = secuenciaLive; pendiente.n = 0; pendiente.perdidos = perdidosLive;
    enviarLive(pendiente);
    if (!viaWifi) { Serial.flush(); Serial.end(); Serial.begin(115200); }
    // El receptor cierra TCP tras leer el paquete final. No descartar TX pendiente.
    continuo = false; viaWifi=false;
    apagarIndicador();
}

// Modo de prueba por cable: toma unas 2 s de lecturas y después las envía.
// Es distinto del modo continuo por Wi-Fi que usamos en el panel.
void capturar() {
    // Adquisicion finita de 2.048 s. No imprime durante el muestreo.
    // Tras capturar, envia el bloque completo. NO es streaming continuo.
    datos = static_cast<Muestra*>(malloc(MUESTRAS*sizeof(Muestra)));
    if (!datos) { Serial.println("#ERROR MEMORIA CAPTURA FINITA"); return; }
    indicador.iniciar(4); // Referencia corta para la captura finita de 2 s.
    SPI.beginTransaction(SPISettings(SPI_HZ, MSBFIRST, SPI_MODE0));
    int64_t inicio = esp_timer_get_time() + 1000;
    uint32_t retrasoMax = 0;
    uint32_t paresTardios = 0;
    for (size_t i = 0; i < MUESTRAS; i++) {
        int64_t objetivo = inicio + int64_t(i) * PERIODO_US;
        int64_t ahora;
        do { ahora = esp_timer_get_time(); } while (ahora < objetivo);
        uint32_t retraso = uint32_t(ahora - objetivo);
        retrasoMax = max(retrasoMax, retraso);
        if (retraso >= PERIODO_US) paresTardios++;
        datos[i].tiempoUs = uint32_t(ahora - inicio);
        datos[i].ch0 = leerADC(0);
        // CH0 y CH1 se leen uno despues del otro, no simultaneamente.
        datos[i].desfaseUs = uint16_t(min(int64_t(65535), esp_timer_get_time() - ahora));
        datos[i].ch1 = leerADC(1);
        datos[i].lecturaUs = uint16_t(min(int64_t(65535), esp_timer_get_time() - ahora));
        indicador.muestra(datos[i].ch0,datos[i].ch1,datos[i].tiempoUs);
        if ((i+1)%256==0) actualizarLeds();
    }
    SPI.endTransaction();
    apagarIndicador(); // Durante la transferencia finita ya no se esta midiendo.
    // La numeracion y los tiempos permiten detectar registros incompletos.
    Serial.printf("#INICIO,%lu,%u,%lu,%lu,%lu\n", (unsigned long)secuenciaCaptura,
                  unsigned(MUESTRAS), (unsigned long)FS_OBJETIVO,
                  (unsigned long)retrasoMax, (unsigned long)paresTardios);
    Serial.println("indice,tiempo_us,ch0_raw,ch1_raw,delta_raw,desfase_ch1_us,lectura_par_us");
    for (size_t i = 0; i < MUESTRAS; i++) {
        const Muestra& x = datos[i];
        Serial.printf("%u,%lu,%u,%u,%d,%u,%u\n", unsigned(i),
                      (unsigned long)x.tiempoUs, x.ch0, x.ch1,
                      int(x.ch0) - int(x.ch1), x.desfaseUs, x.lecturaUs);
        if (i % 64 == 0) delay(1);
    }
    Serial.printf("#FIN,%lu\n", (unsigned long)secuenciaCaptura++);
    free(datos); datos = nullptr;
    detenerVista = true;
}

// 9. Recibe órdenes del panel y envía el estado de la placa.
void atenderRed() {
    if (WiFi.status()==WL_CONNECTED && !redLista) {
        servidorDatos.begin();descubrimiento.begin(3334);redLista=true;
        Serial.print("#PCB IP: ");Serial.println(WiFi.localIP());
    }
    if (redLista && WiFi.status()!=WL_CONNECTED) {
        redLista=false;servidorDatos.end();descubrimiento.stop();clienteDatos.stop();
        transmitiendo=false;
    }
    if (!redLista) return;
    if (descubrimiento.parsePacket()) {
        char solicitud[48]={};descubrimiento.read(solicitud,sizeof(solicitud)-1);
        if (strcmp(solicitud,"CAVITACION_PCB_V1")==0) {
            descubrimiento.beginPacket(descubrimiento.remoteIP(),descubrimiento.remotePort());
            descubrimiento.print("CAVITACION_PCB_V1,3333");descubrimiento.endPacket();
        }
    }
    WiFiClient nuevo=servidorDatos.available();
    if (nuevo) {
        if (clienteDatos.connected()) nuevo.stop();
        else { clienteDatos=nuevo;clienteDatos.setNoDelay(true);clienteDatos.setTimeout(1); }
    }
    if (transmitiendo && !clienteDatos.connected()) transmitiendo=false;
    if (clienteDatos.connected() && clienteDatos.available()) {
        char orden=clienteDatos.read();
        if (orden=='h' && transmitiendo) ultimoPulsoMando=millis();
        if (orden=='p') paroSolicitado=true;
        if (orden=='L' && transmitiendo) {
            estadoLedSvm=LED_PARADO;ultimoEstadoSvm=millis();ledsDesdeSvm=true;
        }
        // Estas letras cambian las luces según el SVM; no cambian J4.
        if (ledsDesdeSvm.load() && transmitiendo) {
            int nuevoEstado=-1;
            if (orden=='W') nuevoEstado=LED_PARADO;
            if (orden=='B') nuevoEstado=LED_REFERENCIA;
            if (orden=='N') nuevoEstado=LED_NORMAL;
            if (orden=='C') nuevoEstado=LED_VARIACION;
            if (orden=='U') nuevoEstado=LED_CALIDAD;
            if (nuevoEstado>=0) { estadoLedSvm=nuevoEstado;ultimoEstadoSvm=millis(); }
        }
        // La letra s empieza un registro nuevo sin mezclar los datos anteriores.
        if (orden=='s' && !transmitiendo) {
            ledsDesdeSvm=false;estadoLedSvm=LED_PARADO;ultimoEstadoSvm=0;
            xSemaphoreTake(mutexLive,portMAX_DELAY);
            xQueueReset(colaLive);bloqueLive.n=0;secuenciaLive=perdidosLive=0;
            origenPendiente=true;errorEnvio=false;
            xSemaphoreGive(mutexLive);
            // El ACK TCP puede bloquear: enviarlo fuera del mutex de muestreo.
            clienteDatos.println("#CONTINUO,WIFI,CVL1");
            xSemaphoreTake(mutexLive,portMAX_DELAY);transmitiendo=true;
            xSemaphoreGive(mutexLive);
        }
        if (orden=='r') {
            xSemaphoreTake(mutexLive,portMAX_DELAY);indicador.iniciar(80);
            xSemaphoreGive(mutexLive);
        }
        // La letra x termina el envío y manda las últimas lecturas pendientes.
        if (orden=='x' && transmitiendo) {
            ultimoPulsoMando=0;
            xSemaphoreTake(mutexLive,portMAX_DELAY);transmitiendo=false;
            static BloqueLive parcial;
            parcial=bloqueLive;
            parcial.secuencia=secuenciaLive++;parcial.perdidos=perdidosLive;bloqueLive.n=0;
            xSemaphoreGive(mutexLive);
            static BloqueLive b;
            while(xQueueReceive(colaLive,&b,0)==pdTRUE) enviarLive(b);
            if(parcial.n) enviarLive(parcial);
            b.n=0;b.secuencia=parcial.n ? secuenciaLive : parcial.secuencia;
            b.perdidos=perdidosLive;enviarLive(b);
        }
    }
    static uint32_t ultimoEstado=0;
    if (transmitiendo && clienteDatos.connected() && millis()-ultimoEstado>=200 &&
        uxQueueMessagesWaiting(colaLive)<=2) {
        ultimoEstado=millis();
        EstadoPublicado estado;
        if (xQueuePeek(colaEstado,&estado,0)!=pdTRUE) return;
        char json[400];
        snprintf(json,sizeof(json),"{\"version\":2,\"criterio_carga\":1,\"uptime_ms\":%lu,\"estado\":%d,\"rms\":%.3f,\"base\":%.3f,\"j4\":%d,\"firmware\":\"%s\",\"saltos_adc_arranque\":%lu,\"estado_led_real\":%d,\"led_fuente\":\"%s\"}",
                 (unsigned long)millis(),estado.estado,estado.rms,estado.base,int(j4Activo.load()),
                 VERSION_MUESTREO,(unsigned long)estado.saltos,int(estadoIndicadores()),ledsDesdeSvm.load()?"svm":"rms");
        descubrimiento.beginPacket(clienteDatos.remoteIP(),3335);
        descubrimiento.print(json);descubrimiento.endPacket();
    }
}

// 10. Arranque: se ejecuta una vez al encender o reiniciar la placa.
void setup() {
    // J4 arranca desactivado; se habilita solo por el mando manual supervisado.
    digitalWrite(SALIDA_VFD, LOW);
    // Indicadores de prueba manual. Encenderlos no significa un diagnostico.
    digitalWrite(LED_VERDE, LOW);
    digitalWrite(LED_ROJO, LOW);
    pinMode(LED_VERDE, OUTPUT);
    pinMode(LED_ROJO, OUTPUT);
    pinMode(SALIDA_VFD, OUTPUT);
    digitalWrite(SALIDA_VFD, LOW);
    pinMode(BOTON_MARCHA,INPUT_PULLUP);
    xTaskCreatePinnedToCore(vigilarMando,"mando_j4",2048,nullptr,5,nullptr,1);
    if (xTaskCreatePinnedToCore(vigilarIndicadores,"led_svm",2048,nullptr,4,nullptr,1)!=pdPASS) {
        Serial.begin(115200);Serial.println("#ERROR TAREA LED: inicio abortado");return;
    }
    pinMode(ADC_CS, OUTPUT);
    digitalWrite(ADC_CS, HIGH);
    Serial.begin(115200);
    delay(1000);
    Serial.print("#FIRMWARE: ");Serial.println(VERSION_MUESTREO);
    SPI.begin(ADC_CLK, ADC_MISO, ADC_MOSI, ADC_CS);
    Serial.println("#PRUEBA MCP3202 Single-Ended. Salida VFD inactiva.");
    Serial.println("#v: vista lenta; p: pausar vista; a: captura finita de 8192 pares.");
    Serial.println("#CH0=ADC_IN; CH1=VBIAS. Las cuentas no son amperios.");
    WiFi.mode(WIFI_STA);WiFi.setAutoReconnect(true);WiFi.setSleep(false);
    WiFi.begin(WIFI_NOMBRE,WIFI_CLAVE);
    Serial.println("#WiFi: conectando al telefono; datos TCP 3333, busqueda UDP 3334.");
    detenerVista=true;iniciarLive(true);
}

// 11. Trabajo repetido: atiende órdenes y comunicaciones mientras la placa está encendida.
void loop() {
    // Serie acepta PARAR; el paro Wi-Fi se atiende en atenderRed().
    static char comando[32];
    static size_t longitud=0;
    static bool desbordado=false;
    while (Serial.available()) {
        const int dato=Serial.read();
        if (dato=='\r') continue;
        if (dato=='\n') {
            comando[longitud]='\0';
            if (!desbordado && strcmp(comando,"PARAR")==0) {
                paroSolicitado=true;
                Serial.println("#J4: paro solicitado");
            } else if (!desbordado && strcmp(comando,"HABILITAR_MARCHA_J4")==0) {
                Serial.println("#J4: marcha solamente mediante BOOT durante una captura");
            }
            longitud=0;
            desbordado=false;
        } else if (dato==0 || longitud==sizeof(comando)-1) {
            desbordado=true;
        } else if (!desbordado) {
            comando[longitud++]=char(dato);
        }
    }
    if (continuo) {
        actualizarLeds();atenderRed();
        if (errorEnvio) { transmitiendo=false;clienteDatos.stop();errorEnvio=false; }
        static BloqueLive salida;
        if (xQueueReceive(colaLive,&salida,0)==pdTRUE && transmitiendo) enviarLive(salida);
        else delay(1);
        return;
    }
}
