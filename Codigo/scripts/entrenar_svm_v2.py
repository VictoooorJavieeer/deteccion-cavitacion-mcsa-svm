"""Segunda versión offline. Validación de desarrollo por captura completa."""
import hashlib
import json
from pathlib import Path
import joblib
import numpy as np
from evaluar_svm import ROOT, DESTINO, modelo, metricas
from analizar_adc import procesar, NOMBRES
from filtro_visual import espectro_temporal


def ejecutar():
    anterior=DESTINO/'svm_preliminar_offline.joblib'
    huella=hashlib.sha256(anterior.read_bytes()).hexdigest()
    v1=joblib.load(anterior)
    inicial=json.loads((DESTINO/'evaluacion_svm.json').read_text(encoding='utf-8'))
    registros=[dict(r) for r in inicial['ventanas']]
    entrenados_v1={r['archivo'] for r in registros if r['grupo']<3}
    for e in json.loads((DESTINO/'pruebas_svm_fijo.json').read_text(encoding='utf-8')).values():
        registros.extend(dict(r) for r in e['ventanas'])
    video=json.loads((DESTINO/'revision_video/predicciones_sin_etiqueta.json').read_text(encoding='utf-8'))
    if not video['condicion_real'].startswith('Sin cavitación'):
        raise ValueError('Falta confirmación de condición del ensayo del video.')
    nombre=video['archivo']
    a=np.loadtxt(ROOT/'Registros_Protoboard'/f'{nombre}.csv',delimiter=',',skiprows=1,usecols=range(5))
    a[:,1]-=a[0,1]
    for r in video['ventanas']:
        k=np.searchsorted(a[:,1],r['inicio_s']*1e6-.1)
        v=a[k:k+512]
        if len(v)!=512 or abs(v[0,1]/1e6-r['inicio_s'])>1e-6:
            raise ValueError('Segmento del video no coincide con el CSV')
        res,_=espectro_temporal(v,procesar,True)
        if res is None:raise ValueError('Segmento antes válido ahora no válido')
        registros.append(dict(archivo=nombre,inicio_s=r['inicio_s'],fin_s=r['fin_s'],clase=0,caracteristicas=list(map(float,res[4]))))
    claves=[(r['archivo'],r['inicio_s']) for r in registros]
    if len(set(claves))!=len(claves):raise ValueError('Ventanas duplicadas')
    x=np.array([r['caracteristicas'] for r in registros]);y=np.array([r['clase'] for r in registros])
    grupos=np.array([r['archivo'] for r in registros]);nombres=sorted(set(grupos))
    pred=np.full(len(y),-1);comparaciones=[]
    for nombre in nombres:
        test=grupos==nombre;train=~test
        assert not set(grupos[test])&set(grupos[train])
        if len(np.unique(y[train]))!=2:raise ValueError('Entrenamiento sin ambas clases')
        m=modelo().fit(x[train],y[train]);pred[test]=m.predict(x[test])
        base=v1.predict(x[test]) if nombre not in entrenados_v1 else None
        comparaciones.append(dict(archivo=nombre,normal=int(sum(y[test]==0)),cavitacion=int(sum(y[test]==1)),
                                  v2=metricas(y[test],pred[test]),v1=metricas(y[test],base) if base is not None else None))
    comparables=~np.isin(grupos,list(entrenados_v1))
    resumen=dict(v1=metricas(y[comparables],v1.predict(x[comparables])),v2=metricas(y[comparables],pred[comparables]))
    final=modelo().fit(x,y)
    joblib.dump(final,DESTINO/'svm_v2_offline.joblib')
    for r,p in zip(registros,pred):
        r.pop('grupo',None);r.pop('resultado',None)
        r['prediccion_v2_fuera_de_captura']=int(p)
    datos=dict(version=2,modelo_v1_sha256=huella,modelo_v2_sha256=hashlib.sha256((DESTINO/'svm_v2_offline.joblib').read_bytes()).hexdigest(),
               protocolo='Mismas ocho características y SVM RBF C=1 gamma=scale con clases balanceadas. Se amplían los ejemplos normales y de cavitación. Por cada captura evaluada se entrenan scaler y SVM exclusivamente con las otras capturas. Sin ajuste de hiperparámetros.',
               limitaciones=['Evaluación de desarrollo: las capturas ya se inspeccionaron. No constituye prueba prospectiva ni validación de seguridad.',
                             'Comparación agregada solo en capturas no usadas para entrenar V1. V2 se evalúa excluyendo cada captura completa. V1 permanece congelado.',
                             'No se calcula intervalo de confianza por ventanas: segmentos de una misma captura están correlacionados.',
                             'Datos solo a 60 Hz y etiquetas humanas; se conservan incertidumbres temporales y exclusión de lecturas incompletas.',
                             'V2 final entrenado con todos estos ejemplos; su próximo examen debe ser una captura nueva sin reajustar el modelo.',
                             'Ninguna versión controla LED, J4 ni VFD.'],
               caracteristicas=NOMBRES,comparaciones=comparaciones,resumen_comparable=resumen,ventanas=registros)
    (DESTINO/'evaluacion_svm_v2.json').write_text(json.dumps(datos,ensure_ascii=False,indent=2),encoding='utf-8')
    assert hashlib.sha256(anterior.read_bytes()).hexdigest()==huella
    print(json.dumps(dict(capturas=len(nombres),ventanas=len(registros),resumen=resumen,por_captura=comparaciones),ensure_ascii=True,indent=2))


def incorporar(libro):
    ruta=DESTINO/'evaluacion_svm_v2.json'
    if not ruta.exists():return
    from openpyxl.styles import Font,Alignment,PatternFill
    from openpyxl.chart import BarChart,Reference
    from openpyxl.utils import get_column_letter
    d=json.loads(ruta.read_text(encoding='utf-8'))
    s=libro.create_sheet('Comparación SVM V2',1)
    for texto in ['Comparación de desarrollo: V1 congelado y V2 con más condiciones normales',
                  'V2 es candidata offline, no reemplaza automáticamente V1: reduce falsas alarmas, pero aumenta cavitación no detectada en esta comparación. Mayor exactitud global no implica mejor protección.',
                  d['protocolo'],*d['limitaciones']]:
        s.append([texto]);s.merge_cells(start_row=s.max_row,start_column=1,end_row=s.max_row,end_column=11);s.row_dimensions[s.max_row].height=55
    s.append(['Modelo','VN','FP','FN','VP','Exactitud por ventana','Sensibilidad','Especificidad'])
    h=s.max_row
    for nombre in ('v1','v2'):
        m=d['resumen_comparable'][nombre]
        s.append([nombre.upper(),m['tn'],m['fp'],m['fn'],m['tp'],m['exactitud'],m['sensibilidad'],m['especificidad']])
        for col in (6,7,8):s.cell(s.max_row,col).number_format='0.0%'
    s.append([])
    s.append(['Captura','Normales','Cavitación','FP V1','FN V1','Exactitud V1','FP V2','FN V2','Exactitud V2','Sensibilidad V2','Especificidad V2'])
    h2=s.max_row
    for e in d['comparaciones']:
        b=e['v1'];m=e['v2']
        s.append([e['archivo'],e['normal'],e['cavitacion'],b['fp'] if b else None,b['fn'] if b else None,b['exactitud'] if b else None,m['fp'],m['fn'],m['exactitud'],m['sensibilidad'],m['especificidad']])
        for col in (6,9,10,11):s.cell(s.max_row,col).number_format='0.0%'
    s.append(['V1 en blanco: esa captura formó parte de su entrenamiento; no se presenta como evaluación independiente.'])
    s.merge_cells(start_row=s.max_row,start_column=1,end_row=s.max_row,end_column=11);s.row_dimensions[s.max_row].height=45
    ch=BarChart();ch.title='Mismas capturas comparables: errores por ventana';ch.y_axis.title='Ventanas';ch.x_axis.title='Modelo'
    ch.add_data(Reference(s,min_col=3,max_col=4,min_row=h,max_row=h+2),titles_from_data=True)
    ch.set_categories(Reference(s,min_col=1,min_row=h+1,max_row=h+2));ch.width=26;ch.height=10
    s.add_chart(ch,f'A{s.max_row+2}')
    detalle=libro.create_sheet('Ventanas SVM V2')
    detalle.append(['Captura','Inicio (s)','Fin (s)','Clase humana (0 normal; 1 cavitación)','Predicción V2 fuera de captura',*d['caracteristicas']])
    for r in d['ventanas']:detalle.append([r['archivo'],r['inicio_s'],r['fin_s'],r['clase'],r['prediccion_v2_fuera_de_captura'],*r['caracteristicas']])
    for hoja in (s,detalle):
        hoja.sheet_view.showGridLines=False;hoja.sheet_view.zoomScale=80
        hoja.freeze_panes=f'B{h2+1}' if hoja==s else 'B2'
        for row in hoja:
            for c in row:c.font=Font(name='Arial',size=11,color='24364A');c.alignment=Alignment(wrap_text=True,vertical='center')
        for col in range(1,hoja.max_column+1):hoja.column_dimensions[get_column_letter(col)].width=20
        hoja.column_dimensions['A'].width=48
        for j in ([h,h2] if hoja==s else [1]):
            hoja.row_dimensions[j].height=75
            for c in hoja[j]:c.fill=PatternFill('solid',fgColor='16324F');c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')
    for row in range(h2+1,h2+1+len(d['comparaciones'])):s.row_dimensions[row].height=56
    nuevas=DESTINO/'pruebas_svm_v2_fijo.json'
    if nuevas.exists():
        fijos=json.loads(nuevas.read_text(encoding='utf-8'))
        base=json.loads((DESTINO/'pruebas_svm_fijo.json').read_text(encoding='utf-8'))
        hoja=libro.create_sheet('Pruebas nuevas SVM',1)
        hoja.append(['Ensayos posteriores con V1 y V2 congelados, sin reentrenar. Métricas por ventana válida, no por ensayo. Ventanas correlacionadas y datos ausentes limitan la interpretación.'])
        hoja.merge_cells('A1:J1');hoja.row_dimensions[1].height=60
        hoja.append(['Captura','Modelo','VN','FP','FN','VP','Sensibilidad','Especificidad','Muestras faltantes','Ventanas rechazadas'])
        for nombre,e in fijos.items():
            for version,m in [('V1',base[nombre]),('V2',e)]:
                hoja.append([nombre,version,m['tn'],m['fp'],m['fn'],m['tp'],m['sensibilidad'],m['especificidad'],base[nombre]['muestras_faltantes'],base[nombre]['rechazadas']])
                for col in (7,8):hoja.cell(hoja.max_row,col).number_format='0.0%'
        hoja.freeze_panes='C3';hoja.sheet_view.showGridLines=False
        for col in range(1,11):hoja.column_dimensions[get_column_letter(col)].width=22
        hoja.column_dimensions['A'].width=48
        for row in hoja:
            for c in row:c.font=Font(name='Arial',size=11,color='24364A');c.alignment=Alignment(wrap_text=True,vertical='center')
        for row in range(2,hoja.max_row+1):hoja.row_dimensions[row].height=60
        for c in hoja[2]:c.fill=PatternFill('solid',fgColor='16324F');c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')


if __name__=='__main__':ejecutar()
