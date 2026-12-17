"""Evalúa tramos marcados por operador con el modelo fijo, sin entrenar."""
import csv
import hashlib
import json
import sys
import joblib
import numpy as np
from evaluar_svm import ROOT, DESTINO, metricas
from analizar_adc import procesar
from filtro_visual import espectro_temporal


def ejecutar(nombre):
    carpeta=ROOT/'Registros_Protoboard'
    a=np.loadtxt(carpeta/f'{nombre}.csv',delimiter=',',skiprows=1,usecols=range(5))
    with (carpeta/f'{nombre}_etiquetas.csv').open(encoding='utf-8',newline='') as f:
        marcas=list(csv.DictReader(f))
    modelo_path=DESTINO/'svm_preliminar_offline.joblib'
    huella=hashlib.sha256(modelo_path.read_bytes()).hexdigest()
    modelo=joblib.load(modelo_path)
    registros=[];tramos=[];rechazadas=0;abierta=None
    for marca in marcas:
        indice=int(marca['indice_ultima_muestra']);t=int(marca['tiempo_csv_us'])
        k=np.searchsorted(a[:,0],indice)
        if k>=len(a) or a[k,0]!=indice or a[k,1]!=t:
            raise ValueError('La marca no coincide con una muestra de esta captura.')
        if marca['evento']=='inicio':
            if abierta:raise ValueError('Etiquetas superpuestas')
            abierta=marca;continue
        if not abierta or abierta['condicion_confirmada']!=marca['condicion_confirmada']:
            raise ValueError('Fin sin inicio correspondiente')
        inicio=int(abierta['tiempo_csv_us'])/1e6;fin=t/1e6
        clase={'normal':0,'cavitacion':1}[marca['condicion_confirmada']]
        tramo=dict(inicio_s=inicio,fin_s=fin,clase=clase,ventanas=0)
        abierta=None
        if marca['motivo']=='sesion_interrumpida_no_validar_fin':
            tramo['excluido']='Sesión interrumpida';tramos.append(tramo);continue
        datos=a[(a[:,1]>=(inicio+2)*1e6)&(a[:,1]<(fin-2)*1e6)]
        locales=[]
        for j in range(0,len(datos)-511,512):
            v=datos[j:j+512];res,estado=espectro_temporal(v,procesar,True)
            if res is None or not np.all(np.isfinite(res[4])) or not np.all((v[:,2:4]>4)&(v[:,2:4]<4091)):
                rechazadas+=1;continue
            pred=int(modelo.predict([res[4]])[0])
            r=dict(archivo=nombre,inicio_s=float(v[0,1]/1e6),fin_s=float(v[-1,1]/1e6),clase=clase,
                   prediccion=pred,caracteristicas=list(map(float,res[4])),resultado=('VP' if pred else 'FN') if clase else ('FP' if pred else 'VN'))
            registros.append(r);locales.append(r)
        tramo['ventanas']=len(locales)
        if locales:tramo.update(metricas([r['clase'] for r in locales],[r['prediccion'] for r in locales]))
        tramos.append(tramo)
    if abierta:raise ValueError('Hay un tramo sin cerrar; no se evalúa una sesión incompleta.')
    if not registros:raise ValueError('No hay ventanas válidas')
    resultado=dict(tipo='Tramos confirmados mediante botones',archivo=nombre,modelo_sha256=huella,
                   duracion_csv_s=float(a[-1,1]/1e6),duracion_cronometro_s=None,
                   muestras_faltantes=int(sum(np.diff(a[:,0])-1)),rechazadas=rechazadas,
                   protocolo_especifico='Etiquetas del operador referidas a muestras reales del CSV. Se excluyen dos segundos en cada borde. Normal y cavitación según confirmación humana, no según LED. Tiempo sujeto a retardo de red y reacción manual.',
                   tramos=tramos,**metricas([r['clase'] for r in registros],[r['prediccion'] for r in registros]),ventanas=registros)
    assert hashlib.sha256(modelo_path.read_bytes()).hexdigest()==huella
    ruta=DESTINO/'pruebas_svm_fijo.json'
    datos=json.loads(ruta.read_text(encoding='utf-8')) if ruta.exists() else {}
    datos[nombre]=resultado
    ruta.write_text(json.dumps(datos,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in resultado.items() if k!='ventanas'},ensure_ascii=True,indent=2))


if __name__=='__main__':ejecutar(sys.argv[1])
