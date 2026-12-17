"""Evaluar ensayos nuevos con el SVM congelado; nunca entrena."""
import argparse
import hashlib
import json
import joblib
import numpy as np
from evaluar_svm import ROOT, DESTINO, metricas
from filtro_visual import espectro_temporal
from analizar_adc import procesar


def ejecutar(nombre, movimiento, inicio, fin, duracion, solo_normal=False):
    modelo_path = DESTINO/'svm_preliminar_offline.joblib'
    huella = hashlib.sha256(modelo_path.read_bytes()).hexdigest()
    modelo = joblib.load(modelo_path)
    a = np.loadtxt(ROOT/'Registros_Protoboard'/f'{nombre}.csv',delimiter=',',skiprows=1,usecols=range(5))
    a[:,1] -= a[0,1]
    rangos = [(inicio+2,fin-2,1),(fin+2,min(duracion,a[-1,1]/1e6)-1,0)]
    if solo_normal:
        # Incluye la maniobra: precisamente se comprueban falsas alarmas al variar carga.
        rangos = [(15, min(duracion,a[-1,1]/1e6)-1, 0)]
    registros = []; rechazadas = 0
    for l,r,clase in rangos:
        datos = a[(a[:,1]>=l*1e6)&(a[:,1]<r*1e6)]
        for k in range(0,len(datos)-511,512):
            v=datos[k:k+512]
            res,estado=espectro_temporal(v,procesar,True)
            if (res is None or not np.all(np.isfinite(res[4])) or
                    not np.all((v[:,2:4]>4)&(v[:,2:4]<4091))):
                rechazadas+=1;continue
            pred=int(modelo.predict([res[4]])[0])
            registros.append(dict(archivo=nombre,inicio_s=float(v[0,1]/1e6),fin_s=float(v[-1,1]/1e6),
                                  clase=clase,prediccion=pred,caracteristicas=list(map(float,res[4])),
                                  resultado=('VP' if pred else 'FN') if clase else ('FP' if pred else 'VN')))
    if not registros: raise ValueError('Sin segmentos válidos para evaluar')
    assert hashlib.sha256(modelo_path.read_bytes()).hexdigest()==huella
    etiquetas_path=DESTINO/'intervalos_confirmados.json'
    etiquetas=json.loads(etiquetas_path.read_text(encoding='utf-8'))
    etiquetas['ensayos'][nombre]=dict(frecuencia_vfd_hz=60,movimiento_valvula_cronometro_s=movimiento,
        cavitacion_inicio_cronometro_s=inicio,normalidad_retorno_cronometro_s=fin,
        duracion_cronometro_s=duracion,duracion_csv_s=float(a[-1,1]/1e6),
        alineacion='Provisional: marcas manuales; desfase no cuantificado',estado='Evaluación nueva sin reentrenar')
    if solo_normal:
        etiquetas['ensayos'][nombre].update(cavitacion_inicio_cronometro_s=None,
            normalidad_retorno_cronometro_s=None,condicion_reportada='Sin cavitación durante toda la prueba, confirmado por usuario',
            marcas_presion=[dict(tiempo_s=45.12,presion_psi=15),dict(tiempo_s=57.67,presion_psi=20)])
    etiquetas_path.write_text(json.dumps(etiquetas,ensure_ascii=False,indent=2),encoding='utf-8')
    ruta=DESTINO/'pruebas_svm_fijo.json'
    pruebas=json.loads(ruta.read_text(encoding='utf-8')) if ruta.exists() else {}
    pruebas[nombre]=dict(tipo='Nueva prueba con SVM congelado',archivo=nombre,modelo_sha256=huella,
                        duracion_csv_s=float(a[-1,1]/1e6),duracion_cronometro_s=duracion,
                        muestras_faltantes=int(sum(np.diff(a[:,0])-1)),rechazadas=rechazadas,
                        **metricas([r['clase'] for r in registros],[r['prediccion'] for r in registros]),ventanas=registros)
    if solo_normal:
        pruebas[nombre]['tipo']='Sin cavitación: prueba de falsas alarmas'
        pruebas[nombre]['protocolo_especifico']='Ausencia de cavitación confirmada por usuario. Evaluación desde 15 s hasta un segundo antes del fin del cronómetro; incluye movimiento de válvula. Sin sensibilidad calculable por ausencia de positivos reales.'
        pruebas[nombre]['etapas']=[]
        for l,r,etapa in [(15,31.83,'Antes de mover'),(31.83,57.67,'Movimiento progresivo'),(57.67,duracion-1,'Válvula fija')]:
            z=[v for v in registros if l <= (v['inicio_s']+v['fin_s'])/2 < r]
            if z:
                pruebas[nombre]['etapas'].append(dict(etapa=etapa,inicio_s=l,fin_s=r,ventanas=len(z),
                    **metricas([v['clase'] for v in z],[v['prediccion'] for v in z])))
    ruta.write_text(json.dumps(pruebas,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in pruebas[nombre].items() if k!='ventanas'},ensure_ascii=True,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('archivo');p.add_argument('movimiento',type=float)
    p.add_argument('inicio',type=float);p.add_argument('fin',type=float);p.add_argument('duracion',type=float)
    p.add_argument('--solo-normal',action='store_true')
    args=p.parse_args();ejecutar(args.archivo,args.movimiento,args.inicio,args.fin,args.duracion,args.solo_normal)
