"""Panel de medición real. El estado y RMS proceden del firmware, por UDP."""
import csv
import json
import sys
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets, QtNetwork
import pyqtgraph as pg
import numpy as np
from panel_principal import Panel
from aviso_caudal import AvisoCaudal
from registro_tramos import RegistroTramos

FRECUENCIA_RMS_HZ = 60

ESTADOS={0:'SIN REFERENCIA: LED apagados',1:'APRENDIENDO: ambos LED parpadean',
         2:'VERDE: señal dentro de referencia',3:'ROJO: variación',
         4:'ROJO INTERMITENTE: señal débil, saturación o tiempo irregular',
         5:'REFERENCIA VENCIDA: mantén la carga estable y vuelve a solicitarla'}

def rms_a_frecuencia(t, delta, inicio, frecuencia):
    """Ajuste senoidal de un segundo sobre los tiempos ADC medidos."""
    if len(t)<3800 or t[0]-inicio>.005 or inicio+1-t[-1]>.005:
        return np.nan
    dt=np.diff(t)
    if np.any(dt<=0) or np.any(dt>.005):
        return np.nan
    fase=2*np.pi*frecuencia*(t-inicio)
    matriz=np.column_stack((np.sin(fase),np.cos(fase),np.ones(len(t))))
    coef=np.linalg.lstsq(matriz,delta,rcond=None)[0]
    return float(np.hypot(coef[0],coef[1])/np.sqrt(2))

class PanelReal(Panel):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Fran tesis | Ensayo supervisado del VFD')
        self.centralWidget().layout().itemAt(0).widget().setText(
            'Lecturas reales del sensor de corriente SCT-013\n'
            'Unidades de señal: cuentas ADC, pasos del convertidor digital. '
            'La conversión a amperios requiere calibración con una pinza de referencia apta para variadores.')
        recomendar=QtWidgets.QPushButton('Registrar recomendación de reducir velocidad (ensayo manual)')
        self.centralWidget().layout().insertWidget(4,recomendar)
        recomendar.clicked.connect(self.registrar_reduccion)
        parar_j4=QtWidgets.QPushButton('Paro de ensayo J4 por Wi-Fi')
        self.centralWidget().layout().insertWidget(5,parar_j4)
        parar_j4.clicked.connect(self.solicitar_paro_j4)
        self.diagnostico.setText('SVM V4 EXPERIMENTAL · OBSERVACIÓN EN TIEMPO REAL\n\n'
            'El indicador usa una referencia aprendida por orden del usuario. '
            'Verde significa dentro de esa referencia; rojo fijo significa variación. '
            'Rojo intermitente indica calidad insuficiente.\n\n'
            'Ya se dispone de capturas de la bomba para análisis de corriente, FFT y PSD. '
            'El botón Aprender referencia calcula una referencia de corriente: no entrena un SVM.\n\n'
            'Para entrenar: identificar en cada captura los segundos de operación normal, '
            'cavitación confirmada y transitorios (arranque, cambio de velocidad y parada). '
            'Los tramos dudosos quedan sin etiqueta. La confirmación debe proceder del banco '
            'y de la supervisión del profesor, no del color del indicador.\n\n'
            'La V4 guardada clasifica corriente con referencia normal previa y mayoría de ventanas por segundo. '
            'La referencia SVM comienza automáticamente tras 10 s de lecturas y requiere unos 9 s más con la bomba normal y la válvula quieta. El inicio se asume normal, no se confirma automáticamente. '
            'El panel muestra Normal según SVM, Posible cavitación o Lecturas insuficientes. '
            'El modelo permanece congelado: no se entrena durante la captura.\n\n'
            'Las predicciones son experimentales y se guardan separadas de las etiquetas humanas. '
            'Con firmware ADC-20261130-LED-SVM-1, el panel comunica el estado SVM a los LED. '
            'Verde: normal según SVM; rojo fijo: posible cavitación; rojo intermitente: datos o actualización insuficientes. '
            'Sin referencia ambos quedan apagados; durante calibración ambos parpadean. '
            'El SVM no modifica J4 ni frecuencia del variador. El paro J4 sigue siendo manual.')
        self.tabs.setTabText(self.tabs.indexOf(self.diagnostico),'7 SVM experimental')
        self.modo.setCurrentIndex(0)
        self.modo.setEnabled(False)
        self.captura.setEnabled(False)
        self.estado_real=QtWidgets.QLabel('Sin telemetría actual del ESP32')
        self.centralWidget().layout().insertWidget(2,self.estado_real)
        self.aviso_operador=QtWidgets.QLabel()
        self.aviso_operador.setWordWrap(True)
        self.aviso_operador.setStyleSheet('padding:8px;background:#ffe4a3;color:#302000;font-weight:bold')
        self.aviso_operador.hide()
        self.alerta_svm_activa=False
        self.centralWidget().layout().insertWidget(3,self.aviso_operador)
        self.aviso_manual=None
        self.aviso_caudal=AvisoCaudal()
        self.aprender=QtWidgets.QPushButton('Aprender referencia estable (hasta 30 s)')
        self.centralWidget().layout().insertWidget(3,self.aprender)
        self.aprender.clicked.connect(self.referencia)
        self.historial=deque(maxlen=1800)
        pagina=QtWidgets.QWidget();diseno=QtWidgets.QVBoxLayout(pagina)
        texto=QtWidgets.QLabel('El RMS resume el tamaño de la señal alterna. Celeste: lectura. Verde: referencia aprendida. Puntos rojos: aviso de cambio de corriente.');texto.setWordWrap(True);diseno.addWidget(texto)
        self.rms_plot=pg.PlotWidget(title='Tamaño de la señal alterna y referencia')
        formula_rms=QtWidgets.QLabel(
            '<b>Cálculo y unidades</b><br>'
            'x = CH0 − CH1; promedio = Σx / N; '
            '<b>RMS = √[Σ(x − promedio)² / N]</b>, en <b>cuentas ADC</b>.<br>'
            'N = 256 lecturas por bloque en el ESP32. Σ significa sumar todas las lecturas. '
            'La referencia verde es el promedio de los RMS de 80 bloques válidos.<br>'
            '<b>Cambio (%) = 100 × (RMS promedio de 5 s − referencia) / referencia</b>. '
            'El aviso usa la magnitud del cambio: al menos 5 % durante 2 s; vuelve a normal al bajar a 3 %. '
            'Se necesita una referencia aprendida mayor que cero. '
            'El eje horizontal mide segundos desde el arranque de la placa.')
        formula_rms.setWordWrap(True)
        diseno.addWidget(formula_rms)
        self.rms_plot.setMinimumHeight(240)
        self.rms_plot.setLabel('left','RMS total',units='cuentas ADC')
        self.rms_plot.getAxis('left').enableAutoSIPrefix(False)
        self.rms_plot.setLabel('bottom','Tiempo desde arranque ESP32',units='s')
        self.rms_plot.addLegend()
        self.rms_curva=self.rms_plot.plot(pen='c',name='RMS medido')
        self.base_curva=self.rms_plot.plot(pen='g',name='Referencia aprendida')
        self.rojos=self.rms_plot.plot(pen=None,symbol='o',symbolBrush='r',symbolSize=7,name='LED rojo')
        diseno.addWidget(self.rms_plot)
        self.historial_frecuencia=deque(maxlen=1800)
        self.receptor_frecuencia=None
        self.filas_live=None
        self.segundo_frecuencia=0
        controles=QtWidgets.QHBoxLayout()
        controles.addWidget(QtWidgets.QLabel('Frecuencia de la curva naranja'))
        self.frecuencia_rms=QtWidgets.QComboBox()
        self.frecuencia_rms.addItem('60 Hz', FRECUENCIA_RMS_HZ)
        self.frecuencia_rms.setEnabled(False)
        controles.addWidget(self.frecuencia_rms)
        self.estado_frecuencia=QtWidgets.QLabel()
        controles.addWidget(self.estado_frecuencia)
        controles.addStretch()
        diseno.addLayout(controles)
        self.plot_frecuencia=pg.PlotWidget()
        texto=QtWidgets.QLabel('La curva naranja mide la parte de la señal que oscila a 60 Hz, la frecuencia usada en el banco. Cada punto resume un segundo.');texto.setWordWrap(True);diseno.addWidget(texto)
        formula_frecuencia=QtWidgets.QLabel(
            '<b>Cálculo y unidades</b><br>'
            'Se ajusta a las lecturas reales: <b>x(t) ≈ a·sen(2πft) + b·cos(2πft) + c</b>.<br>'
            '<b>RMS a 60 Hz = √(a² + b²) / √2</b>, en <b>cuentas ADC</b>.<br>'
            'El programa obtiene a, b y c por mínimos cuadrados en ventanas de 1 s. '
            'a y b son amplitudes en cuentas ADC; c es el desplazamiento medio; '
            'f = 60 Hz (60 ciclos por segundo); t es tiempo en segundos. '
            'El eje horizontal mide segundos desde el inicio de la captura. '
            'Una ventana con datos insuficientes deja un espacio en la curva.')
        formula_frecuencia.setWordWrap(True)
        diseno.addWidget(formula_frecuencia)
        self.plot_frecuencia.setMinimumHeight(240)
        self.plot_frecuencia.setLabel('bottom','Tiempo de captura',units='s')
        self.curva_frecuencia=self.plot_frecuencia.plot(pen=pg.mkPen('#ffad42',width=2),connect='finite',
                                                       symbol='o',symbolSize=5,symbolBrush='#ffad42',symbolPen=None)
        diseno.addWidget(self.plot_frecuencia)
        self.frecuencia_rms.currentIndexChanged.connect(self.cambiar_frecuencia_rms)
        self.cambiar_frecuencia_rms()
        self.estado_plot=pg.PlotWidget(title='Estado real: 0 sin referencia, 1 aprendizaje, 2 verde, 3 variación, 4 calidad insuficiente, 5 referencia vencida')
        formula_estado=QtWidgets.QLabel(
            '<b>Interpretación y unidades</b><br>'
            'El eje vertical representa <b>categorías sin unidad</b>. '
            '0 = sin referencia; 1 = aprendiendo; 2 = dentro de referencia; '
            '3 = cambio sostenido de corriente; 4 = calidad de lectura insuficiente; '
            '5 = referencia vencida. El estado lo informa el ESP32. '
            'El eje horizontal mide segundos desde el arranque de la placa.')
        formula_estado.setWordWrap(True)
        diseno.addWidget(formula_estado)
        self.estado_plot.setMinimumHeight(280)
        self.estado_plot.setYRange(-.2,5.2)
        self.estado_plot.setLabel('left','Estado')
        self.estado_plot.getAxis('left').setWidth(155)
        self.estado_plot.setLabel('bottom','Tiempo desde arranque de la placa',units='s')
        self.estado_plot.getAxis('left').setTicks([[(0,'Sin referencia'),(1,'Aprendiendo'),(2,'Normal'),(3,'Variación'),(4,'Lectura insuficiente'),(5,'Reaprender')]])
        self.estado_curva=self.estado_plot.plot(pen='y',connect='finite')
        diseno.addWidget(self.estado_plot)
        scroll=QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(pagina)
        self.tabs.insertTab(0,scroll,'Estado y RMS real');self.tabs.setCurrentIndex(0)
        self.telemetria=QtNetwork.QUdpSocket(self)
        ok=self.telemetria.bind(QtNetwork.QHostAddress.SpecialAddress.AnyIPv4,3335)
        if not ok:self.mensaje('No se pudo abrir UDP 3335: '+self.telemetria.errorString())
        self.telemetria.readyRead.connect(self.recibir_estado)
        self.ultima_telemetria=0;self.ultimo_uptime=None;self.archivo_estado=None
        self.epoch=0
        self.timer_estado=QtCore.QTimer(self);self.timer_estado.timeout.connect(self.vigencia)
        self.timer_estado.start(250)
        self.registro_tramos=None
        self.receptor_tramos=None
        self.normal_confirmado=QtWidgets.QPushButton('Normal confirmado')
        self.cavitacion_confirmada=QtWidgets.QPushButton('Cavitación confirmada')
        self.fin_tramo=QtWidgets.QPushButton('Terminar tramo')
        self.estado_tramo=QtWidgets.QLabel('Sin tramo etiquetado')
        self.estado_svm=QtWidgets.QLabel('SVM V4 · observación experimental · sin captura')
        self.estado_svm.setWordWrap(True)
        self.estado_svm.setStyleSheet('padding:5px;background:#39434D;color:white')
        self.estado_tramo.setWordWrap(True)
        self.normal_confirmado.clicked.connect(lambda:self.marcar_tramo('normal'))
        self.cavitacion_confirmada.clicked.connect(lambda:self.marcar_tramo('cavitacion'))
        self.fin_tramo.clicked.connect(lambda:self.marcar_tramo(None))
        for b in (self.normal_confirmado,self.cavitacion_confirmada,self.fin_tramo):
            b.setEnabled(False)
            b.setToolTip('Registra una condición confirmada por el profesor. No controla la bomba ni entrena automáticamente el SVM.')
        self.timer_estado.timeout.connect(self.actualizar_botones_tramos)
        self.timer_estado.timeout.connect(self.actualizar_svm_live)
        self.compactar_interfaz(recomendar,parar_j4,scroll)
        self.excel_proceso=QtCore.QProcess(self)
        self.excel_proceso.setProcessChannelMode(QtCore.QProcess.ProcessChannelMode.MergedChannels)
        entorno=QtCore.QProcessEnvironment.systemEnvironment()
        entorno.insert('PYTHONIOENCODING','utf-8')
        self.excel_proceso.setProcessEnvironment(entorno)
        self.excel_proceso.finished.connect(self.fin_excel_automatico)
        self.excel_proceso.errorOccurred.connect(lambda error:self.mensaje('No se pudo ejecutar el actualizador de Excel. Usa ACTUALIZAR_EXCEL.cmd.'))
        self.excel_pendiente=False

    def iniciar_live(self):
        if self.excel_proceso.state()!=QtCore.QProcess.ProcessState.NotRunning:
            self.mensaje('El Excel todavía se está actualizando. Espera a que termine antes de iniciar otra captura para evitar procesos pesados simultáneos.')
            return
        anterior=self.receptor
        if anterior and anterior.isRunning():
            self.mensaje('La captura anterior todavía está cerrando. Espera a que termine.')
            return
        super().iniciar_live()
        if self.receptor is not anterior:
            self.reiniciar_vista_captura()

    def reiniciar_vista_captura(self):
        """Aísla historial, relojes, escalas y telemetría de cada captura."""
        while self.telemetria.hasPendingDatagrams():self.telemetria.receiveDatagram()
        if self.archivo_estado:
            self.archivo_estado.close();self.archivo_estado=None
        self.historial.clear();self.historial_frecuencia.clear()
        self.ultima_telemetria=0;self.ultimo_uptime=None;self.epoch=0
        self.aviso_caudal=AvisoCaudal();self.aviso_manual=None
        self.alerta_svm_activa=False;self.aviso_operador.hide()
        self.filas_live=None;self.segundo_frecuencia=0
        self.receptor_frecuencia=self.receptor
        self.actualizar_botones_tramos()
        for curva in (self.rms_curva,self.base_curva,self.rojos,self.estado_curva,self.curva_frecuencia):
            curva.setData([],[])
        for grafica in (self.rms_plot,self.estado_plot,self.plot_frecuencia):
            grafica.enableAutoRange(x=True,y=True)
        self.estado_frecuencia.setText('Esperando lecturas nuevas a 60 Hz')
        self.estado_real.setText('Esperando telemetría de esta captura; estado de LED y J4 sin confirmar')
        self.estado_real.setStyleSheet('padding:8px;background:#666;color:white')

    def fin_live(self):
        super().fin_live()
        if self.registro_tramos and self.registro_tramos.activa:
            reloj=self.receptor.tiempo_para_etiqueta()
            if reloj:
                try:
                    motivo='sesion_interrumpida_no_validar_fin' if self.receptor.error else 'fin_captura_automatico'
                    self.registro_tramos.marcar(None,reloj,motivo,max(0,time.monotonic()-reloj[2]))
                except OSError as e:
                    self.mensaje('No se pudo cerrar la etiqueta: '+str(e))
        self.actualizar_botones_tramos()
        if self.archivo_estado:
            self.archivo_estado.close()
            self.archivo_estado=None
        self.actualizar_excel_automatico()

    def actualizar_botones_tramos(self):
        r=self.receptor
        if r is not self.receptor_tramos:
            self.registro_tramos=None
            self.receptor_tramos=r
            self.estado_tramo.setText('Sin tramo etiquetado')
        reloj=r.tiempo_para_etiqueta() if r else None
        disponible=bool(r and r.listo.is_set() and not r.parar.is_set() and reloj and time.monotonic()-reloj[2]<.5)
        self.normal_confirmado.setEnabled(disponible)
        self.cavitacion_confirmada.setEnabled(disponible)
        self.fin_tramo.setEnabled(disponible and bool(self.registro_tramos and self.registro_tramos.activa))

    def marcar_tramo(self,condicion):
        self.actualizar_botones_tramos()
        r=self.receptor
        reloj=r.tiempo_para_etiqueta() if r else None
        if not r or not r.listo.is_set() or r.parar.is_set() or not reloj or time.monotonic()-reloj[2]>=.5:
            self.mensaje('No se guardó etiqueta: inicia captura y espera lecturas recientes.')
            return
        try:
            if not self.registro_tramos:
                if not r.archivos:
                    return
                self.registro_tramos=RegistroTramos(r.archivos[0])
            self.registro_tramos.marcar(condicion,reloj,edad_s=max(0,time.monotonic()-reloj[2]))
            r.marcar_svm(condicion,reloj[1]/1e6)
            self.archivos.add(self.registro_tramos.ruta)
            texto={'normal':'NORMAL confirmado','cavitacion':'CAVITACIÓN confirmada',None:'Sin tramo etiquetado'}[condicion]
            self.estado_tramo.setText(f'{texto} · muestra CSV {reloj[1]/1e6:.2f} s')
            self.mensaje('Etiqueta guardada. Al empezar a mover la válvula, termina el tramo anterior. Marca otra condición solo cuando la confirme el profesor.')
            self.actualizar_botones_tramos()
        except OSError as e:
            self.mensaje('No se pudo guardar la etiqueta: '+str(e))

    def actualizar_svm_live(self):
        r=self.receptor
        color='#39434D'
        self.alerta_svm_activa=False
        if not r or not r.listo.is_set() or r.parar.is_set():
            texto='SVM V4 · observación experimental · sin captura activa'
        else:
            e=r.vista_svm();estado=e['estado'];reloj=r.tiempo_para_etiqueta()
            atrasado=(estado in ('normal','posible_cavitacion','lecturas_insuficientes') and
                      (time.monotonic()-e.get('reloj',0)>2.5 or
                       (reloj and reloj[1]/1e6-e.get('fin_s',0)>2.5)))
            sin_datos=not reloj or time.monotonic()-reloj[2]>1
            if atrasado or sin_datos:
                texto='SVM V4 · lecturas insuficientes o predicción sin actualizar'
            else:
                textos={'esperando_normal':'Referencia automática pendiente; inicia con la bomba normal y sin mover la válvula.',
                        'esperando_arranque':'Esperando 10 s de lecturas antes de preparar la referencia automática. Mantén la bomba normal.',
                        'calibrando':'Preparando referencia SVM: mantén la bomba normal y la válvula quieta durante unos 9 s.',
                        'referencia_lista':'Referencia SVM lista; esperando un segundo válido.',
                        'normal':'Sin alerta según SVM (no confirma ausencia de cavitación)',
                        'posible_cavitacion':'Posible cavitación según SVM',
                        'lecturas_insuficientes':'Lecturas insuficientes para clasificar este segundo',
                        'normal_demasiado_corto':'Referencia cancelada: vuelve a marcar Normal confirmado y mantén al menos 9 s.',
                        'referencia_insuficiente':'REFERENCIA INSUFICIENTE: faltan lecturas iniciales continuas. No se puede clasificar la bomba; reinicia la captura con lecturas estables.',
                        'observador_atrasado':'Observador SVM atrasado; no interpretar como diagnóstico',
                        'error_svm':'SVM no disponible: '+e.get('error','error desconocido')}
                texto='SVM V4 · '+textos.get(estado,estado)
                if 'fin_s' in e and estado in ('normal','posible_cavitacion','lecturas_insuficientes'):
                    texto+=f" · intervalo {e['inicio_s']:.0f}–{e['fin_s']:.0f} s"
                if estado=='referencia_insuficiente':color='#A34A00'
                if estado=='normal':color='#165A61'
                elif estado=='posible_cavitacion':
                    color='#B71C1C'
                    self.alerta_svm_activa=True
        leds='LED PCB según SVM' if r and r.led_fuente=='svm' else 'LED PCB sin vinculación SVM confirmada'
        self.estado_svm.setText(texto+' · '+leds+' · J4 manual')
        self.estado_svm.setStyleSheet('padding:5px;background:'+color+';color:white')
        self.mostrar_aviso_operador()

    def actualizar_excel_automatico(self):
        if self.receptor and self.receptor.isRunning():
            self.excel_pendiente=True
            return
        if self.excel_proceso.state()!=QtCore.QProcess.ProcessState.NotRunning:
            self.excel_pendiente=True
            return
        self.excel_proceso.start(sys.executable,['-u',str(Path(__file__).with_name('excel_automatico.py'))])
        self.mensaje('Preparando el comparativo automático de las capturas guardadas...')

    def fin_excel_automatico(self,codigo,estado):
        salida=bytes(self.excel_proceso.readAllStandardOutput()).decode('utf-8',errors='replace').strip()
        if salida:
            self.log.appendPlainText(salida)
        if codigo==0:
            self.mensaje('Excel actualizado en Validacion_10_pruebas / Registro_automatico_10_ensayos.xlsx')
        else:
            self.mensaje('Excel pendiente de actualizar. Si está abierto, ciérralo y ejecuta ACTUALIZAR_EXCEL.cmd. Consulta Registro y mensajes.')
        if self.excel_pendiente:
            self.excel_pendiente=False
            self.actualizar_excel_automatico()

    def compactar_interfaz(self,recomendar,parar_j4,scroll):
        """Mantiene los mandos visibles y reserva el espacio central a las curvas."""
        principal=self.centralWidget().layout()
        retirados=[]
        def retirar(layout):
            while layout.count():
                item=layout.takeAt(0)
                if item.layout():
                    retirar(item.layout())
                    retirados.append(item.layout())
                elif item.widget():
                    item.widget().hide()
        retirar(principal)
        principal.setContentsMargins(6,6,6,6)
        principal.setSpacing(4)
        def fila(*widgets):
            layout=QtWidgets.QHBoxLayout()
            layout.setSpacing(6)
            for widget in widgets:
                layout.addWidget(widget)
                widget.show()
            return layout
        self.aprender.setText('Aprender referencia')
        recomendar.setText('Registrar reducción manual')
        parar_j4.setText('PARO J4 por Wi-Fi')
        parar_j4.setStyleSheet('background:#a32222;color:white;font-weight:bold;padding:4px')
        principal.addLayout(fila(self.ip,self.buscar_pcb,self.iniciar,self.detener))
        principal.addLayout(fila(self.aprender,recomendar,parar_j4))
        principal.addLayout(fila(self.normal_confirmado,self.cavitacion_confirmada,self.fin_tramo,self.estado_tramo))
        principal.addWidget(self.estado_real);self.estado_real.show()
        principal.addWidget(self.estado_svm);self.estado_svm.show()
        principal.addWidget(self.aviso_operador)
        self.aviso_operador.hide()
        self.info.setMaximumHeight(42)
        principal.addWidget(self.info);self.info.show()
        abrir_opciones=QtWidgets.QToolButton()
        abrir_opciones.setText('Archivos y opciones')
        abrir_opciones.setCheckable(True)
        opciones=QtWidgets.QWidget()
        opciones_layout=QtWidgets.QVBoxLayout(opciones)
        opciones_layout.setContentsMargins(0,0,0,0)
        opciones_layout.addLayout(fila(self.abrir_boton,self.ultimo_boton,self.seguir,self.ancho))
        opciones_layout.addLayout(fila(self.filtro,self.corte,self.aproximar))
        opciones_layout.addWidget(self.selector);self.selector.show()
        principal.addWidget(abrir_opciones)
        principal.addWidget(opciones)
        opciones.hide();abrir_opciones.toggled.connect(opciones.setVisible)
        principal.addWidget(self.tabs,stretch=1);self.tabs.show()
        botones={b.text():b for b in self.centralWidget().findChildren(QtWidgets.QPushButton)}
        guardar_imagen=botones.get('Guardar imagen de la vista')
        abrir_registros=botones.get('Abrir registros locales')
        principal.addLayout(fila(self.exportar,guardar_imagen,abrir_registros))

        pagina=scroll.takeWidget()
        layout=pagina.layout()
        ayuda=QtWidgets.QWidget()
        ayuda_layout=QtWidgets.QVBoxLayout(ayuda)
        ayudas=[]
        while layout.count():
            item=layout.takeAt(0)
            widget=item.widget()
            if isinstance(widget,QtWidgets.QLabel):
                ayudas.append(widget)
            elif widget:
                widget.hide()
            elif item.layout():
                # La fila de selección de frecuencia conserva sus controles.
                selector_frecuencia=item.layout()
        for texto in ayudas:
            ayuda_layout.addWidget(texto);texto.show()
        ayuda_layout.addStretch()
        ayuda_scroll=QtWidgets.QScrollArea()
        ayuda_scroll.setWidgetResizable(True);ayuda_scroll.setWidget(ayuda)
        self.tabs.addTab(ayuda_scroll,'Fórmulas y unidades')
        layout.setContentsMargins(0,0,0,0);layout.setSpacing(3)
        layout.addLayout(selector_frecuencia)
        for grafica in (self.rms_plot,self.plot_frecuencia,self.estado_plot):
            grafica.setMinimumHeight(115)
            grafica.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,QtWidgets.QSizePolicy.Policy.Expanding)
            layout.addWidget(grafica,stretch=1);grafica.show()
        self.estado_plot.setTitle('Estado del indicador')
        self.tabs.removeTab(0)
        self.tabs.insertTab(0,pagina,'Estado y RMS real');self.tabs.setCurrentIndex(0)
        scroll.deleteLater()
        for layout_retirado in retirados:
            layout_retirado.deleteLater()
        self.resize(1280,900)

    def solicitar_paro_j4(self):
        if not self.receptor or not self.receptor.listo.is_set():
            self.mensaje('Sin conexión de mando. Usa el paro del banco.')
            return
        self.receptor.paro_j4.set()
        self.mensaje('Paro de ensayo solicitado. Comprueba J4 y el equipo antes de continuar.')

    def registrar_reduccion(self):
        if not self.receptor or not self.receptor.listo.is_set():
            self.mensaje('Inicia una captura antes de registrar la recomendación.')
            return
        if not self.receptor.archivos:
            return
        captura=self.receptor.archivos[0]
        ruta=captura.with_name(captura.stem+'_mando.csv')
        try:
            escribir_cabecera=not ruta.exists() or ruta.stat().st_size==0
            with ruta.open('a',encoding='utf-8',newline='') as archivo:
                escritor=csv.writer(archivo)
                if escribir_cabecera:
                    escritor.writerow(['hora_pc','origen','recomendacion','captura'])
                escritor.writerow([datetime.now().isoformat(),'ensayo_manual','reducir_velocidad',captura.name])
        except OSError as error:
            self.mensaje(f'No se pudo guardar la recomendación: {error}')
            return
        self.archivos.add(ruta)
        self.aviso_manual=self.receptor
        self.mostrar_aviso_operador()
        self.mensaje('Recomendación de ensayo registrada. El operador ajusta el Delta desde su mando.')

    def mostrar_aviso_operador(self, estado=None, criterio_firmware=False):
        if self.alerta_svm_activa:
            self.aviso_operador.setText(
                '⚠ ADVERTENCIA: POSIBLE CAVITACIÓN ⚠\n'
                'OPERADOR: VERIFIQUE LA BOMBA\n'
                'Y EVALÚE EL AJUSTE MANUAL DEL VARIADOR DE FRECUENCIA')
            self.aviso_operador.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.aviso_operador.setStyleSheet(
                'padding:18px;background:#B71C1C;color:white;font-size:28px;'
                'font-weight:900;border:5px solid #FFD54F;border-radius:8px;')
            self.aviso_operador.show()
            return
        self.aviso_operador.setAlignment(QtCore.Qt.AlignmentFlag.AlignLeft)
        self.aviso_operador.setStyleSheet('padding:8px;background:#ffe4a3;color:#302000;font-weight:bold')
        if self.receptor is not None and self.aviso_manual is self.receptor and self.receptor.listo.is_set():
            aviso='Ensayo manual. Operador, revisa el Delta y ajusta la frecuencia solo si el encargado lo indica.'
        elif estado==3:
            aviso='Cambio sostenido de corriente. Operador, revisa caudal y presiones y evalúa el ajuste manual del Delta. Criterio exploratorio de cambio de carga.'
        elif estado==2 and self.aviso_caudal.activo and not criterio_firmware:
            aviso=(f'Cambio sostenido de corriente ({self.aviso_caudal.cambio_pct:+.1f} %). '
                   'Operador, revisa caudal y presiones y evalúa el ajuste manual del Delta. '
                   'Criterio exploratorio de cambio de carga.')
        else:
            aviso=''
        self.aviso_operador.setText(aviso)
        self.aviso_operador.setVisible(bool(aviso))

    def cambiar_frecuencia_rms(self):
        frecuencia=FRECUENCIA_RMS_HZ
        self.plot_frecuencia.setTitle(f'Tamaño de la componente a {frecuencia} Hz')
        self.plot_frecuencia.setLabel('left',f'RMS a {frecuencia} Hz',units='cuentas ADC')
        self.plot_frecuencia.getAxis('left').enableAutoSIPrefix(False)
        self.historial_frecuencia.clear()
        self.curva_frecuencia.setData([],[])
        self.estado_frecuencia.setText('Esperando una ventana de 1 s')

    def actualizar_live(self):
        if self.receptor is not self.receptor_frecuencia:
            self.aviso_caudal=AvisoCaudal()
            self.receptor_frecuencia=self.receptor
            self.historial_frecuencia.clear()
            self.curva_frecuencia.setData([],[])
            self.filas_live=None
            self.segundo_frecuencia=0
            self.estado_frecuencia.setText('Esperando una ventana de 1 s')
        super().actualizar_live()
        if self.filas_live is None or not len(self.filas_live):
            return
        filas=self.filas_live
        t=filas[:,1]/1e6
        hasta=int(np.floor(t[-1]))
        if hasta<=self.segundo_frecuencia:
            return
        desde=max(self.segundo_frecuencia,int(np.floor(t[0])))
        if desde>self.segundo_frecuencia:
            self.historial_frecuencia.append((desde-.5,np.nan))
        frecuencia=FRECUENCIA_RMS_HZ
        for inicio in range(desde,hasta):
            a,b=np.searchsorted(t,[inicio,inicio+1])
            valor=rms_a_frecuencia(t[a:b],filas[a:b,4],inicio,frecuencia)
            self.historial_frecuencia.append((inicio+.5,valor))
        self.segundo_frecuencia=hasta
        x,y=zip(*self.historial_frecuencia)
        self.curva_frecuencia.setData(np.asarray(x),np.asarray(y))
        if np.isfinite(y[-1]):
            self.estado_frecuencia.setText(f'{y[-1]:.1f} cuentas ADC · {x[-1]:.1f} s')
        else:
            self.estado_frecuencia.setText(f'Sin punto a {x[-1]:.1f} s: ventana con muestras insuficientes o un salto')

    def referencia(self):
        if self.receptor and self.receptor.listo.is_set():
            self.receptor.referencia.set()
            self.mensaje('Referencia solicitada: mantén la carga encendida y estable. No cambiar velocidad durante el aprendizaje.')
        else:self.mensaje('Inicia tiempo real antes de solicitar la referencia.')

    def recibir_estado(self):
        while self.telemetria.hasPendingDatagrams():
            paquete=self.telemetria.receiveDatagram()
            if not self.receptor or not self.receptor.listo.is_set() or self.receptor.parar.is_set():continue
            if paquete.senderAddress().toString()!=self.receptor.host:continue
            try:
                d=json.loads(bytes(paquete.data()))
                if d.get('version')!=2:continue
                t=int(d['uptime_ms']);estado=int(d['estado'])
                rms=float(d['rms']);base=float(d['base'])
                if estado not in ESTADOS or not (0<=rms<=4095 and 0<=base<=4095):continue
                if self.ultimo_uptime is not None and t<self.ultimo_uptime:
                    if self.ultimo_uptime-t>2**31:self.epoch+=2**32
                    else:
                        self.historial.clear();self.epoch=0
                        self.mensaje('El ESP32 se reinició; verificar referencia.')
                self.ultimo_uptime=t
                self.receptor.led_fuente=d.get('led_fuente','rms')
                firmware=d.get('firmware')
                if isinstance(firmware,str) and firmware!=self.receptor.firmware_declarado:
                    self.receptor.firmware_declarado=firmware
                    self.mensaje('Firmware declarado por la PCB: '+firmware)
            except (ValueError,KeyError,TypeError):continue
            ahora=time.monotonic()
            if self.ultima_telemetria and ahora-self.ultima_telemetria>1:
                self.historial.append((float('nan'),)*4)
            self.ultima_telemetria=ahora
            criterio_firmware=d.get('criterio_carga')==1
            anterior=self.aviso_caudal.activo
            if criterio_firmware:
                self.aviso_caudal.activo=estado==3
                self.aviso_caudal.cambio_pct=None
            else:
                self.aviso_caudal.actualizar((t+self.epoch)/1000,rms,base,estado)
            if anterior != self.aviso_caudal.activo and self.receptor.archivos:
                captura=self.receptor.archivos[0]
                ruta=captura.with_name(captura.stem+'_avisos.csv')
                try:
                    cabecera=not ruta.exists()
                    with ruta.open('a',encoding='utf-8',newline='') as archivo:
                        escritor=csv.writer(archivo)
                        if cabecera:
                            escritor.writerow(['hora_pc','uptime_ms','aviso_activo','cambio_pct','criterio'])
                        escritor.writerow([datetime.now().isoformat(),t,int(self.aviso_caudal.activo),
                                           self.aviso_caudal.cambio_pct,'RMS promedio 5s; 5% durante 2s; retorno 3%'])
                    self.archivos.add(ruta)
                except OSError as error:
                    self.mensaje(f'No se pudo guardar el aviso: {error}')
            estado_indicador=d.get('estado_led_real',estado)
            if estado_indicador not in ESTADOS:estado_indicador=4
            self.historial.append(((t+self.epoch)/1000,rms,base,estado_indicador))
            j4=d.get('j4')
            salida={0:'abierto',1:'activo'}.get(j4,'sin confirmación')
            version_fw=self.receptor.firmware_declarado or 'sin identificar'
            estados_svm={0:'LED SVM apagados: sin referencia o esperando predicción',1:'LED SVM: calibrando referencia',
                         2:'LED VERDE: normal según SVM',3:'LED ROJO: posible cavitación según SVM',
                         4:'LED ROJO INTERMITENTE: SVM sin datos o sin actualización',5:'LED SVM: referencia insuficiente'}
            texto_led=estados_svm[estado_indicador] if self.receptor.led_fuente=='svm' else ESTADOS[estado_indicador]
            self.estado_real.setText(texto_led+f' | GPIO de J4: {salida} (manual) | FW: {version_fw}')
            self.mostrar_aviso_operador(estado,criterio_firmware)
            color={0:'#666',1:'#946200',2:'#157a32',3:'#c52a2a',4:'#a34a00',5:'#a34a00'}[estado_indicador]
            self.estado_real.setStyleSheet('padding:8px;color:white;background:'+color)
            if self.archivo_estado is None:
                self.registros.mkdir(parents=True,exist_ok=True)
                ruta=self.registros/('estado_esp32_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.csv')
                self.archivo_estado=ruta.open('x',encoding='utf-8',newline='')
                self.writer_estado=csv.writer(self.archivo_estado)
                self.writer_estado.writerow(['hora_pc','uptime_ms','estado_led','rms_cuentas','referencia_cuentas','ip','estado_rms','fuente_led'])
                self.archivos.add(ruta)
            self.writer_estado.writerow([datetime.now().isoformat(),t,estado_indicador,rms,base,self.receptor.host,estado,self.receptor.led_fuente])
            self.archivo_estado.flush()
        if self.historial:
            filas=list(self.historial)
            self.rms_curva.setData([f[0] for f in filas],[f[1] for f in filas],connect='finite')
            self.base_curva.setData([f[0] for f in filas],[f[2] if f[3] in (2,3) else float('nan') for f in filas],connect='finite')
            rojos=[f for f in filas if f[3]==3]
            self.rojos.setData([f[0] for f in rojos],[f[1] for f in rojos])
            self.estado_curva.setData([f[0] for f in filas],[f[3] for f in filas],connect='finite')
            if self.seguir.isChecked():
                tiempos=[f[0] for f in filas if np.isfinite(f[0])]
                fin=tiempos[-1];inicio=tiempos[0]
                for grafica in (self.rms_plot,self.estado_plot):
                    grafica.setXRange(inicio,max(inicio+.2,fin),padding=.02)

    def vigencia(self):
        if not self.receptor or not self.receptor.listo.is_set() or time.monotonic()-self.ultima_telemetria>1:
            if self.ultima_telemetria:
                # Un único hueco visible; no repite el último valor como si fuera actual.
                if self.historial and np.isfinite(self.historial[-1][0]):
                    self.historial.append((float('nan'),)*4)
            self.estado_real.setText('SIN TELEMETRÍA ACTUAL: RMS y estado de la placa sin actualizar; los datos TCP pueden continuar')
            self.mostrar_aviso_operador()
            self.estado_real.setStyleSheet('padding:8px;background:#666;color:white')

    def closeEvent(self,event):
        if self.excel_proceso.state()!=QtCore.QProcess.ProcessState.NotRunning:
            self.mensaje('Espera que termine la actualización del Excel antes de cerrar el panel.')
            event.ignore()
            return
        super().closeEvent(event)
        if event.isAccepted() and self.archivo_estado:self.archivo_estado.close()

if __name__=='__main__':
    app=QtWidgets.QApplication(sys.argv)
    fuente=Path('C:/Windows/Fonts/arial.ttf')
    if fuente.exists():QtGui.QFontDatabase.addApplicationFont(str(fuente))
    app.setFont(QtGui.QFont('Arial',10))
    pg.setConfigOptions(antialias=False)
    panel=PanelReal();panel.show();sys.exit(app.exec())
