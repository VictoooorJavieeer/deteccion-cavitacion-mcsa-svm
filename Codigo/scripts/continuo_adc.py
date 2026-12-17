"""Receptor continuo binario CVL1. Guarda primero; la GUI recibe solo vistas recientes."""
import csv
from datetime import datetime
import json
from pathlib import Path
import struct
import threading
import time
import zlib
import socket
import numpy as np
import serial
from PySide6 import QtCore
from analizar_adc import procesar, N, SALTO, NOMBRES
from filtro_visual import espectro_disponible
from led_svm import comando_led,FIRMWARE_LED_SVM

HEADER = struct.Struct('<4sIIII')
RECORD = struct.Struct('<IIHHHH')
DTYPE = np.dtype([('indice','<u4'),('tiempo','<u4'),('ch0','<u2'),
                  ('ch1','<u2'),('desfase','<u2'),('duracion','<u2')])


class ConexionTCP:
    """Misma interfaz minima del puerto serie, sin acumular datos tras readline."""
    def __init__(self,host,puerto=3333):
        self.sock=socket.create_connection((host,puerto),timeout=3)
        self.sock.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,256*1024)
        self.sock.settimeout(.15);self.sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        self.is_open=True;self.linea=bytearray()

    @property
    def in_waiting(self):return 32768

    def write(self,datos):
        self.sock.sendall(datos);return len(datos)

    def read(self,n):
        try:datos=self.sock.recv(n)
        except socket.timeout:return b''
        if not datos:raise ConnectionError('Se cerro la conexion Wi-Fi con la PCB.')
        return datos

    def readline(self):
        # Conserva una linea parcial si TCP la fragmenta o vence el timeout.
        while len(self.linea)<128:
            b=self.read(1)
            if not b:return b''
            self.linea.extend(b)
            if b==b'\n':
                completa=bytes(self.linea);self.linea.clear();return completa
        raise RuntimeError('Respuesta de inicio Wi-Fi no reconocida.')

    def close(self):
        self.is_open=False;self.sock.close()


class Decodificador:
    def __init__(self):
        self.buffer=bytearray(); self.errores=0

    def alimentar(self,datos):
        self.buffer.extend(datos); bloques=[]
        while len(self.buffer)>=HEADER.size:
            if self.buffer[:4]!=b'CVL1':
                pos=self.buffer.find(b'CVL1',1)
                if pos<0:
                    del self.buffer[:-3]; self.errores+=1; break
                del self.buffer[:pos]; self.errores+=1
                if len(self.buffer)<HEADER.size:break
            magic,seq,n,perdidos,crc=HEADER.unpack_from(self.buffer)
            if n>256:
                del self.buffer[0]; self.errores+=1; continue
            total=HEADER.size+n*RECORD.size
            if len(self.buffer)<total:break
            cuerpo=bytes(self.buffer[HEADER.size:total])
            if zlib.crc32(cuerpo)!=crc:
                del self.buffer[0]; self.errores+=1; continue
            del self.buffer[:total]
            filas=np.frombuffer(cuerpo,dtype=DTYPE).copy()
            if n and (np.any(filas['ch0']>4095) or np.any(filas['ch1']>4095)):
                self.errores+=1;continue
            bloques.append((seq,perdidos,filas))
        return bloques


class Receptor(QtCore.QThread):
    aviso=QtCore.Signal(str)
    def __init__(self,puerto,carpeta,vref=None,host=None,aproximar=False):
        super().__init__();self.puerto=puerto;self.carpeta=Path(carpeta);self.vref=vref
        self.host=host;self.aproximar=aproximar
        self.referencia=threading.Event();self.paro_j4=threading.Event();self.parar=threading.Event();self.cerro=False;self.vista=None;self.lock=threading.Lock()
        self.listo=threading.Event()
        self.archivos=[];self.error=None
        self.reloj_etiquetas=None
        self.firmware_declarado=None
        self.svm=None;self.svm_error=None
        self.led_fuente=None

    def marcar_svm(self,condicion,t):
        if self.svm:self.svm.marcar(condicion,t)

    def vista_svm(self):
        return self.svm.vista() if self.svm else dict(estado='error_svm',error=self.svm_error or 'Observador iniciando')

    def detener(self):self.parar.set()


    def ultima_vista(self):
        with self.lock:
            vista=self.vista;self.vista=None
        return vista

    def tiempo_para_etiqueta(self):
        with self.lock:
            return self.reloj_etiquetas

    def run(self):
        conexion=None;crudo=None;caracteristicas=None;meta={};filas_total=0;huecos=0;fin=False
        dec=Decodificador();ultima_seq=None;ultimo_indice=None;ultimo_t=None;ultimo_raw=None;epoca=0
        primer_t=None;dt_min=None;dt_max=None;fuera_intervalo=0;desfase_max=0;lectura_max=0
        fin_recv_anterior=None;pausa_recv_max=0.;procesamiento_max=0.
        led_svm_solicitado=False
        reciente=np.empty((0,7),dtype=float);pendiente=np.empty((0,7),dtype=float)
        ruta=self.carpeta/datetime.now().strftime('adc_continuo_%Y%m%d_%H%M%S_%f.csv')
        try:
            self.carpeta.mkdir(parents=True,exist_ok=True)
            crudo=ruta.open('x',encoding='utf-8',newline='')
            writer=csv.writer(crudo)
            writer.writerow(['indice','tiempo_us','ch0_raw','ch1_raw','delta_raw','desfase_ch1_us','lectura_par_us','origen'])
            fr=ruta.with_name(ruta.stem+'_caracteristicas.csv')
            caracteristicas=fr.open('x',encoding='utf-8',newline='');fw=csv.writer(caracteristicas)
            fw.writerow(['indice_inicio','inicio_s','fs_hz','estado','condicion',*NOMBRES])
            self.archivos=[ruta,fr,ruta.with_suffix('.json')]
            try:
                from svm_en_vivo import ObservadorV4
                self.svm=ObservadorV4(ruta);self.archivos.append(self.svm.ruta)
            except Exception as e:
                self.svm_error=str(e);self.aviso.emit('SVM no disponible; adquisición continúa: '+str(e))
            if self.host:
                conexion=ConexionTCP(self.host);conexion.write(b's')
                esperado=b'#CONTINUO,WIFI,CVL1'
            else:
                conexion=serial.Serial(port=None,baudrate=115200,timeout=.15,write_timeout=2)
                conexion.dtr=False;conexion.rts=False;conexion.port=self.puerto;conexion.open()
                time.sleep(2);conexion.reset_input_buffer();conexion.write(b'p\ns\n')
                esperado=b'#CONTINUO,921600,CVL1'
            limite=time.monotonic()+5;confirmado=False
            while time.monotonic()<limite:
                if conexion.readline().strip()==esperado:confirmado=True;break
            if not confirmado:raise RuntimeError('No responde CVL1. Comprueba firmware, conexion y que no haya otro receptor activo.')
            if not self.host:conexion.baudrate=921600
            self.listo.set();inicio_sesion=time.monotonic();meta['pruebas_led_solicitadas']=[]
            self.aviso.emit('Adquisicion continua activa. Datos crudos: '+str(ruta))
            ultima_recepcion=time.monotonic();ultimo_flush=ultima_recepcion;enviado_stop=None;ultimo_plot=0
            resultado=None;ventana_vista=None;estado='Esperando 2048 muestras para FFT/PSD'
            ultimo_pulso=0;ultimo_led=0;led_svm_solicitado=False
            while True:
                ahora=time.monotonic()
                if self.host and self.paro_j4.is_set():
                    conexion.write(b'p');self.paro_j4.clear()
                if self.host and not self.parar.is_set() and ahora-ultimo_pulso>=.25:
                    conexion.write(b'h');ultimo_pulso=ahora
                if (self.host and not self.parar.is_set() and self.firmware_declarado==FIRMWARE_LED_SVM and ahora-ultimo_led>=.25):
                    if not led_svm_solicitado:
                        conexion.write(b'L');led_svm_solicitado=True
                    conexion.write(comando_led(self.vista_svm(),self.tiempo_para_etiqueta(),ahora))
                    ultimo_led=ahora
                if self.referencia.is_set():
                    conexion.write(b'r');self.referencia.clear()
                if self.parar.is_set() and enviado_stop is None:
                    conexion.write(b'x');enviado_stop=ahora
                if enviado_stop is not None and ahora-enviado_stop>5:raise RuntimeError('No llego el cierre del ESP32; registro conservado como sesion interrumpida.')
                antes_recv=time.monotonic()
                if fin_recv_anterior is not None:
                    pausa_recv_max=max(pausa_recv_max,antes_recv-fin_recv_anterior)
                recibidos=conexion.read(max(1,min(conexion.in_waiting,32768)))
                fin_recv_anterior=time.monotonic()
                if recibidos:ultima_recepcion=ahora
                if ahora-ultima_recepcion>5:raise RuntimeError('Sin datos durante 5 s. Registro conservado; revisa USB o red Wi-Fi.')
                inicio_procesamiento=time.monotonic()
                for seq,perdidos,reg in dec.alimentar(recibidos):
                    meta['bloques_perdidos_esp32']=int(perdidos)
                    if ultima_seq is not None and seq!=ultima_seq+1:huecos+=1
                    if ultima_seq is None and seq!=0:huecos+=1
                    ultima_seq=seq
                    if not len(reg):fin=True;break
                    filas=[]
                    for r in reg:
                        indice=int(r['indice']);raw=int(r['tiempo'])
                        if ultimo_indice is None and indice!=0:huecos+=1
                        if ultimo_raw is not None and raw<ultimo_raw:
                            if ultimo_raw-raw>2**31:epoca+=2**32
                            else:raise RuntimeError('Tiempo retrocede: posible reinicio del ESP32.')
                        t=raw+epoca
                        if ultimo_indice is not None and indice<=ultimo_indice:raise RuntimeError('Indice retrocede: posible reinicio del ESP32.')
                        if ultimo_t is not None and t<=ultimo_t:raise RuntimeError('Tiempos duplicados o no crecientes.')
                        if primer_t is None:primer_t=t
                        if ultimo_t is not None:
                            dt=t-ultimo_t;dt_min=dt if dt_min is None else min(dt_min,dt)
                            dt_max=dt if dt_max is None else max(dt_max,dt)
                            fuera_intervalo+=int(not 225<=dt<=275)
                        if ultimo_indice is not None and indice!=ultimo_indice+1:huecos+=1
                        a=int(r['ch0']);b=int(r['ch1'])
                        filas.append([indice,t,a,b,a-b,int(r['desfase']),int(r['duracion'])])
                        desfase_max=max(desfase_max,int(r['desfase']));lectura_max=max(lectura_max,int(r['duracion']))
                        ultimo_indice=indice;ultimo_t=t;ultimo_raw=raw
                    writer.writerows([*f,'medicion_adc_sin_calibracion'] for f in filas);filas_total+=len(filas)
                    nuevo=np.asarray(filas,dtype=float)
                    if self.svm:self.svm.alimentar(nuevo)
                    with self.lock:
                        self.reloj_etiquetas=(int(nuevo[-1,0]),int(nuevo[-1,1]),time.monotonic())
                    reciente=np.concatenate((reciente,nuevo))[-20000:]
                    pendiente=np.concatenate((pendiente,nuevo))
                    while len(pendiente)>=N:
                        ventana=pendiente[:N]
                        resultado,estado,ventana=espectro_disponible(ventana,procesar,self.aproximar)
                        dt=np.diff(ventana[:,1]);mediana=float(np.median(dt))
                        ventana_vista=ventana.copy()
                        fw.writerow([int(ventana[0,0]),ventana[0,1]/1e6,1e6/mediana if mediana>0 else '',estado,'sin_etiqueta',*(resultado[4] if resultado else ['']*len(NOMBRES))])
                        pendiente=pendiente[SALTO:]
                    # Un solo buzon de vista. No acumula senales Qt si la GUI se demora.
                    if ahora-ultimo_plot>=.10:
                        with self.lock:self.vista=(reciente.copy(),resultado,estado,filas_total,huecos,dec.errores,int(perdidos),ventana_vista)
                        ultimo_plot=ahora
                procesamiento_max=max(procesamiento_max,time.monotonic()-inicio_procesamiento)
                if ahora-ultimo_flush>=1:
                    crudo.flush();caracteristicas.flush();ultimo_flush=ahora
                if fin:
                    with self.lock:self.vista=(reciente.copy(),resultado,estado,filas_total,huecos,dec.errores,int(meta.get('bloques_perdidos_esp32',0)),ventana_vista)
                    break
        except Exception as error:
            self.error=str(error);self.aviso.emit('Error: '+str(error))
        finally:
            self.listo.clear()
            if conexion is not None:
                try:
                    if conexion.is_open and not fin:conexion.write(b'x')
                    conexion.close()
                except (OSError,serial.SerialException):pass
            for archivo in (crudo,caracteristicas):
                if archivo is not None:archivo.close()
            if self.svm:self.svm.cerrar()
            meta.update(svm_control_referencia='cobertura_v1_min25_3s_extension4s_hueco0.3s',svm_modo_referencia='inicio_asumido_normal_tras_10s_o_marca_manual',origen='medicion_adc_sin_calibracion',modo='continuo_CVL1',fs_objetivo_hz=4000,
                transporte='WiFi_TCP' if self.host else 'USB_UART',direccion_pcb=self.host,puerto_tcp=3333 if self.host else None,
                n_recibidas=filas_total,cierre_confirmado=fin,huecos_detectados=huecos,errores_protocolo=dec.errores,
                integridad_transporte=fin and not huecos and not dec.errores and not meta.get('bloques_perdidos_esp32',0) and filas_total>0,
                completa=fin and not huecos and not dec.errores and not meta.get('bloques_perdidos_esp32',0) and filas_total>0,
                error=self.error,vref_medida_v=self.vref,unidad='cuentas_adc',n_fft=N,salto=SALTO,
                criterio_fft='estricto <= 1.01 us; aproximacion opcional: intervalos <= 10%, deriva <= 25% del periodo; sin huecos; respaldo con tramos continuos de 1024 o 512 muestras, tamaño y resolución en estado de cada ventana',
                aproximacion_habilitada=self.aproximar,filtro_visual_en_analisis=False,
                clasificacion='observacion_v4_experimental' if self.svm else 'no disponible',condicion='sin_etiqueta',firmware_declarado=self.firmware_declarado,
                svm_error=self.svm_error,svm_cierre_confirmado=self.svm.cierre_confirmado if self.svm else False,
                svm_estado_final=self.svm.vista().get('estado') if self.svm else None,
                svm_lotes_descartados_observador=self.svm.descartados if self.svm else 0,
                svm_modelo_sha256=self.svm.sha if self.svm else None)
            meta.update(led_fuente_confirmada=self.led_fuente,led_svm_solicitado=led_svm_solicitado)
            meta.update(intervalo_min_us=dt_min,intervalo_max_us=dt_max,
                pausa_max_pc_antes_de_recibir_s=pausa_recv_max,
                procesamiento_max_lote_pc_s=procesamiento_max,
                intervalos_fuera_225_275_us=fuera_intervalo,desfase_ch1_max_us=desfase_max,
                lectura_par_max_us=lectura_max,
                fs_recibida_hz=(filas_total-1)*1e6/(ultimo_t-primer_t) if filas_total>1 else None)
            try:ruta.with_suffix('.json').write_text(json.dumps(meta,indent=2),encoding='utf-8')
            except OSError as error:self.aviso.emit('No se pudo guardar metadatos: '+str(error))
            self.cerro=True;self.aviso.emit(f'Sesion cerrada. {filas_total} muestras guardadas. CSV: {ruta}')
