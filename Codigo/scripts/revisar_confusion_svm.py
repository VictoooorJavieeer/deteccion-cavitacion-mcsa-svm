"""Comparación descriptiva de errores V3; no ajusta modelos ni umbrales."""
import hashlib
import json
import joblib
import numpy as np
from evaluar_svm import DESTINO

VARIABLES=['Cambio RMS frente a referencia (%)','Curtosis Pearson (sin unidad)',
           'Factor de cresta (sin unidad)','Centroide / Nyquist (sin unidad)',
           'Entropía PSD (sin unidad)','Cambio fracción 100–500 Hz (%)',
           'Cambio fracción 40–80 Hz (puntos porcentuales)',
           'Cambio fracción 500–1500 Hz (puntos porcentuales)']


def ejecutar():
    datos=json.loads((DESTINO/'pruebas_svm_v3_fijo.json').read_text(encoding='utf-8'))
    nombre_c='adc_continuo_20261126_171346_786496';nombre_n='adc_continuo_20261126_172055_577006'
    c,n=datos[nombre_c],datos[nombre_n]
    path=DESTINO/'svm_v3_offline.joblib';sha=hashlib.sha256(path.read_bytes()).hexdigest();modelo=joblib.load(path)['modelo']
    assert c['modelo_sha256']==n['modelo_sha256']==sha
    grupos={'Cavitación confirmada':(nombre_c,[r for r in c['ventanas'] if r['clase']==1]),
            'Normal tras cambiar caudal':(nombre_n,[r for r in n['ventanas'] if r['inicio_s']>=n['tramos'][1][0]]),
            'Normal con falso positivo':(nombre_n,[r for r in n['ventanas'] if r['prediccion']==1])}
    salida=[];puntos=[]
    for grupo,(nombre,rows) in grupos.items():
        x=np.array([r['caracteristicas'] for r in rows]);pred=modelo.predict(x)
        assert pred.tolist()==[r['prediccion'] for r in rows]
        x[:,0]=100*np.expm1(x[:,0]);x[:,5]=100*np.expm1(x[:,5]);x[:,6:8]*=100
        for j,variable in enumerate(VARIABLES):
            q=np.percentile(x[:,j],[10,50,90])
            salida.append(dict(grupo=grupo,variable=variable,n=len(rows),p10=float(q[0]),mediana=float(q[1]),p90=float(q[2]),archivo=nombre))
        for r,v in zip(rows,x):
            puntos.append(dict(grupo=grupo,archivo=nombre,inicio_s=r['inicio_s'],fin_s=r['fin_s'],cambio_rms_pct=float(v[0]),entropia_psd=float(v[4])))
    resultado=dict(metodo='Comparación descriptiva con percentiles 10, 50 y 90; no son intervalos de confianza. Las 16 ventanas de falsos positivos forman parte de las 62 ventanas normales de caudal cambiado; no son una tercera muestra independiente.',
                   modelo_sha256=sha,conclusiones=[
                       'Las dos capturas no tienen muestras perdidas. Las marcas y la referencia inicial se verificaron; las predicciones son reproducibles con la V3 congelada.',
                       'Los intervalos percentiles 10–90 se superponen en las ocho características. Ninguna de esas características, aisladamente, separa esos rangos. Esto no demuestra que toda combinación o toda medición de corriente sea incapaz de distinguir cavitación.',
                       'La referencia normal inicial no describe todos los caudales posteriores. Los cambios normales de operación pueden parecerse a cavitación en las características utilizadas.',
                       'No se ajustó otro modelo, filtro de persistencia ni umbral con estas pruebas. Un ajuste elegido por sus resultados convertiría esas pruebas en datos de desarrollo.',
                       'La V3 continúa como candidata offline. Para una evaluación de cavitación se requiere mantener referencia hidráulica independiente y cubrir condiciones normales de caudal, no solo repetir una misma maniobra.'],
                   resumen=salida,puntos=puntos)
    a=np.array([[r['p10'],r['p90']] for r in salida if r['grupo']=='Cavitación confirmada'])
    b=np.array([[r['p10'],r['p90']] for r in salida if r['grupo']=='Normal tras cambiar caudal'])
    assert np.all(np.maximum(a[:,0],b[:,0])<=np.minimum(a[:,1],b[:,1]))
    (DESTINO/'revision_confusion_v3.json').write_text(json.dumps(resultado,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Verificado: solapamiento descriptivo en las ocho características; sin modificar modelos.')


def incorporar(libro):
    ruta=DESTINO/'revision_confusion_v3.json'
    if not ruta.exists():return
    from openpyxl.styles import Font,Alignment,PatternFill
    from openpyxl.chart import ScatterChart,Series,Reference
    from openpyxl.utils import get_column_letter
    d=json.loads(ruta.read_text(encoding='utf-8'));s=libro.create_sheet('Revisión falsas alarmas',1)
    for texto in ['Revisión descriptiva de confusión: operación normal y cavitación',d['metodo'],*d['conclusiones']]:
        s.append([texto]);s.merge_cells(start_row=s.max_row,start_column=1,end_row=s.max_row,end_column=8);s.row_dimensions[s.max_row].height=65
    s.append(['Condición','Característica y unidad','Ventanas','Percentil 10','Mediana','Percentil 90','Captura de origen']);h=s.max_row
    for r in d['resumen']:s.append([r['grupo'],r['variable'],r['n'],r['p10'],r['mediana'],r['p90'],r['archivo']]);s.row_dimensions[s.max_row].height=55
    datos=libro.create_sheet('Datos revisión V3')
    datos.append(['Condición','Captura','Inicio (s)','Fin (s)','Cambio RMS (%)','Entropía PSD (sin unidad)'])
    grupos=list(dict.fromkeys(p['grupo'] for p in d['puntos']))
    chart=ScatterChart();chart.title='Solapamiento de señales: cada punto es una ventana';chart.x_axis.title='Cambio RMS frente a referencia (%)';chart.y_axis.title='Entropía PSD (sin unidad)';chart.width=27;chart.height=12
    colores=['D52B30','1976D2','8E24AA']
    for grupo,color in zip(grupos,colores):
        inicio=datos.max_row+1
        for r in d['puntos']:
            if r['grupo']==grupo:datos.append([r['grupo'],r['archivo'],r['inicio_s'],r['fin_s'],r['cambio_rms_pct'],r['entropia_psd']])
        fin=datos.max_row
        serie=Series(Reference(datos,min_col=6,min_row=inicio,max_row=fin),Reference(datos,min_col=5,min_row=inicio,max_row=fin),title=grupo)
        serie.graphicalProperties.line.noFill=True;serie.marker.symbol='circle';serie.marker.size=5;serie.marker.graphicalProperties.solidFill=color;serie.marker.graphicalProperties.line.solidFill=color
        chart.series.append(serie)
    s.add_chart(chart,f'A{s.max_row+3}')
    for hoja,header in [(s,h),(datos,1)]:
        hoja.freeze_panes=f'C{header+1}';hoja.sheet_view.showGridLines=False;hoja.sheet_view.zoomScale=80
        for row in hoja:
            for c in row:
                c.font=Font(name='Arial',size=11,color='24364A');c.alignment=Alignment(wrap_text=True,vertical='center')
                if isinstance(c.value,float):c.number_format='0.000'
        for col in range(1,hoja.max_column+1):hoja.column_dimensions[get_column_letter(col)].width=22
        hoja.column_dimensions['A'].width=36;hoja.column_dimensions['B'].width=48
        hoja.row_dimensions[header].height=65
        for c in hoja[header]:c.fill=PatternFill('solid',fgColor='16324F');c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')
    s.column_dimensions['G'].width=48


if __name__=='__main__':ejecutar()
