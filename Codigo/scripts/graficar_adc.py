"""Grafica una captura ADC ya guardada. No inicia adquisicion ni diagnostica cavitacion."""
import argparse
import csv
import json
import os
from pathlib import Path
import sys
import numpy as np


def cargar(ruta):
    with ruta.open(encoding='utf-8-sig', newline='') as archivo:
        filas=list(csv.DictReader(archivo))
    if len(filas)<2:raise ValueError('Se requieren al menos dos muestras.')
    indices=np.array([int(f['indice']) for f in filas])
    tiempo_us=np.array([int(f['tiempo_us']) for f in filas],dtype=np.int64)
    ch0=np.array([int(f['ch0_raw']) for f in filas],dtype=float)
    ch1=np.array([int(f['ch1_raw']) for f in filas],dtype=float)
    delta=np.array([int(f['delta_raw']) for f in filas],dtype=float)
    if any(f['origen']!='medicion_adc_sin_calibracion' for f in filas):
        raise ValueError('Se esperaba una captura ADC sin calibracion.')
    if np.any(np.diff(indices)<=0) or np.any(np.diff(tiempo_us)<=0):
        raise ValueError('Los indices y tiempos deben ser crecientes.')
    if np.any(ch0<0) or np.any(ch0>4095) or np.any(ch1<0) or np.any(ch1>4095):
        raise ValueError('Cuentas fuera del rango de 12 bits.')
    if not np.array_equal(delta,ch0-ch1):raise ValueError('La diferencia de canales no coincide.')
    huecos=np.diff(indices)!=1
    meta={}
    if ruta.with_suffix('.json').exists():
        meta=json.loads(ruta.with_suffix('.json').read_text(encoding='utf-8'))
    # No une segmentos si faltan indices. Usa el tiempo medido, no uno inventado.
    t=tiempo_us/1e6
    graf=[t,ch0,ch1,delta]
    if np.any(huecos):
        insertar=np.flatnonzero(huecos)+1
        graf=[np.insert(x,insertar,np.nan) for x in graf]
    stats={'muestras':len(filas),'ch0_media':float(ch0.mean()),'ch1_media':float(ch1.mean()),
           'delta_media':float(delta.mean()),'delta_rms_sin_dc':float(np.std(delta)),
           'delta_min':float(delta.min()),'delta_max':float(delta.max()),
           'intervalo_min_us':int(np.diff(tiempo_us).min()),
           'intervalo_max_us':int(np.diff(tiempo_us).max()),'huecos':int(huecos.sum())}
    return graf,stats,meta


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archivo',type=Path,help='Por defecto usa el CSV completo mas reciente.')
    parser.add_argument('--sin-mostrar',action='store_true',help='Solo guarda una imagen PNG.')
    parser.add_argument('--imagen',type=Path,help='Destino opcional del PNG.')
    args=parser.parse_args()
    carpeta=Path(__file__).resolve().parents[1]/'registros_adc'
    ruta=args.archivo
    if ruta is None:
        archivos=[p for p in carpeta.glob('adc_real_*.csv') if '_INCOMPLETA' not in p.stem]
        if not archivos:parser.error('No hay CSV completos. Ejecuta primero capturar_adc.py.')
        ruta=max(archivos,key=lambda p:p.stat().st_mtime)
    try:graf,stats,meta=cargar(ruta)
    except (OSError,ValueError,KeyError) as error:parser.error(str(error))
    if args.sin_mostrar:os.environ['QT_QPA_PLATFORM']='offscreen'
    from PySide6 import QtCore,QtGui,QtWidgets
    import pyqtgraph as pg
    app=QtWidgets.QApplication(sys.argv)
    fuente=Path('C:/Windows/Fonts/arial.ttf')
    if fuente.exists():QtGui.QFontDatabase.addApplicationFont(str(fuente))
    app.setFont(QtGui.QFont('Arial',10))
    ventana=QtWidgets.QWidget();ventana.setWindowTitle('Protoboard - captura ADC guardada')
    ventana.resize(1100,900)
    layout=QtWidgets.QVBoxLayout(ventana)
    etiqueta=QtWidgets.QLabel(str(ruta));etiqueta.setWordWrap(True);layout.addWidget(etiqueta)
    completa=meta.get('completa') is True and stats['huecos']==0
    estado='Captura completa segun el registro' if completa else 'Integridad no confirmada; revisar JSON e indices'
    layout.addWidget(QtWidgets.QLabel(f'{estado} | Muestras: {stats["muestras"]} | Intervalos: {stats["intervalo_min_us"]}..{stats["intervalo_max_us"]} us'))
    valores=QtWidgets.QLabel(f'CH0 media: {stats["ch0_media"]:.2f} | CH1 media: {stats["ch1_media"]:.2f} | Diferencia: {stats["delta_media"]:.2f} | RMS de diferencia sin DC: {stats["delta_rms_sin_dc"]:.2f} cuentas')
    valores.setWordWrap(True);layout.addWidget(valores)
    botones=QtWidgets.QHBoxLayout();layout.addLayout(botones)
    t,ch0,ch1,delta=graf
    plots=[]
    for titulo,y,color in [('CH0 - senal acondicionada',ch0,'#1565c0'),('CH1 - referencia VBIAS',ch1,'#7b1fa2'),('Diferencia CH0 menos CH1',delta,'#00796b')]:
        plot=pg.PlotWidget(background='w',title=titulo)
        plot.setLabel('left','Lectura',units='cuentas ADC')
        plot.getAxis('left').enableAutoSIPrefix(False)
        plot.setLabel('bottom','Tiempo medido',units='s')
        plot.showGrid(x=True,y=True,alpha=.2)
        curva=plot.plot(t,y,pen=pg.mkPen(color,width=1),connect='finite')
        curva.setDownsampling(auto=True,method='peak');curva.setClipToView(True)
        if plots:plot.setXLink(plots[0])
        plots.append(plot);layout.addWidget(plot,stretch=1)
    def completo():plots[0].setXRange(float(t[0]),float(t[-1]),padding=.02)
    def detalle():plots[0].setXRange(float(t[0]),min(float(t[-1]),float(t[0])+.1),padding=0)
    for texto,funcion in [('Ver captura completa',completo),('Ver primeros 100 ms',detalle)]:
        b=QtWidgets.QPushButton(texto);b.clicked.connect(funcion);botones.addWidget(b)
    destino=args.imagen or ruta.with_name(ruta.stem+'_grafico.png')
    def guardar():
        destino.parent.mkdir(parents=True,exist_ok=True)
        if not ventana.grab().save(str(destino)):raise OSError('No se pudo guardar la imagen.')
        print(f'Imagen: {destino}')
    b=QtWidgets.QPushButton('Guardar imagen PNG');b.clicked.connect(guardar);botones.addWidget(b)
    nota=QtWidgets.QLabel('Arrastra para desplazar y usa la rueda para zoom. Los tres ejes de tiempo estan vinculados.\nSon cuentas ADC, no amperios. Diferencias pequenas pueden deberse a ruido y offset. CH0/CH1 no se leen simultaneamente.\nEsta ventana revisa una captura guardada; no muestra datos en vivo ni determina cavitacion.')
    nota.setWordWrap(True);layout.addWidget(nota)
    completo();ventana.show();app.processEvents()
    print(json.dumps(stats,indent=2,ensure_ascii=False))
    if args.sin_mostrar:guardar();ventana.close();return 0
    return app.exec()


if __name__=='__main__':raise SystemExit(main())
