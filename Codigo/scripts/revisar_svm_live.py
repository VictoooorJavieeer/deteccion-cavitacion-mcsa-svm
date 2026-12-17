"""Compara el CSV real del observador con etiquetas humanas, sin recalcular predicciones."""
import csv
import json
import sys
from evaluar_svm import ROOT, DESTINO


def ejecutar(nombre):
    carpeta=ROOT/'Registros_Protoboard'
    meta=json.loads((carpeta/f'{nombre}.json').read_text(encoding='utf-8'))
    if not meta.get('cierre_confirmado') or not meta.get('svm_cierre_confirmado'):
        raise ValueError('Captura u observador sin cierre confirmado')
    with (carpeta/f'{nombre}_etiquetas.csv').open(encoding='utf-8',newline='') as f:etiquetas=list(csv.DictReader(f))
    with (carpeta/f'{nombre}_svm_v4_live.csv').open(encoding='utf-8',newline='') as f:observadas=list(csv.DictReader(f))
    tramos=[];abierta=None
    for r in etiquetas:
        if r['evento']=='inicio':
            if abierta:raise ValueError('Etiquetas superpuestas')
            abierta=r
        else:
            if not abierta or abierta['condicion_confirmada']!=r['condicion_confirmada']:raise ValueError('Etiquetas no coinciden')
            if r['motivo']=='sesion_interrumpida_no_validar_fin':raise ValueError('Tramo interrumpido')
            tramos.append((int(abierta['tiempo_csv_us'])/1e6,int(r['tiempo_csv_us'])/1e6,int(r['condicion_confirmada']=='cavitacion')));abierta=None
    if abierta:raise ValueError('Tramo sin cerrar')
    pred=[r for r in observadas if r['inicio_csv_s'] and r['fin_csv_s'] and r['estado_svm'] in ('normal','posible_cavitacion','lecturas_insuficientes')]
    if len({r['inicio_csv_s'] for r in pred})!=len(pred):raise ValueError('Intervalos repetidos')
    if any(r['modelo_sha256']!=meta['svm_modelo_sha256'] for r in pred):raise ValueError('Modelo distinto dentro de la sesión')
    resultados={};detalle=[]
    for margen in (0,2):
        total=dict(tn=0,fp=0,fn=0,tp=0,insuficientes=0,sin_etiqueta=0)
        for r in pred:
            ini,fin=float(r['inicio_csv_s']),float(r['fin_csv_s'])
            clases=[c for l,h,c in tramos if ini>=l+margen and fin<=h-margen]
            if not clases:resultado='Sin etiqueta comparable';total['sin_etiqueta']+=1
            elif r['estado_svm']=='lecturas_insuficientes':resultado='Abstención por calidad';total['insuficientes']+=1
            else:
                k=('tp' if r['estado_svm']=='posible_cavitacion' else 'fn') if clases[0] else ('fp' if r['estado_svm']=='posible_cavitacion' else 'tn')
                total[k]+=1;resultado=k.upper()
            if margen==2:detalle.append(dict(inicio_s=ini,fin_s=fin,estado=r['estado_svm'],resultado=resultado))
        resultados[str(margen)]=total
    comparable=sum(resultados['0'][k] for k in ('tn','fp','fn','tp'))
    e=dict(archivo=nombre,modelo_sha256=meta['svm_modelo_sha256'],muestras=meta['n_recibidas'],bloques_perdidos=meta['bloques_perdidos_esp32'],
           evaluacion_disponible=comparable>0,
           motivo_no_evaluable=None if comparable else ('Sin predicciones: referencia normal cancelada por tramo menor de 9 s' if any(r['estado_svm']=='normal_demasiado_corto' for r in observadas) else 'No hay predicciones comparables con etiquetas'),
           sin_huecos=meta['completa'],tramos=tramos,resultados_por_margen=resultados,predicciones_observadas=detalle)
    path=DESTINO/'evaluacion_svm_en_vivo.json'
    datos=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    datos[nombre]=e;path.write_text(json.dumps(datos,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in e.items() if k!='predicciones_observadas'},ensure_ascii=True,indent=2))


def incorporar(libro):
    path=DESTINO/'evaluacion_svm_en_vivo.json'
    if not path.exists():return
    from openpyxl.styles import Font,Alignment,PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.chart import BarChart,Reference
    datos=json.loads(path.read_text(encoding='utf-8'));s=libro.create_sheet('Evaluación SVM en vivo',1)
    for texto in ['Evaluación de predicciones efectivamente registradas en vivo, sin reconstruir ni reentrenar el modelo.',
                  'Margen 0: segundos completos contenidos en una etiqueta. Margen 2 s: excluye dos segundos de cada borde. Periodos sin etiqueta y abstenciones no son aciertos ni errores.',
                  'Son segundos correlacionados de pocos ensayos y condiciones confirmadas por operador/profesor. No establece fiabilidad general ni autoriza control de bomba.']:
        s.append([texto]);s.merge_cells(start_row=s.max_row,start_column=1,end_row=s.max_row,end_column=10);s.row_dimensions[s.max_row].height=60
    s.append(['Captura','Margen (s)','VN','FP','FN','VP','Abstenciones','Sin etiqueta comparable','Sin huecos CSV','Bloques perdidos','Estado de evaluación']);h=s.max_row
    d=libro.create_sheet('Detalle evaluación en vivo');d.append(['Captura','Inicio (s)','Fin (s)','Predicción registrada','Comparación con margen 2 s'])
    for e in datos.values():
        for margen,t in e['resultados_por_margen'].items():
            disponible=e.get('evaluacion_disponible',sum(t[k] for k in ('tn','fp','fn','tp'))>0)
            s.append([e['archivo'],int(margen),t['tn'] if disponible else None,t['fp'] if disponible else None,t['fn'] if disponible else None,t['tp'] if disponible else None,t['insuficientes'],t['sin_etiqueta'],'Sí' if e['sin_huecos'] else 'No',e['bloques_perdidos'],'Evaluable' if disponible else e.get('motivo_no_evaluable','Sin datos comparables')]);s.row_dimensions[s.max_row].height=65
        for r in e['predicciones_observadas']:d.append([e['archivo'],r['inicio_s'],r['fin_s'],r['estado'],r['resultado']])
    ch=BarChart();ch.title='Comparación del registro en vivo por margen';ch.y_axis.title='Segundos';ch.x_axis.title='Margen de exclusión (s)'
    ch.add_data(Reference(s,min_col=3,max_col=6,min_row=h,max_row=s.max_row),titles_from_data=True);ch.set_categories(Reference(s,min_col=2,min_row=h+1,max_row=s.max_row));ch.width=26;ch.height=10;s.add_chart(ch,f'A{s.max_row+3}')
    for hoja,header in [(s,h),(d,1)]:
        hoja.sheet_view.showGridLines=False;hoja.freeze_panes=f'C{header+1}'
        for col in range(1,hoja.max_column+1):hoja.column_dimensions[get_column_letter(col)].width=22
        hoja.column_dimensions['A'].width=48
        for row in hoja:
            for c in row:c.font=Font(name='Arial',size=11,color='24364A');c.alignment=Alignment(wrap_text=True,vertical='center')
        hoja.row_dimensions[header].height=75
        for c in hoja[header]:c.fill=PatternFill('solid',fgColor='16324F');c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')


if __name__=='__main__':ejecutar(sys.argv[1])
