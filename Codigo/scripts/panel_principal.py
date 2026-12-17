"""Programa principal de las etapas comprobadas. Captura finita, no diagnostico validado."""
import csv
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
import time
import numpy as np
from scipy.signal import windows
from PySide6 import QtCore, QtGui, QtWidgets, QtNetwork
import ipaddress
import pyqtgraph as pg
from serial.tools import list_ports
from graficar_adc import cargar
from analizar_adc import procesar, N, SALTO, NPERSEG, NOMBRES
from rotulos_graficos import ROTULOS, CARACTERISTICAS, FORMULAS
from respaldo_onedrive import respaldar, CARPETA_ONEDRIVE
from continuo_adc import Receptor
from filtro_visual import filtrar

# Datos nuevos fuera de OneDrive mientras se adquieren; copia al cerrar.
REGISTROS=Path(__file__).resolve().parents[1] / 'Registros_Protoboard'


def preparar(ruta):
    graf,stats,meta=cargar(ruta)
    t,ch0,ch1,delta=graf
    valido=meta.get('completa') is True and not stats['huecos'] and len(t)>=N
    causa=''
    resultados=[];inicios=[];fs=None
    if valido:
        dt=np.diff(t);periodo=float(np.median(dt))
        if np.max(np.abs(dt-periodo))>1.01e-6:
            valido=False;causa='Tiempos no uniformes: revisar antes de FFT.'
        else:
            fs=1/periodo
            inicios=list(range(0,len(delta)-N+1,SALTO))
            resultados=[procesar(delta[i:i+N],fs) for i in inicios]
    else:causa='Integridad no confirmada o faltan muestras. Solo se muestran lecturas.'
    return dict(ruta=Path(ruta),graf=graf,stats=stats,meta=meta,valido=valido,
                causa=causa,resultados=resultados,inicios=inicios,fs=fs)


class Panel(QtWidgets.QMainWindow):
    def __init__(self,registros=REGISTROS):
        super().__init__()
        self.registros=Path(registros);self.datos=None;self.archivos=set();self.salida=''
        self.receptor=None;self.curvas_live={};self.live_x=None
        self.ultimo_fft_reloj=None;self.ultimo_fft_inicio=None;self.estado_fft="Esperando ventana";self.ultimo_fft_modo=""
        self.setWindowTitle('Tesis - Adquisicion y procesamiento de la protoboard')
        self.resize(1180,900)
        base=QtWidgets.QWidget();self.setCentralWidget(base);layout=QtWidgets.QVBoxLayout(base)
        aviso=QtWidgets.QLabel('Adquisicion finita o continua -> tiempos -> preprocesamiento -> ventanas -> FFT/PSD -> caracteristicas -> registro\nSin SVM real validado. No emite diagnostico ni ordenes al VFD.')
        aviso.setStyleSheet('padding:10px;background:#e8edf2;color:#17202a;font-size:14px')
        layout.addWidget(aviso)
        barra=QtWidgets.QHBoxLayout();layout.addLayout(barra)
        self.puertos=QtWidgets.QComboBox();barra.addWidget(self.puertos)
        self.refrescar=QtWidgets.QPushButton('Buscar USB');self.refrescar.clicked.connect(self.buscar);barra.addWidget(self.refrescar)
        self.vref=QtWidgets.QDoubleSpinBox();self.vref.setRange(0,3.6);self.vref.setDecimals(3)
        self.vref.setSpecialValueText('Sin VREF medida');self.vref.setSuffix(' V');barra.addWidget(self.vref)
        self.captura=QtWidgets.QPushButton('Capturar desde ESP32');self.captura.clicked.connect(self.capturar);barra.addWidget(self.captura)
        abrir=QtWidgets.QPushButton('Abrir CSV guardado');abrir.clicked.connect(self.abrir);barra.addWidget(abrir)
        ultimo=QtWidgets.QPushButton('Abrir ultimo CSV');ultimo.clicked.connect(self.ultimo);barra.addWidget(ultimo)
        self.abrir_boton=abrir;self.ultimo_boton=ultimo
        red=QtWidgets.QHBoxLayout();layout.addLayout(red)
        red.addWidget(QtWidgets.QLabel('Conexion:'))
        self.modo=QtWidgets.QComboBox();self.modo.addItem('Wi-Fi del telefono','wifi');self.modo.addItem('USB / serie','usb');red.addWidget(self.modo)
        self.ip=QtWidgets.QLineEdit();self.ip.setPlaceholderText('IP de la PCB, o pulsa Buscar PCB');red.addWidget(self.ip)
        self.buscar_pcb=QtWidgets.QPushButton('Buscar PCB por Wi-Fi');self.buscar_pcb.clicked.connect(self.descubrir_pcb);red.addWidget(self.buscar_pcb)
        self.udp=QtNetwork.QUdpSocket(self);self.udp.readyRead.connect(self.recibir_busqueda)
        self.busqueda=0
        vivo=QtWidgets.QHBoxLayout();layout.addLayout(vivo)
        self.iniciar=QtWidgets.QPushButton('Iniciar tiempo real');self.iniciar.clicked.connect(self.iniciar_live);vivo.addWidget(self.iniciar)
        self.detener=QtWidgets.QPushButton('Detener y guardar');self.detener.clicked.connect(self.detener_live);self.detener.setEnabled(False);vivo.addWidget(self.detener)
        self.seguir=QtWidgets.QCheckBox('Seguir senal');self.seguir.setChecked(True);vivo.addWidget(self.seguir)
        self.ancho=QtWidgets.QComboBox()
        for segundos in (.1,.25,.5,1,2,5):self.ancho.addItem(f'{segundos:g} s',segundos)
        self.ancho.setCurrentIndex(0);vivo.addWidget(self.ancho)
        filtros=QtWidgets.QHBoxLayout();layout.addLayout(filtros)
        self.filtro=QtWidgets.QCheckBox('Filtro visual pasa bajos (naranja)');self.filtro.setChecked(True);filtros.addWidget(self.filtro)
        self.corte=QtWidgets.QDoubleSpinBox();self.corte.setRange(10,1900);self.corte.setValue(100);self.corte.setSuffix(' Hz');filtros.addWidget(self.corte)
        self.aproximar=QtWidgets.QCheckBox('FFT en vivo aproximada con jitter pequeno');filtros.addWidget(self.aproximar)
        self.aproximar.setChecked(True)
        self.aproximar.setToolTip('Elegir antes de iniciar. Interpola solo si no faltan indices y el jitter es pequeno. No valida el espectro para diagnostico.')
        self.filtro.toggled.connect(self.refrescar_filtro_archivo);self.corte.valueChanged.connect(self.refrescar_filtro_archivo)
        self.timer=QtCore.QTimer(self);self.timer.setInterval(100);self.timer.timeout.connect(self.actualizar_live)
        self.info=QtWidgets.QLabel('Puedes abrir una captura guardada sin conectar el ESP32.');self.info.setWordWrap(True);layout.addWidget(self.info)
        self.selector=QtWidgets.QComboBox();self.selector.currentIndexChanged.connect(self.actualizar_ventana);layout.addWidget(self.selector)
        self.tabs=QtWidgets.QTabWidget();layout.addWidget(self.tabs,stretch=1)
        self.curvas={};self.plots={}
        self.crear_tab('1 Adquisicion',[('canales','CH0 y CH1','cuentas ADC'),('diferencia','CH0 menos CH1','cuentas ADC'),('limpia','Copia pasa bajos sin media; solo visual','cuentas ADC')])
        self.crear_tab('2 Tiempos',[('intervalos','Intervalos entre muestras','us')])
        self.crear_tab('3 Preprocesamiento',[('sin_dc','Diferencia antes y despues de quitar la media','cuentas ADC'),('hann','Senal sin DC multiplicada por Hann','cuentas ADC')])
        self.crear_tab('4 Ventanas',[('ventanas','Seleccion de ventana en la captura','cuentas ADC')])
        self.crear_tab('5 FFT y PSD',[('fft','FFT unilateral de amplitud','cuentas ADC'),('psd','PSD mediante Welch','cuentas^2/Hz')])
        self.plots['psd'].setLogMode(y=True)
        self.tabla=QtWidgets.QTableWidget(0,9);self.tabla.setHorizontalHeaderLabels(['Ventana',*CARACTERISTICAS])
        self.tabla.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabs.addTab(self.tabla,'6 Caracteristicas')
        self.diagnostico=QtWidgets.QLabel('DIAGNOSTICO NO DISPONIBLE\n\nNo existe un SVM entrenado y validado con ensayos reales de este montaje.\nEl modelo de la simulacion anterior no se aplica a estas capturas.\nLEDs provisionales: ambos parpadean al aprender referencia; verde = sin variacion relevante; rojo = variacion o lectura extrema.\nEl rojo no confirma cavitacion. No se controla el VFD.\n\nPendiente: calibracion, ensayos etiquetados, entrenamiento y prueba por adquisicion independiente.')
        self.diagnostico.setWordWrap(True);self.diagnostico.setMargin(25);self.tabs.addTab(self.diagnostico,'7 Diagnostico pendiente')
        self.log=QtWidgets.QPlainTextEdit();self.log.setReadOnly(True);self.tabs.addTab(self.log,'8 Registro y mensajes')
        botones=QtWidgets.QHBoxLayout();layout.addLayout(botones)
        self.exportar=QtWidgets.QPushButton('Guardar analisis CSV y configuracion');self.exportar.clicked.connect(self.guardar_analisis);botones.addWidget(self.exportar)
        img=QtWidgets.QPushButton('Guardar imagen de la vista');img.clicked.connect(self.imagen);botones.addWidget(img)
        carpeta=QtWidgets.QPushButton('Abrir registros locales');carpeta.clicked.connect(self.abrir_carpeta);botones.addWidget(carpeta)
        self.nube=QtWidgets.QCheckBox('Copiar archivos a OneDrive al cerrar');self.nube.setChecked(False);botones.addWidget(self.nube)
        self.proceso=QtCore.QProcess(self)
        env=QtCore.QProcessEnvironment.systemEnvironment();env.insert('PYTHONIOENCODING','utf-8')
        self.proceso.setProcessEnvironment(env)
        self.proceso.readyReadStandardOutput.connect(self.leer_salida)
        self.proceso.readyReadStandardError.connect(self.leer_error)
        self.proceso.finished.connect(self.fin_captura)
        self.proceso.errorOccurred.connect(self.error_proceso)
        self.buscar()
        self.modo.currentIndexChanged.connect(self.configurar_modo);self.configurar_modo()

    def mensaje(self,texto):
        self.log.appendPlainText(str(texto));self.statusBar().showMessage(str(texto))

    def controles_live(self,activo):
        for control in (self.captura,self.iniciar,self.puertos,self.refrescar,self.vref,self.abrir_boton,self.ultimo_boton):control.setEnabled(not activo)
        for control in (self.modo,self.ip,self.buscar_pcb,self.aproximar):control.setEnabled(not activo)
        if not activo:self.configurar_modo()
        self.detener.setEnabled(activo);self.selector.setEnabled(False if activo else bool(self.datos))
        self.exportar.setEnabled(not activo and bool(self.datos))

    def iniciar_live(self):
        if self.proceso.state()!=QtCore.QProcess.ProcessState.NotRunning:return
        puerto=self.puertos.currentData()
        host=None
        if self.modo.currentData()=='wifi':
            try:host=str(ipaddress.IPv4Address(self.ip.text().strip()))
            except ipaddress.AddressValueError:self.mensaje('Pulsa Buscar PCB o escribe su direccion IPv4. Conecta el PC al Wi-Fi del telefono.');return
        elif not puerto:self.mensaje('Conecta el ESP32 y pulsa Buscar USB.');return
        self.datos=None;self.selector.clear();self.tabla.setRowCount(0)
        self.tabla.setHorizontalHeaderItem(0,QtWidgets.QTableWidgetItem('Indice inicio'))
        for p in self.plots.values():p.clear()
        self.curvas_live={};self.live_x=None
        self.ultimo_fft_reloj=None;self.ultimo_fft_inicio=None;self.estado_fft="Esperando ventana";self.ultimo_fft_modo=""
        for clave in ('canales','diferencia','intervalos','sin_dc','hann','ventanas','fft','psd','limpia'):
            self.curvas_live[clave]=self.plots[clave].plot(pen=pg.mkPen('#1565c0',width=1),connect='finite')
        self.curvas_live['ch1']=self.plots['canales'].plot(pen='#7b1fa2',connect='finite')
        self.curvas_live['antes_dc']=self.plots['sin_dc'].plot(pen='#999999',connect='finite')
        self.curvas_live['filtrada']=self.plots['diferencia'].plot(pen=pg.mkPen('#ef6c00',width=2),connect='finite')
        self.plots['diferencia'].setTitle('Azul: ADC original | naranja: filtro solo visual')
        self.receptor=Receptor(puerto,self.registros,self.vref.value() or None,host=host,aproximar=self.aproximar.isChecked())
        self.receptor.aviso.connect(self.mensaje);self.receptor.finished.connect(self.fin_live)
        self.controles_live(True);self.timer.start();self.receptor.start()
        self.info.setText('Conectando por Wi-Fi a '+host if host else 'Iniciando por USB: cierra el monitor serie.')

    def configurar_modo(self):
        wifi=self.modo.currentData()=='wifi'
        self.ip.setEnabled(wifi);self.buscar_pcb.setEnabled(wifi)
        self.puertos.setEnabled(not wifi);self.refrescar.setEnabled(not wifi)
        self.captura.setEnabled(not wifi)

    def descubrir_pcb(self):
        self.udp.close();self.busqueda+=1;numero=self.busqueda
        if not self.udp.bind(QtNetwork.QHostAddress(QtNetwork.QHostAddress.SpecialAddress.AnyIPv4),0):
            self.mensaje('No se pudo abrir la busqueda de red: '+self.udp.errorString());return
        destinos={'255.255.255.255'}
        for interfaz in QtNetwork.QNetworkInterface.allInterfaces():
            for entrada in interfaz.addressEntries():
                if not entrada.broadcast().isNull():destinos.add(entrada.broadcast().toString())
        for destino in destinos:self.udp.writeDatagram(b'CAVITACION_PCB_V1',QtNetwork.QHostAddress(destino),3334)
        self.mensaje('Buscando PCB durante 3 s. PC y placa deben estar conectados al mismo telefono.')
        QtCore.QTimer.singleShot(3000,lambda:self.fin_busqueda(numero))

    def recibir_busqueda(self):
        encontrada=False
        while self.udp.hasPendingDatagrams():
            datagrama=self.udp.receiveDatagram()
            if bytes(datagrama.data())==b'CAVITACION_PCB_V1,3333':
                direccion=QtNetwork.QHostAddress(datagrama.senderAddress().toIPv4Address()).toString()
                self.ip.setText(direccion);self.busqueda+=1
                encontrada=True
                self.mensaje('PCB encontrada: '+direccion+'. Pulsa Iniciar tiempo real.')
        if encontrada:self.udp.close()

    def fin_busqueda(self,numero):
        if numero!=self.busqueda:return
        self.mensaje('Sin respuesta de busqueda. Puedes ingresar la IP que muestra el monitor serie; revisa la red del telefono y su aislamiento de clientes.')
        self.udp.close()

    def detener_live(self):
        if self.receptor:self.receptor.detener();self.detener.setEnabled(False);self.mensaje('Deteniendo y cerrando los archivos...')

    def fin_live(self):
        self.actualizar_live();self.timer.stop();self.controles_live(False)
        self.archivos.update(p for p in self.receptor.archivos if p.exists())
        self.info.setText('Sesion continua finalizada. Los archivos estan en los registros locales. '+(self.receptor.error or 'Cierre recibido del ESP32.'))

    def actualizar_live(self):
        if not self.receptor:return
        self.rotulo_espectro()
        vista=self.receptor.ultima_vista()
        if vista is None:return
        filas,res,estado,total,huecos,errores,perdidos,ventana=vista
        self.filas_live=filas
        t=filas[:,1]/1e6
        # Cortar el trazo sin ocultar la primera muestra real después de un salto.
        hueco=np.r_[False,np.diff(filas[:,0])!=1]
        conectar=np.r_[~hueco[1:],False].astype(np.int32)
        for clave,col in [('canales',2),('ch1',3),('diferencia',4),('ventanas',4)]:
            self.curvas_live[clave].setData(t,filas[:,col],connect=conectar)
        if self.plots['diferencia'].isVisible() or self.plots['limpia'].isVisible():
            y=filas[:,4].copy();y[hueco]=np.nan
            yf=filtrar(t,y,self.corte.value()) if self.filtro.isChecked() else np.full(len(t),np.nan)
            self.curvas_live['filtrada'].setData(t,yf)
            self.actualizar_copia_filtrada(t,yf,en_vivo=True)
        # Escala minima estable: evita que el ruido en reposo llene la grafica.
        centro=float(np.median(filas[:,4]));escala=max(60.,1.5*float(np.max(np.abs(filas[:,4]-centro))))
        self.plots['diferencia'].setYRange(centro-escala,centro+escala,padding=0)
        self.curvas_live['intervalos'].setData(t[1:],np.diff(filas[:,1]))
        self.plots['intervalos'].setLabel('left','Intervalo',units='µs')
        if self.seguir.isChecked():
            ancho=self.ancho.currentData()
            for clave in ('canales','diferencia','intervalos','ventanas','limpia'):self.plots[clave].setXRange(max(0,t[-1]-ancho),max(ancho,t[-1]),padding=0)
        if ventana is not None:
            tv=ventana[:,1]/1e6;x=ventana[:,4];dc=x-x.mean()
            self.curvas_live['antes_dc'].setData(tv,x);self.curvas_live['sin_dc'].setData(tv,dc)
            self.curvas_live['hann'].setData(tv,dc*windows.hann(len(dc),sym=False))
        self.estado_fft=estado
        if res is not None:
            if self.live_x!=float(ventana[0,0]):
                self.ultimo_fft_reloj=time.monotonic();self.ultimo_fft_inicio=float(ventana[0,1])/1e6
                self.ultimo_fft_modo=estado
            f,a,fp,psd,valores=res
            self.curvas_live['fft'].setData(f,a);self.curvas_live['psd'].setData(fp,np.maximum(psd,1e-15))
            if self.live_x!=float(ventana[0,0]):
                self.live_x=float(ventana[0,0]);fila=self.tabla.rowCount();self.tabla.insertRow(fila)
                for j,v in enumerate([int(ventana[0,0]),*valores]):self.tabla.setItem(fila,j,QtWidgets.QTableWidgetItem(f'{v:.6g}'))
                if self.tabla.rowCount()>100:self.tabla.removeRow(0)
                self.tabla.scrollToBottom()
        # Conserva el ultimo espectro con antiguedad visible; no lo presenta como nuevo.
        self.rotulo_espectro()
        medio='Wi-Fi' if self.receptor.host else 'USB'
        self.info.setText(f'EN VIVO {medio} | {total} muestras | saltos: {huecos} | errores de transporte: {errores} | bloques perdidos ESP32: {perdidos}\n{estado}. Cuentas ADC; condicion sin etiquetar. CSV continuo en disco.')

    def rotulo_espectro(self):
        if self.ultimo_fft_reloj is None:
            titulo='Sin espectro valido | '+self.estado_fft
        else:
            edad=max(0.,time.monotonic()-self.ultimo_fft_reloj)
            titulo=(f'Ultimo espectro valido: ventana desde {self.ultimo_fft_inicio:.3f} s | '
                    f'hace {edad:.1f} s | {self.ultimo_fft_modo}')
            if 'Sin espectro' in self.estado_fft:
                titulo+=' | RETENIDO: ventana reciente rechazada'
            elif edad>2:
                titulo+=' | RETENIDO: sin actualizacion reciente'
        for clave in ('fft','psd'):self.plots[clave].setTitle(titulo)

    def actualizar_copia_filtrada(self,t,y,en_vivo=False):
        fin=float(t[-1]);ancho=float(self.ancho.currentData())
        visible=(t>=fin-ancho) if en_vivo else np.ones(len(t),dtype=bool)
        mascara=visible & np.isfinite(y) & np.isfinite(t)
        z=y.copy()
        if np.any(mascara):
            z-=float(np.mean(y[mascara]))
        if en_vivo:self.curvas_live['limpia'].setData(t,z,pen=pg.mkPen('#ef6c00',width=2))
        else:self.trazar('limpia',t,z,'#ef6c00')
        if np.any(mascara):
            limite=max(5.,1.15*float(np.max(np.abs(z[mascara]))))
            self.plots['limpia'].setYRange(-limite,limite,padding=0)
        self.plots['limpia'].setTitle(f'Pasa bajos {self.corte.value():g} Hz, sin media | solo visual; no modifica FFT/PSD')

    def crear_tab(self,nombre,definiciones):
        tab=QtWidgets.QWidget();layout=QtWidgets.QVBoxLayout(tab)
        for clave,titulo,unidad in definiciones:
            titulo,eje,unidad,explicacion=ROTULOS[clave]
            texto=QtWidgets.QLabel(explicacion);texto.setWordWrap(True);layout.addWidget(texto)
            formula=QtWidgets.QLabel('Cálculo y unidades. '+FORMULAS[clave])
            formula.setWordWrap(True);layout.addWidget(formula)
            p=pg.PlotWidget(background='w',title=titulo)
            p.setMinimumHeight(240)
            p.setLabel('left',eje,units=unidad);p.getAxis('left').enableAutoSIPrefix(False)
            p.setLabel('bottom','Frecuencia (ciclos por segundo)' if clave in ('fft','psd') else 'Tiempo desde el inicio de captura',units='Hz' if clave in ('fft','psd') else 's')
            p.showGrid(x=True,y=True,alpha=.2);layout.addWidget(p);self.plots[clave]=p
        scroll=QtWidgets.QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(tab)
        self.tabs.addTab(scroll,nombre)

    def trazar(self,clave,x,y,color='#1565c0',limpiar=True,nombre=None):
        p=self.plots[clave]
        if limpiar:p.clear()
        c=p.plot(x,y,pen=pg.mkPen(color,width=1),connect='finite',name=nombre)
        c.setDownsampling(auto=True,method='peak');c.setClipToView(True)

    def refrescar_filtro_archivo(self,*_):
        if not self.datos:return
        t,_,_,delta=self.datos['graf']
        self.trazar('diferencia',t,delta,'#1565c0')
        if self.filtro.isChecked():
            self.trazar('diferencia',t,filtrar(t,delta,self.corte.value()),'#ef6c00',False)
        yf=filtrar(t,delta,self.corte.value()) if self.filtro.isChecked() else np.full(len(t),np.nan)
        self.actualizar_copia_filtrada(t,yf)
        self.plots['diferencia'].setTitle('Azul: ADC original | naranja: filtro solo visual; FFT/PSD sin este filtro')

    def buscar(self):
        self.puertos.clear()
        for p in list_ports.comports():
            if p.vid is not None:self.puertos.addItem(f'{p.device} - {p.description}',p.device)
        if not self.puertos.count():self.puertos.addItem('Sin ESP32 USB detectado',None)

    def capturar(self):
        puerto=self.puertos.currentData()
        if not puerto:self.mensaje('Conecta el ESP32 y pulsa Buscar USB.');return
        self.registros.mkdir(parents=True,exist_ok=True)
        argumentos=['-u',str(Path(__file__).with_name('capturar_adc.py')),'--puerto',puerto,'--salida',str(self.registros)]
        if self.vref.value()>0:argumentos+=['--vref',str(self.vref.value())]
        self.salida='';self.captura.setEnabled(False)
        self.iniciar.setEnabled(False)
        self.mensaje('Capturando: cierra el monitor serie. Espera adquisicion y envio completo; la vista anterior no es en vivo.')
        self.proceso.start(sys.executable,argumentos)

    def leer_salida(self):
        s=bytes(self.proceso.readAllStandardOutput()).decode('utf-8',errors='replace');self.salida+=s;self.log.appendPlainText(s.rstrip())

    def leer_error(self):
        self.log.appendPlainText(bytes(self.proceso.readAllStandardError()).decode('utf-8',errors='replace'))

    def error_proceso(self,*args):
        self.captura.setEnabled(True);self.iniciar.setEnabled(True);self.mensaje('No se pudo ejecutar la captura: '+self.proceso.errorString())

    def fin_captura(self,codigo,*args):
        self.leer_salida();self.leer_error();self.captura.setEnabled(True)
        self.iniciar.setEnabled(True)
        rutas=re.findall(r'^CSV: (.+)$',self.salida,flags=re.MULTILINE)
        if rutas:
            self.cargar_archivo(Path(rutas[-1].strip()))
            if codigo==0 and self.datos and self.datos['valido']:self.guardar_analisis()
        else:self.mensaje('No se guardo una captura. Consulta Registro y mensajes; revisa puerto y firmware.')

    def abrir(self):
        ruta,_=QtWidgets.QFileDialog.getOpenFileName(self,'Seleccionar captura ADC',str(self.registros),'CSV ADC (adc_real_*.csv adc_continuo_*.csv)')
        if ruta:self.cargar_archivo(Path(ruta))

    def ultimo(self):
        vieja=Path(__file__).resolve().parents[1]/'registros_adc'
        candidatos=[]
        for carpeta in [self.registros,vieja]:
            for patron in ('adc_real_*.csv','adc_continuo_*.csv'):
                candidatos.extend(p for p in carpeta.glob(patron) if '_INCOMPLETA' not in p.stem and '_caracteristicas' not in p.stem)
        if candidatos:self.cargar_archivo(max(candidatos,key=lambda p:p.stat().st_mtime))
        else:self.mensaje('No hay capturas completas. Abre un CSV o captura desde el ESP32.')

    def cargar_archivo(self,ruta):
        try:d=preparar(ruta)
        except (OSError,ValueError,KeyError) as error:self.mensaje(f'No se pudo abrir: {error}');return
        self.datos=d
        self.tabla.setHorizontalHeaderItem(0,QtWidgets.QTableWidgetItem('Ventana'))
        self.archivos.add(Path(ruta))
        if ruta.with_suffix('.json').exists():self.archivos.add(ruta.with_suffix('.json'))
        t,ch0,ch1,delta=d['graf'];st=d['stats']
        self.info.setText(f'{ruta.name} | {st["muestras"]} muestras | Intervalos {st["intervalo_min_us"]}..{st["intervalo_max_us"]} us\nCuentas ADC sin calibracion. Condicion de operacion sin etiquetar.')
        for plot in self.plots.values():plot.clear()
        self.trazar('canales',t,ch0);self.trazar('canales',t,ch1,'#7b1fa2',False)
        self.plots['canales'].setTitle('CH0 azul / CH1 VBIAS violeta')
        self.trazar('diferencia',t,delta,'#00796b')
        self.refrescar_filtro_archivo()
        self.trazar('intervalos',t[1:],np.diff(t)*1e6)
        self.trazar('ventanas',t,delta,'#888888')
        self.selector.blockSignals(True);self.selector.clear()
        for k,i in enumerate(d['inicios']):self.selector.addItem(f'Ventana {k+1} | inicio {t[i]:.3f} s | 2048 muestras | 50 % de solapamiento')
        self.selector.blockSignals(False);self.selector.setEnabled(d['valido']);self.exportar.setEnabled(d['valido'])
        self.tabla.setRowCount(len(d['resultados']))
        for k,res in enumerate(d['resultados']):
            for j,v in enumerate([k+1,*res[4]]):self.tabla.setItem(k,j,QtWidgets.QTableWidgetItem(f'{v:.6g}'))
        self.tabla.resizeColumnsToContents()
        if d['valido']:self.actualizar_ventana(0)
        else:
            self.plots['fft'].setTitle(d['causa']);self.plots['psd'].setTitle(d['causa'])
            self.mensaje(d['causa'])
        self.mensaje('Captura cargada. Analisis disponible.' if d['valido'] else d['causa'])

    def actualizar_ventana(self,k):
        d=self.datos
        if not d or not d['valido'] or k<0:return
        i=d['inicios'][k];t=d['graf'][0][i:i+N];x=d['graf'][3][i:i+N];dc=x-x.mean()
        self.trazar('sin_dc',t,x,'#888888');self.trazar('sin_dc',t,dc,'#00796b',False)
        self.trazar('hann',t,dc*windows.hann(N,sym=False),'#7b1fa2')
        f,a,fp,psd,v=d['resultados'][k]
        self.trazar('fft',f,a);self.trazar('psd',fp,np.maximum(psd,1e-15),'#7b1fa2')
        self.plots['fft'].setTitle(f'FFT con Hann | bins {d["fs"]/N:.6f} Hz')
        self.plots['psd'].setTitle(f'Welch | bins {d["fs"]/NPERSEG:.6f} Hz | no son watts')
        if hasattr(self,'region'):
            self.plots['ventanas'].removeItem(self.region)
        self.region=pg.LinearRegionItem((float(t[0]),float(t[0]+N/d['fs'])),movable=False,brush=pg.mkBrush(0,121,107,45))
        self.plots['ventanas'].addItem(self.region)

    def guardar_analisis(self):
        d=self.datos
        if not d or not d['valido']:self.mensaje('Se necesita una captura completa con tiempos uniformes.');return
        self.registros.mkdir(parents=True,exist_ok=True)
        base=d['ruta'].stem+'_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        csv_ruta=self.registros/(base+'_caracteristicas.csv')
        with csv_ruta.open('w',encoding='utf-8',newline='') as archivo:
            writer=csv.writer(archivo)
            writer.writerow(['ensayo','ventana','indice_inicio','inicio_s','fin_s','fs_hz','n','salto','condicion','unidad',*NOMBRES])
            for k,(i,res) in enumerate(zip(d['inicios'],d['resultados']),1):
                writer.writerow([d['ruta'].stem,k,i,d['graf'][0][i],d['graf'][0][i]+N/d['fs'],d['fs'],N,SALTO,'sin_etiqueta','cuentas_adc',*res[4]])
        cfg=csv_ruta.with_suffix('.json')
        cfg.write_text(json.dumps(dict(origen=str(d['ruta']),fs_hz=d['fs'],n=N,salto=SALTO,
            nperseg_welch=NPERSEG,noverlap_welch=512,hann='periodica',detrend='media del bloque completo; Welch=False',
            curtosis='Pearson, bias=False; constante=0 por convencion',entropia='-sum(p*ln(p))/ln(numero_bins_PSD), incluye DC',
            banda='[100,500) Hz; sum(PSD*df)',caracteristicas=NOMBRES,clasificacion='no disponible',unidad='cuentas_adc',condicion='sin_etiqueta'),indent=2,ensure_ascii=False),encoding='utf-8')
        self.archivos.update([csv_ruta,cfg]);self.mensaje(f'Analisis guardado: {csv_ruta}')

    def imagen(self):
        self.registros.mkdir(parents=True,exist_ok=True)
        ruta=self.registros/datetime.now().strftime('panel_%Y%m%d_%H%M%S_%f.png')
        if self.grab().save(str(ruta)):self.archivos.add(ruta);self.mensaje(f'Imagen guardada: {ruta}')

    def abrir_carpeta(self):
        self.registros.mkdir(parents=True,exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.registros)))

    def closeEvent(self,event):
        if self.receptor and self.receptor.isRunning():
            self.detener_live();self.mensaje('Espera el cierre de la sesion y vuelve a cerrar la ventana.');event.ignore();return
        if self.proceso.state()!=QtCore.QProcess.ProcessState.NotRunning:
            self.mensaje('Captura en curso: espera su finalizacion antes de cerrar para conservar el archivo.');event.ignore();return
        if self.nube.isChecked() and self.archivos:
            try:
                respaldar(sorted(self.archivos),CARPETA_ONEDRIVE)
                self.mensaje('Copias verificadas en OneDrive. La subida depende del cliente de sincronizacion.')
            except Exception as error:
                QtWidgets.QMessageBox.warning(self,'Copia no completada',f'Los originales se conservan. No se pudo completar la copia a OneDrive:\n{error}')
        event.accept()


def main():
    app=QtWidgets.QApplication(sys.argv)
    fuente=Path('C:/Windows/Fonts/arial.ttf')
    if fuente.exists():QtGui.QFontDatabase.addApplicationFont(str(fuente))
    app.setFont(QtGui.QFont('Arial',10));pg.setConfigOptions(antialias=False)
    panel=Panel();panel.show()
    QtCore.QTimer.singleShot(0,panel.ultimo)
    return app.exec()


if __name__=='__main__':raise SystemExit(main())
