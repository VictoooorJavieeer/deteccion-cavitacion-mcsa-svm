"""Captura real y finita del MCP3202 por USB. No ejecuta el SVM simulado."""
import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
import statistics
import time
import serial
from serial.tools import list_ports


def analizar_tiempos(filas):
    intervalos = [b[1]-a[1] for a,b in zip(filas,filas[1:])]
    duracion = filas[-1][1]-filas[0][1]
    return {'fs_efectiva_hz': (len(filas)-1)*1e6/duracion if duracion>0 else None,
            'intervalo_min_us': min(intervalos), 'intervalo_max_us': max(intervalos),
            'intervalo_medio_us': statistics.mean(intervalos),
            'intervalos_fuera_225_275_us': sum(not 225<=v<=275 for v in intervalos),
            'desfase_ch1_max_us': max(f[5] for f in filas),
            'lectura_par_max_us': max(f[6] for f in filas)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--puerto',help='Ejemplo COM8. Sin argumento detecta un unico puerto USB.')
    parser.add_argument('--vref',type=float,help='VDD/VREF real medida en voltios; opcional.')
    parser.add_argument('--salida',type=Path,help='Carpeta opcional para guardar registros.')
    args=parser.parse_args()
    if args.vref is not None and not 0<args.vref<=3.6:
        parser.error('Para este montaje a 3.3 V, indica una referencia medida entre 0 y 3.6 V.')
    puerto=args.puerto
    if not puerto:
        usb=[p for p in list_ports.comports() if p.vid is not None]
        if len(usb)!=1:
            print('Puertos disponibles:')
            for p in list_ports.comports():print(p.device,p.description)
            parser.error('Conecta el ESP32 o especifica --puerto COMx. Cierra el monitor serie.')
        puerto=usb[0].device
    carpeta=args.salida or Path(__file__).resolve().parents[1]/'registros_adc'
    carpeta.mkdir(parents=True,exist_ok=True)
    base=datetime.now().strftime('adc_real_%Y%m%d_%H%M%S_%f')
    ruta=carpeta/(base+'.csv')
    filas=[];meta=None;completa=False;errores_linea=0
    # Mantiene DTR y RTS desactivados para no retener el ESP32 en reset.
    conexion=serial.Serial(port=None,baudrate=115200,timeout=1)
    conexion.dtr=False;conexion.rts=False;conexion.port=puerto
    try:
        conexion.open()
        time.sleep(2)
        conexion.reset_input_buffer()
        conexion.write(b'p\na\n')
        print('Capturando 8192 pares; espera a que termine la transferencia USB...')
        limite=time.monotonic()+90
        while time.monotonic()<limite:
            recibida=conexion.readline()
            try:
                linea=recibida.decode('ascii').strip()
            except UnicodeDecodeError:
                errores_linea+=1
                if errores_linea<=3:print('Aviso: caracteres ilegibles recibidos por USB; fila descartada.')
                continue
            if linea.startswith('#INICIO,'):
                partes=linea.split(',')
                meta={'captura':int(partes[1]),'n_esperadas':int(partes[2]),
                      'fs_objetivo_hz':int(partes[3]),'retraso_max_us':int(partes[4]),
                      'pares_tardios':int(partes[5])}
                filas=[]
            elif linea.startswith('#FIN,'):
                if meta is not None and int(linea.split(',')[1])==meta['captura']:
                    completa=len(filas)==meta['n_esperadas'] and errores_linea==0 and all(f[0]==i for i,f in enumerate(filas))
                    break
            elif meta is not None and linea and linea[0].isdigit():
                try:
                    valores=[int(v) for v in linea.split(',')]
                    if len(valores)!=7 or not 0<=valores[0]<meta['n_esperadas'] or not all(0<=v<=4095 for v in valores[2:4]) or valores[4]!=valores[2]-valores[3]:
                        raise ValueError('Fila invalida.')
                    if filas and (valores[0]<=filas[-1][0] or valores[1]<=filas[-1][1]):
                        raise ValueError('Fila fuera de orden.')
                except ValueError:
                    errores_linea+=1
                    if errores_linea<=3:print('Aviso: fila numerica corrupta; descartada sin inventar muestras.')
                    continue
                filas.append(valores)
    except (serial.SerialException,ValueError,KeyboardInterrupt) as error:
        print(f'Captura interrumpida: {error}')
    finally:
        conexion.close()
    if not filas:
        print('No se recibieron muestras. Comprueba firmware, puerto y alimentacion.')
        return 1
    if not completa:ruta=ruta.with_name(ruta.stem+'_INCOMPLETA.csv')
    with ruta.open('w',encoding='utf-8',newline='') as archivo:
        escritor=csv.writer(archivo)
        escritor.writerow(['indice','tiempo_us','ch0_raw','ch1_raw','delta_raw','desfase_ch1_us','lectura_par_us','tiempo_s','v_ch0_estimado','v_ch1_estimado','v_ac_estimado','origen'])
        for f in filas:
            # 4096 niveles de cuantizacion. Es una estimacion, no calibracion.
            voltios=[v*args.vref/4096 for v in f[2:5]] if args.vref else ['','','']
            escritor.writerow([*f,f[1]/1e6,*voltios,'medicion_adc_sin_calibracion'])
    resumen=dict(meta or {},completa=completa,n_recibidas=len(filas),errores_linea=errores_linea,
                 vref_medida_v=args.vref,origen='medicion_adc_sin_calibracion',
                 adquisicion='finita; hay pausa durante transferencia USB')
    indices_contiguos=all(b[0]==a[0]+1 for a,b in zip(filas,filas[1:]))
    resumen['indices_contiguos']=indices_contiguos
    if len(filas)>1 and indices_contiguos:resumen.update(analizar_tiempos(filas))
    resumen['ch0_cuentas_extremas']=sum(f[2] in (0,4095) for f in filas)
    resumen['ch1_cuentas_extremas']=sum(f[3] in (0,4095) for f in filas)
    resumen['advertencia']='No prueba comunicacion correcta ni ausencia de saturacion. Comparar con multimetro y tension conocida.'
    ruta.with_suffix('.json').write_text(json.dumps(resumen,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(resumen,indent=2,ensure_ascii=False))
    print(f'CSV: {ruta}')
    print('No usar una captura con tiempos irregulares como entrada directa de FFT.')
    return 0 if completa else 1


if __name__=='__main__':raise SystemExit(main())
