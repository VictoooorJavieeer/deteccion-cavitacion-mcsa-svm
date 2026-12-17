"""FFT, PSD y ocho caracteristicas de una captura ADC completa. No clasifica cavitacion."""
import argparse
import csv
import json
import os
from pathlib import Path
import sys
import numpy as np
from scipy.signal import welch, windows
from scipy.stats import kurtosis
from graficar_adc import cargar

N=2048
SALTO=1024
NPERSEG=1024
NOMBRES=['rms_sin_dc','std_sin_dc','curtosis_pearson','factor_cresta',
         'frecuencia_dominante_hz','centroide_psd_hz','entropia_psd_normalizada',
         'potencia_100_500_hz']


def procesar(x,fs):
    # Descriptores temporales sin Hann; eliminacion de media por ventana.
    x=np.asarray(x,dtype=float)
    x=x-x.mean()
    rms=float(np.sqrt(np.mean(x*x)))
    pico=float(np.abs(x).max())
    hann=windows.hann(len(x),sym=False)
    f=np.fft.rfftfreq(len(x),1/fs)
    amplitud=np.abs(np.fft.rfft(x*hann))/hann.sum()
    amplitud[1:-1 if len(x) % 2 == 0 else None]*=2
    dominante=float(f[1+np.argmax(amplitud[1:])]) if rms else 0.0
    # Welch recibe x sin Hann: aplica su propia ventana internamente.
    segmento=min(NPERSEG,len(x))
    fp,psd=welch(x,fs=fs,window=windows.hann(segmento,sym=False),
                 nperseg=segmento,noverlap=segmento//2,detrend=False,scaling='density')
    suma=float(psd.sum())
    centroide=float(np.sum(fp*psd)/suma) if suma else 0.0
    p=psd/suma if suma else np.zeros_like(psd)
    positivos=p[p>0]
    entropia=float(-np.sum(positivos*np.log(positivos))/np.log(len(p))) if suma else 0.0
    banda=float(psd[(fp>=100)&(fp<500)].sum()*(fp[1]-fp[0]))
    valores=[rms,float(np.std(x)),float(kurtosis(x,fisher=False,bias=False)) if rms else 0.0,
             pico/rms if rms else 0.0,dominante,centroide,entropia,banda]
    return f,amplitud,fp,psd,valores


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archivo',type=Path,help='Por defecto, ultima captura completa.')
    parser.add_argument('--sin-mostrar',action='store_true',help='Genera archivos sin ventana.')
    parser.add_argument('--salida',type=Path,help='Carpeta para resultados; no modifica el CSV original.')
    args=parser.parse_args()
    carpeta=Path(__file__).resolve().parents[1]/'registros_adc'
    ruta=args.archivo
    if ruta is None:
        candidatos=[p for p in carpeta.glob('adc_real_*.csv') if '_INCOMPLETA' not in p.stem]
        if not candidatos:parser.error('No hay capturas completas.')
        ruta=max(candidatos,key=lambda p:p.stat().st_mtime)
    try:
        graf,stats,meta=cargar(ruta)
        if meta.get('completa') is not True or stats['huecos']:
            raise ValueError('Se necesita captura completa, JSON asociado e indices continuos.')
        t,ch0,ch1,delta=graf
        if len(t)<N:raise ValueError('Faltan muestras para una ventana de 2048.')
        intervalos=np.diff(t)
        periodo=float(np.median(intervalos))
        desviacion=float(np.max(np.abs(intervalos-periodo)))
        # Solo permite tiempos uniformes a la precision del registro en us.
        # No interpola datos ni declara que un muestreo irregular sea uniforme.
        if desviacion>1.01e-6:
            raise ValueError('Tiempos no uniformes (desviacion mayor a 1 us). Revisar adquisicion antes de FFT.')
        fs=1/periodo
        comienzos=list(range(0,len(delta)-N+1,SALTO))
        resultados=[procesar(delta[i:i+N],fs) for i in comienzos]
    except (OSError,ValueError,KeyError) as error:parser.error(str(error))
    destino=args.salida or carpeta/'analisis'
    destino.mkdir(parents=True,exist_ok=True)
    tabla=destino/(ruta.stem+'_caracteristicas_2048.csv')
    with tabla.open('w',encoding='utf-8',newline='') as archivo:
        escritor=csv.writer(archivo)
        escritor.writerow(['archivo_origen','ventana','indice_inicio','inicio_s','fin_s',
                            'fs_hz','n','salto','unidad_senal','condicion',*NOMBRES])
        for numero,(i,res) in enumerate(zip(comienzos,resultados),1):
            escritor.writerow([ruta.name,numero,i,t[i],t[i]+N/fs,fs,N,SALTO,
                                'cuentas_adc','sin_etiqueta',*res[4]])
    # Las definiciones se guardan para reproducir el extractor al entrenar.
    config={'archivo_origen':str(ruta),'fs_hz':fs,'n':N,'salto':SALTO,
            'nperseg_welch':NPERSEG,'noverlap_welch':512,'hann':'periodica',
            'detrend':'media por ventana completa; Welch detrend=False',
            'curtosis':'Pearson; fisher=False, bias=False; constante -> 0 por convencion',
            'entropia':'PSD normalizada; -sum(p*ln(p))/ln(numero_bins), incluye DC',
            'banda_hz':'[100,500); sum(PSD*df); potencia en cuentas^2, no energia ni watts',
            'caracteristicas':NOMBRES,'condicion':'sin_etiqueta',
            'nota':'No usar el SVM simulado anterior: tenia otra configuracion y caracteristicas.'}
    (destino/(ruta.stem+'_configuracion.json')).write_text(json.dumps(config,indent=2,ensure_ascii=False),encoding='utf-8')
    if args.sin_mostrar:os.environ['QT_QPA_PLATFORM']='offscreen'
    from PySide6 import QtWidgets,QtGui
    import pyqtgraph as pg
    app=QtWidgets.QApplication(sys.argv)
    fuente=Path('C:/Windows/Fonts/arial.ttf')
    if fuente.exists():QtGui.QFontDatabase.addApplicationFont(str(fuente))
    app.setFont(QtGui.QFont('Arial',10))
    vista=QtWidgets.QWidget();vista.setWindowTitle('Protoboard - FFT y PSD de captura guardada');vista.resize(1100,900)
    layout=QtWidgets.QVBoxLayout(vista)
    nota=QtWidgets.QLabel(f'{ruta.name} | {len(comienzos)} ventanas de 2048 | fs medida: {fs:.3f} Hz\nCuentas ADC sin calibracion. Sin etiqueta de operacion ni diagnostico de cavitacion.')
    nota.setWordWrap(True);layout.addWidget(nota)
    selector=QtWidgets.QComboBox()
    selector.addItems([f'Ventana {k+1}: desde {t[i]:.3f} s' for k,i in enumerate(comienzos)])
    layout.addWidget(selector)
    temporal=pg.PlotWidget(background='w',title='CH0 - CH1, antes de quitar la media')
    fft=pg.PlotWidget(background='w',title=f'FFT de amplitud con Hann | bins separados {fs/N:.6f} Hz')
    psd=pg.PlotWidget(background='w',title=f'PSD Welch | bins separados {fs/NPERSEG:.6f} Hz')
    for plot,label,unit in [(temporal,'Diferencia','cuentas ADC'),(fft,'Amplitud','cuentas ADC'),(psd,'PSD','cuentas^2/Hz')]:
        plot.setLabel('left',label,units=unit);plot.getAxis('left').enableAutoSIPrefix(False)
        plot.showGrid(x=True,y=True,alpha=.2);layout.addWidget(plot,stretch=1)
    temporal.setLabel('bottom','Tiempo medido',units='s')
    fft.setLabel('bottom','Frecuencia',units='Hz');psd.setLabel('bottom','Frecuencia',units='Hz')
    psd.setLogMode(y=True)
    ct=temporal.plot(pen='#00796b');cf=fft.plot(pen='#1565c0');cp=psd.plot(pen='#7b1fa2')
    medidas=QtWidgets.QLabel();medidas.setWordWrap(True);layout.addWidget(medidas)
    imagen=destino/(ruta.stem+'_fft_psd.png')
    def actualizar(k):
        i=comienzos[k];f,a,fp,p,v=resultados[k]
        ct.setData(t[i:i+N],delta[i:i+N]);cf.setData(f,a);cp.setData(fp,np.maximum(p,1e-15))
        temporal.setXRange(t[i],t[i]+N/fs,padding=0)
        fft.setXRange(0,min(1000,fs/2),padding=0);psd.setXRange(0,min(1000,fs/2),padding=0)
        medidas.setText(f'RMS sin DC: {v[0]:.3f} cuentas | Bin dominante: {v[4]:.3f} Hz | Centroide: {v[5]:.3f} Hz\nUn pico en esta captura no identifica por si solo corriente del motor ni cavitacion.')
    def guardar():
        if not vista.grab().save(str(imagen)):raise OSError('No se pudo guardar la imagen.')
        print(f'Imagen: {imagen}')
    selector.currentIndexChanged.connect(actualizar)
    b=QtWidgets.QPushButton('Guardar imagen de esta ventana');b.clicked.connect(guardar);layout.addWidget(b)
    actualizar(0);vista.show();app.processEvents()
    print(f'Ventanas: {len(comienzos)} | N={N} | Salto={SALTO} | fs={fs:.3f} Hz\nCaracteristicas: {tabla}')
    if args.sin_mostrar:guardar();vista.close();return 0
    return app.exec()


if __name__=='__main__':raise SystemExit(main())
