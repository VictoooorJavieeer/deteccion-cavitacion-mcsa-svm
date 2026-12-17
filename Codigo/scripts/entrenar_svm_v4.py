"""SVM temporal de corriente, candidata offline. No cambia placa ni mandos."""
from collections import defaultdict
import hashlib
import json
import joblib
import numpy as np
from evaluar_svm import DESTINO, modelo, metricas


def ejecutar():
    previo=DESTINO/'svm_v3_offline.joblib';sha=hashlib.sha256(previo.read_bytes()).hexdigest()
    d=json.loads((DESTINO/'evaluacion_svm_v3.json').read_text(encoding='utf-8'))
    filas=[dict(r) for r in d['ventanas']]
    for nombre,e in json.loads((DESTINO/'pruebas_svm_v3_fijo.json').read_text(encoding='utf-8')).items():
        filas.extend(dict(r,archivo=nombre) for r in e['ventanas'])
    claves=[(r['archivo'],r['inicio_s']) for r in filas]
    if len(set(claves))!=len(claves):raise ValueError('Ventanas duplicadas')
    bins=defaultdict(list)
    for r in filas:
        segundo=int(np.floor(r['inicio_s']))
        if r['fin_s']<segundo+1:
            bins[(r['archivo'],segundo)].append(r)
    registros=[];excluidos=0;subventanas_por_segundo=[]
    for (archivo,segundo),v in sorted(bins.items()):
        v.sort(key=lambda r:r['inicio_s'])
        if (len(v)<4 or len({r['clase'] for r in v})!=1 or
                v[-1]['fin_s']-v[0]['inicio_s']<.5 or
                any(b['inicio_s']-a['fin_s']>.3 for a,b in zip(v,v[1:]))):
            excluidos+=1;continue
        x=np.array([r['caracteristicas'] for r in v])
        registros.append(dict(archivo=archivo,inicio_s=segundo,fin_s=segundo+1,clase=v[0]['clase'],
                              subventanas=len(v),cobertura_s=sum(r['fin_s']-r['inicio_s'] for r in v),
                              caracteristicas=np.r_[np.mean(x,axis=0),np.std(x,axis=0)].tolist()))
        subventanas_por_segundo.append(x)
    x=np.array([r['caracteristicas'] for r in registros]);y=np.array([r['clase'] for r in registros]);g=np.array([r['archivo'] for r in registros])
    nombres=sorted(set(g));pred=np.full(len(y),-1);pred_base=np.full(len(y),-1);comparaciones=[]
    for nombre in nombres:
        test=g==nombre;train=~test
        if len(np.unique(y[train]))!=2:raise ValueError('Entrenamiento sin ambas condiciones')
        m=modelo().fit(x[train],y[train]);pred[test]=m.predict(x[test])
        # Comparador con las mismas subventanas y capturas: V3 refitada sin la captura evaluada,
        # decisión por mayoría de subventanas. No se usa V3 congelada entrenada con estas capturas.
        bx=np.concatenate([v for v,t in zip(subventanas_por_segundo,train) if t])
        by=np.concatenate([np.full(len(v),clase) for v,clase,t in zip(subventanas_por_segundo,y,train) if t])
        base=modelo().fit(bx,by)
        for i in np.flatnonzero(test):pred_base[i]=int(np.mean(base.predict(subventanas_por_segundo[i]))>=.5)
        comparaciones.append(dict(archivo=nombre,segundos=len(y[test]),comparador_ventanas_cortas=metricas(y[test],pred_base[test]),**metricas(y[test],pred[test])))
    for r,p,b in zip(registros,pred,pred_base):
        r['prediccion_fuera_de_captura']=int(p);r['comparador_ventanas_cortas']=int(b)
    final=modelo().fit(x,y)
    # Elección de desarrollo explícita, que deberá comprobarse en ensayos nuevos.
    bx=np.concatenate(subventanas_por_segundo)
    by=np.concatenate([np.full(len(v),clase) for v,clase in zip(subventanas_por_segundo,y)])
    final_corto=modelo().fit(bx,by)
    features=['media_'+f for f in d['caracteristicas']]+['variabilidad_'+f for f in d['caracteristicas']]
    joblib.dump(dict(version=4,modelo=final_corto,caracteristicas=d['caracteristicas'],requiere_referencia_normal_previa=True,
                    estrategia='mayoria_por_segundo',umbral_fraccion_positivos=.5,
                    ventana_temporal_s=1,min_subventanas=4,min_extension_s=.5,max_hueco_entre_subventanas_s=.3),DESTINO/'svm_v4_offline.joblib')
    resultado=dict(version=4,solo_corriente=True,protocolo='Dos enfoques de desarrollo: SVM con media y desviación de ocho características por segundo, y SVM de ventanas cortas con mayoría por segundo. Ambos RBF C=1 gamma=scale balanceados; scaler ajustado solo en entrenamiento. Referencia normal previa por sesión. Al menos cuatro subventanas de 512 muestras por segundo, extensión ≥0,5 s y separación máxima 0,3 s. Sin rellenar lecturas. Se selecciona mayoría por segundo, con fracción positiva ≥0,5, por su desempeño de desarrollo; no es un resultado de validación independiente.',
                   limitaciones=['Todas las capturas existentes se consideran ahora de desarrollo. Las dos pruebas posteriores de V3 también se incorporaron; ya no serán pruebas independientes de V4.',
                                 'Evaluación por captura completa excluida, con referencia normal previa de cada sesión y separada de los segundos evaluados.',
                                 'Selección temporal y características definidas para esta candidata; no se ajustaron hiperparámetros según resultados de evaluación.',
                                 'La agrupación y el filtrado dejan fuera capturas o intervalos con datos insuficientes. Los resultados se refieren solo a los segundos aceptados.',
                                 'Segundos de la misma captura están correlacionados. No representan ensayos independientes ni validación de seguridad.',
                                 'No modifica panel, firmware, LED ni J4. Debe comprobarse con las dos pruebas nuevas acordadas, sin reajustar antes el modelo.'],
                   features=features,sha256_v3=sha,capturas_fuente=sorted(set(r['archivo'] for r in filas)),
                   capturas_evaluadas=nombres,capturas_sin_segundos_validos=sorted(set(r['archivo'] for r in filas)-set(nombres)),
                   segundos_excluidos_por_calidad=excluidos,resumen=metricas(y,pred),comparador_mismos_segundos=metricas(y,pred_base),
                   candidata_seleccionada='ventanas_cortas_mayoria_por_segundo',resumen_candidata=metricas(y,pred_base),
                   modelo_v4_sha256=hashlib.sha256((DESTINO/'svm_v4_offline.joblib').read_bytes()).hexdigest(),comparaciones=comparaciones,segundos=registros)
    (DESTINO/'evaluacion_svm_v4.json').write_text(json.dumps(resultado,ensure_ascii=False,indent=2),encoding='utf-8')
    assert hashlib.sha256(previo.read_bytes()).hexdigest()==sha
    print(json.dumps({k:v for k,v in resultado.items() if k not in ('segundos','features')},ensure_ascii=True,indent=2))


def incorporar(libro):
    path=DESTINO/'evaluacion_svm_v4.json'
    if not path.exists():return
    from openpyxl.styles import Font,Alignment,PatternFill
    from openpyxl.chart import BarChart,Reference
    from openpyxl.utils import get_column_letter
    d=json.loads(path.read_text(encoding='utf-8'));s=libro.create_sheet('SVM V4 solo corriente',1)
    for texto in ['V4: entrenamiento temporal usando solamente corriente del SCT',d['protocolo'],*d['limitaciones'],
                  f"Fuentes: {len(d['capturas_fuente'])} capturas; {len(d['capturas_evaluadas'])} con segundos evaluables; {d['segundos_excluidos_por_calidad']} intervalos de un segundo descartados. Sin segundos válidos: {d['capturas_sin_segundos_validos']}."]:
        s.append([texto]);s.merge_cells(start_row=s.max_row,start_column=1,end_row=s.max_row,end_column=9);s.row_dimensions[s.max_row].height=60
    s.append(['Captura','Segundos válidos','VN','FP','FN','VP','Exactitud por segundo','Sensibilidad','Especificidad']);h=s.max_row
    for e in d['comparaciones']:
        m=e['comparador_ventanas_cortas']
        s.append([e['archivo'],e['segundos'],m['tn'],m['fp'],m['fn'],m['tp'],m['exactitud'],m['sensibilidad'],m['especificidad']]);s.row_dimensions[s.max_row].height=55
    m=d['resumen'];s.append(['Media y variabilidad temporal: enfoque no seleccionado',len(d['segundos']),m['tn'],m['fp'],m['fn'],m['tp'],m['exactitud'],m['sensibilidad'],m['especificidad']])
    m=d['comparador_mismos_segundos'];s.append(['Candidata V4 seleccionada: ventanas cortas y mayoría por segundo',len(d['segundos']),m['tn'],m['fp'],m['fn'],m['tp'],m['exactitud'],m['sensibilidad'],m['especificidad']]);s.row_dimensions[s.max_row].height=70
    for row in range(h+1,s.max_row+1):
        for c in (7,8,9):s.cell(row,c).number_format='0.0%'
    ch=BarChart();ch.title='Errores por captura: evaluación de desarrollo';ch.y_axis.title='Segundos evaluados';ch.x_axis.title='Captura'
    ch.add_data(Reference(s,min_col=4,max_col=5,min_row=h,max_row=h+len(d['comparaciones'])),titles_from_data=True);ch.set_categories(Reference(s,min_col=1,min_row=h+1,max_row=h+len(d['comparaciones'])));ch.width=28;ch.height=11;s.add_chart(ch,f'A{s.max_row+3}')
    detalle=libro.create_sheet('Segundos SVM V4')
    detalle.append(['Captura','Inicio (s)','Fin (s)','Condición humana (0 normal; 1 cavitación)','Predicción candidata V4 fuera de captura','Subventanas aceptadas','Cobertura real (s)',*d['features']])
    for r in d['segundos']:detalle.append([r['archivo'],r['inicio_s'],r['fin_s'],r['clase'],r['comparador_ventanas_cortas'],r['subventanas'],r['cobertura_s'],*r['caracteristicas']])
    for hoja,header in [(s,h),(detalle,1)]:
        hoja.sheet_view.showGridLines=False;hoja.freeze_panes=f'C{header+1}';hoja.sheet_view.zoomScale=80
        for col in range(1,hoja.max_column+1):hoja.column_dimensions[get_column_letter(col)].width=22
        hoja.column_dimensions['A'].width=48
        for row in hoja:
            for c in row:c.font=Font(name='Arial',size=11,color='24364A');c.alignment=Alignment(wrap_text=True,vertical='center')
        hoja.row_dimensions[header].height=85
        for c in hoja[header]:c.fill=PatternFill('solid',fgColor='16324F');c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')
    nuevas=DESTINO/'pruebas_svm_v4_fijo.json'
    if nuevas.exists():
        pruebas=json.loads(nuevas.read_text(encoding='utf-8'))
        s=libro.create_sheet('Pruebas nuevas V4',1)
        s.append(['V4 congelada: solo corriente SCT, referencia normal previa y mayoría por segundo. Sin reentrenar. Resultados por segundos válidos; no equivalen a tasa de éxito por ensayo.'])
        s.merge_cells('A1:J1');s.row_dimensions[1].height=60
        s.append(['Captura','VN','FP','FN','VP','Sensibilidad','Especificidad','Muestras faltantes','Bloques perdidos','Segundos descartados'])
        detalle=libro.create_sheet('Predicciones V4 nuevas')
        detalle.append(['Captura','Inicio (s)','Fin (s)','Clase humana (0/1)','Predicción V4 (0/1)','Fracción de subventanas positivas','Subventanas','Cobertura real (s)'])
        for e in pruebas.values():
            s.append([e['archivo'],e['tn'],e['fp'],e['fn'],e['tp'],e['sensibilidad'],e['especificidad'],e['muestras_faltantes'],e['bloques_perdidos'],e['segundos_rechazados']])
            for col in (6,7):s.cell(s.max_row,col).number_format='0.0%'
            for r in e['segundos']:detalle.append([e['archivo'],r['inicio_s'],r['fin_s'],r['clase'],r['prediccion'],r['fraccion_positivos'],r['subventanas'],r['cobertura_s']])
        fin=s.max_row
        for e in pruebas.values():
            s.append([f"{e['archivo']}: referencia normal de {e['calibracion_inicio_s']:.2f} a {e['calibracion_fin_s']:.2f} s; duración CSV {e['duracion_s']:.2f} s. SHA256: {e['modelo_sha256']}. Sensibilidad vacía cuando no hay cavitación etiquetada."])
            s.merge_cells(start_row=s.max_row,start_column=1,end_row=s.max_row,end_column=10);s.row_dimensions[s.max_row].height=65
        graf=BarChart();graf.title='Comprobación V4 congelada';graf.y_axis.title='Segundos válidos';graf.x_axis.title='Captura'
        graf.add_data(Reference(s,min_col=2,max_col=5,min_row=2,max_row=fin),titles_from_data=True);graf.set_categories(Reference(s,min_col=1,min_row=3,max_row=fin));graf.width=26;graf.height=10;s.add_chart(graf,f'A{s.max_row+3}')
        for tab,header in [(s,2),(detalle,1)]:
            tab.sheet_view.showGridLines=False;tab.freeze_panes=f'B{header+1}'
            for col in range(1,tab.max_column+1):tab.column_dimensions[get_column_letter(col)].width=22
            tab.column_dimensions['A'].width=48
            for row in tab:
                for c in row:c.font=Font(name='Arial',size=11,color='24364A');c.alignment=Alignment(wrap_text=True,vertical='center')
            tab.row_dimensions[header].height=75
            for c in tab[header]:c.fill=PatternFill('solid',fgColor='16324F');c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')
        for row in range(3,fin+1):s.row_dimensions[row].height=55


if __name__=='__main__':ejecutar()
