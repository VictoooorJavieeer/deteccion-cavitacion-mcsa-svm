"""Prueba de una captura nueva, usando V3 congelada y referencia normal previa."""
import csv
import hashlib
import json
import sys
import joblib
import numpy as np
from entrenar_svm_v3 import vector, normalizar
from evaluar_svm import ROOT, DESTINO, metricas
from analizar_adc import procesar
from filtro_visual import espectro_temporal


def ejecutar(nombre):
    desarrollo=json.loads((DESTINO/'evaluacion_svm_v3.json').read_text(encoding='utf-8'))
    if nombre in {s['archivo'] for s in desarrollo['sesiones']}:
        raise ValueError('La captura ya fue usada en desarrollo de V3; no es nueva.')
    path=DESTINO/'svm_v3_offline.joblib';sha=hashlib.sha256(path.read_bytes()).hexdigest()
    bundle=joblib.load(path)
    carpeta=ROOT/'Registros_Protoboard'
    meta=json.loads((carpeta/f'{nombre}.json').read_text(encoding='utf-8'))
    if not meta.get('cierre_confirmado'):raise ValueError('Captura sin cierre')
    a=np.loadtxt(carpeta/f'{nombre}.csv',delimiter=',',skiprows=1,usecols=range(5))
    with (carpeta/f'{nombre}_etiquetas.csv').open(encoding='utf-8',newline='') as f:marcas=list(csv.DictReader(f))
    tramos=[];abierta=None
    for m in marcas:
        idx=int(m['indice_ultima_muestra']);t=int(m['tiempo_csv_us']);k=np.searchsorted(a[:,0],idx)
        if k>=len(a) or a[k,0]!=idx or a[k,1]!=t:raise ValueError('Marca no coincide con muestra')
        if m['evento']=='inicio':
            if abierta:raise ValueError('Tramos superpuestos')
            abierta=m
        else:
            if not abierta or abierta['condicion_confirmada']!=m['condicion_confirmada']:raise ValueError('Fin no coincide con inicio')
            if m['motivo']=='sesion_interrumpida_no_validar_fin':raise ValueError('Sesión interrumpida')
            tramos.append((int(abierta['tiempo_csv_us'])/1e6,t/1e6,int(m['condicion_confirmada']=='cavitacion')))
            abierta=None
    if abierta or not tramos or tramos[0][2]!=0 or tramos[0][1]-tramos[0][0]<9:raise ValueError('Falta normal inicial de 9 segundos')
    cal_inicio=tramos[0][0]+2;cal_fin=cal_inicio+5
    calibracion=[];evaluables=[];rechazadas=0
    for ini,fin,clase in tramos:
        z=a[(a[:,1]>=(ini+2)*1e6)&(a[:,1]<(fin-2)*1e6)]
        for k in range(0,len(z)-511,512):
            v=z[k:k+512];res,_=espectro_temporal(v,procesar,True)
            if res is None or not np.all((v[:,2:4]>4)&(v[:,2:4]<4091)):
                rechazadas+=1;continue
            vec=vector(res)
            if vec is None or not np.all(np.isfinite(vec)):
                rechazadas+=1;continue
            inicio,final=v[[0,-1],1]/1e6
            if inicio>=cal_inicio and final<cal_fin:
                assert clase==0;calibracion.append(vec)
            elif inicio>=cal_fin:evaluables.append((float(inicio),float(final),clase,vec))
    if len(calibracion)<5 or not evaluables:raise ValueError('Referencia o datos evaluables insuficientes')
    base=np.median(calibracion,axis=0)
    registros=[]
    for ini,fin,clase,vec in evaluables:
        x=normalizar(vec,base);pred=int(bundle['modelo'].predict([x])[0])
        registros.append(dict(inicio_s=ini,fin_s=fin,clase=clase,prediccion=pred,caracteristicas=x))
    resultados=metricas([r['clase'] for r in registros],[r['prediccion'] for r in registros])
    e=dict(archivo=nombre,modelo_sha256=sha,duracion_s=float(a[-1,1]/1e6),firmware=meta.get('firmware_declarado'),
           muestras_faltantes=int(sum(np.diff(a[:,0])-1)),bloques_perdidos=meta.get('bloques_perdidos_esp32'),
           calibracion_inicio_s=cal_inicio,calibracion_fin_s=cal_fin,ventanas_calibracion=len(calibracion),
           referencia=base.tolist(),rechazadas=rechazadas,tramos=tramos,**resultados,ventanas=registros)
    assert hashlib.sha256(path.read_bytes()).hexdigest()==sha
    destino=DESTINO/'pruebas_svm_v3_fijo.json'
    datos=json.loads(destino.read_text(encoding='utf-8')) if destino.exists() else {}
    datos[nombre]=e;destino.write_text(json.dumps(datos,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in e.items() if k!='ventanas'},ensure_ascii=True,indent=2))


if __name__=='__main__':ejecutar(sys.argv[1])
