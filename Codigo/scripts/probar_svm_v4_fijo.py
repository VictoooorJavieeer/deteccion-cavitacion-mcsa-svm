"""Evaluación nueva con candidata V4 congelada, solo corriente."""
from collections import defaultdict
import hashlib
import json
import sys
import joblib
import numpy as np
from evaluar_svm import DESTINO, metricas
from probar_svm_v3_fijo import ejecutar as extraer_ventanas


def ejecutar(nombre):
    desarrollo=json.loads((DESTINO/'evaluacion_svm_v4.json').read_text(encoding='utf-8'))
    if nombre in desarrollo['capturas_fuente']:
        raise ValueError('Esta captura ya se usó para desarrollar V4; no es una prueba nueva.')
    path=DESTINO/'svm_v4_offline.joblib';sha=hashlib.sha256(path.read_bytes()).hexdigest()
    bundle=joblib.load(path)
    if sha!=desarrollo['modelo_v4_sha256']:raise ValueError('La candidata guardada no coincide con la congelada')
    # Reutiliza extracción y calibración exactas de V3, sin ajustar modelo ni scaler.
    extraer_ventanas(nombre)
    e=json.loads((DESTINO/'pruebas_svm_v3_fijo.json').read_text(encoding='utf-8'))[nombre]
    grupos=defaultdict(list)
    for r in e['ventanas']:
        s=int(np.floor(r['inicio_s']))
        if r['fin_s']<s+1:grupos[s].append(r)
    registros=[];rechazados=0
    for segundo,v in sorted(grupos.items()):
        v.sort(key=lambda r:r['inicio_s'])
        if (len(v)<4 or len({r['clase'] for r in v})!=1 or v[-1]['fin_s']-v[0]['inicio_s']<.5 or
                any(b['inicio_s']-a['fin_s']>.3 for a,b in zip(v,v[1:]))):
            rechazados+=1;continue
        pred=bundle['modelo'].predict([r['caracteristicas'] for r in v])
        registros.append(dict(inicio_s=segundo,fin_s=segundo+1,clase=v[0]['clase'],
                              prediccion=int(float(np.mean(pred))>=.5),fraccion_positivos=float(np.mean(pred)),
                              subventanas=len(v),cobertura_s=sum(r['fin_s']-r['inicio_s'] for r in v)))
    if not registros:raise ValueError('No hay segundos de calidad suficiente para evaluar')
    resultado=dict(archivo=nombre,modelo_sha256=sha,duracion_s=e['duracion_s'],
                   calibracion_inicio_s=e['calibracion_inicio_s'],calibracion_fin_s=e['calibracion_fin_s'],
                   muestras_faltantes=e['muestras_faltantes'],bloques_perdidos=e['bloques_perdidos'],
                   segundos_rechazados=rechazados,**metricas([r['clase'] for r in registros],[r['prediccion'] for r in registros]),segundos=registros)
    assert hashlib.sha256(path.read_bytes()).hexdigest()==sha
    destino=DESTINO/'pruebas_svm_v4_fijo.json'
    datos=json.loads(destino.read_text(encoding='utf-8')) if destino.exists() else {}
    datos[nombre]=resultado;destino.write_text(json.dumps(datos,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in resultado.items() if k!='segundos'},ensure_ascii=True,indent=2))


if __name__=='__main__':ejecutar(sys.argv[1])
