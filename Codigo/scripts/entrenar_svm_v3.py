"""Candidata offline con referencia normal previa por sesión, sin mando de hardware."""
import csv
import hashlib
import json
from pathlib import Path
import joblib
import numpy as np
from evaluar_svm import ROOT, DESTINO, modelo, metricas
from analizar_adc import procesar
from filtro_visual import espectro_temporal

FEATURES=['log_RMS_sobre_referencia','curtosis_Pearson','factor_cresta',
          'centroide_fraccion_Nyquist','entropia_PSD','log_fraccion_100_500_sobre_referencia',
          'fraccion_40_80_menos_referencia','fraccion_500_1500_menos_referencia']


def vector(res):
    f,amp,fp,psd,original=res
    potencia=float(psd.sum())
    if potencia<=0 or original[0]<=0:return None
    bandas=[float(psd[(fp>=a)&(fp<b)].sum()/potencia) for a,b in [(100,500),(40,80),(500,1500)]]
    return np.array([original[0],original[2],original[3],original[5]/fp[-1],original[6],*bandas])


def normalizar(v,base):
    out=v.copy()
    out[0]=np.log(v[0]/base[0])
    out[5]=np.log(max(v[5],1e-12)/max(base[5],1e-12))
    out[6:8]-=base[6:8]
    return out.tolist()


def ejecutar():
    carpeta=ROOT/'Registros_Protoboard'
    anteriores={v:hashlib.sha256((DESTINO/f).read_bytes()).hexdigest() for v,f in [('v1','svm_preliminar_offline.joblib'),('v2','svm_v2_offline.joblib')]}
    registros=[];sesiones=[];exclusiones=[]
    normales_manuales={'adc_continuo_20261124_173302_420576':73.26,
                       'adc_continuo_20261124_175016_583877':58.746292}
    fuentes=[(p,p.name.removesuffix('_etiquetas.csv')) for p in sorted(carpeta.glob('*_etiquetas.csv'))]
    fuentes.extend((None,n) for n in normales_manuales)
    for etiquetas,nombre in fuentes:
        meta=json.loads((carpeta/f'{nombre}.json').read_text(encoding='utf-8'))
        if not meta.get('cierre_confirmado'):
            exclusiones.append(nombre+': captura sin cierre');continue
        if etiquetas:
            with etiquetas.open(encoding='utf-8',newline='') as f:marcas=list(csv.DictReader(f))
        else:
            marcas=[]
        tramos=[];abierta=None
        for m in marcas:
            if m['evento']=='inicio':
                if abierta:raise ValueError('Tramos superpuestos')
                abierta=m
            elif abierta:
                if abierta['condicion_confirmada']!=m['condicion_confirmada']:raise ValueError('Condiciones no coinciden')
                if m['motivo']!='sesion_interrumpida_no_validar_fin':
                    tramos.append((int(abierta['tiempo_csv_us'])/1e6,int(m['tiempo_csv_us'])/1e6,int(m['condicion_confirmada']=='cavitacion')))
                abierta=None
        if etiquetas is None:
            # Ausencia de cavitación de toda la sesión confirmada explícitamente por usuario.
            # Se conserva la exclusión del arranque (15 s) usada en sus evaluaciones previas.
            tramos=[(15,normales_manuales[nombre]-1,0)]
        if abierta or not tramos or tramos[0][2]!=0 or tramos[0][1]-tramos[0][0]<9:
            exclusiones.append(nombre+': falta tramo normal inicial cerrado de al menos 9 s');continue
        a=np.loadtxt(carpeta/f'{nombre}.csv',delimiter=',',skiprows=1,usecols=range(5))
        cal_inicio=tramos[0][0]+2;cal_fin=cal_inicio+5
        calibracion=[];evaluables=[];rechazadas=0
        for ini,fin,clase in tramos:
            z=a[(a[:,1]>=(ini+2)*1e6)&(a[:,1]<(fin-2)*1e6)]
            for k in range(0,len(z)-511,512):
                v=z[k:k+512]
                res,_=espectro_temporal(v,procesar,True)
                if res is None or not np.all((v[:,2:4]>4)&(v[:,2:4]<4091)):
                    rechazadas+=1;continue
                vec=vector(res)
                if vec is None or not np.all(np.isfinite(vec)):
                    rechazadas+=1;continue
                inicio,final=v[[0,-1],1]/1e6
                if inicio>=cal_inicio and final<cal_fin:
                    assert clase==0
                    calibracion.append(vec)
                elif inicio>=cal_fin:
                    evaluables.append((float(inicio),float(final),clase,vec,res[4]))
        if len(calibracion)<5 or not evaluables:
            exclusiones.append(nombre+': calibración normal insuficiente o sin ventanas posteriores');continue
        base=np.median(calibracion,axis=0)
        for ini,fin,clase,vec,original in evaluables:
            registros.append(dict(archivo=nombre,inicio_s=ini,fin_s=fin,clase=clase,
                                  caracteristicas=normalizar(vec,base),caracteristicas_v1=list(map(float,original))))
        sesiones.append(dict(archivo=nombre,calibracion_inicio_s=cal_inicio,calibracion_fin_s=cal_fin,
                             ventanas_calibracion=len(calibracion),referencia=base.tolist(),evaluables=len(evaluables),rechazadas=rechazadas))
    x=np.array([r['caracteristicas'] for r in registros]);y=np.array([r['clase'] for r in registros]);g=np.array([r['archivo'] for r in registros])
    nombres=sorted(set(g));pred=np.full(len(y),-1);comparaciones=[]
    v1=joblib.load(DESTINO/'svm_preliminar_offline.joblib');v2=joblib.load(DESTINO/'svm_v2_offline.joblib')
    for nombre in nombres:
        test=g==nombre;train=~test
        if len(np.unique(y[train]))!=2:raise ValueError('Faltan condiciones en entrenamiento')
        m=modelo().fit(x[train],y[train]);pred[test]=m.predict(x[test])
        orig=[r['caracteristicas_v1'] for r in registros if r['archivo']==nombre]
        comparaciones.append(dict(archivo=nombre,v1=metricas(y[test],v1.predict(orig)),v2=metricas(y[test],v2.predict(orig)),v3=metricas(y[test],pred[test])))
    # Los modelos previos ya usaron la captura antigua de botones: excluirla del total comparable.
    entrenadas_antes={'adc_continuo_20261124_180252_915921',*normales_manuales}
    comparable=~np.isin(g,list(entrenadas_antes))
    orig=[r['caracteristicas_v1'] for r in registros if r['archivo'] not in entrenadas_antes]
    resumen=dict(v1=metricas(y[comparable],v1.predict(orig)),v2=metricas(y[comparable],v2.predict(orig)),v3=metricas(y[comparable],pred[comparable]))
    for r,p in zip(registros,pred):r['prediccion_v3_fuera_de_captura']=int(p)
    final=modelo().fit(x,y)
    joblib.dump(dict(modelo=final,caracteristicas=FEATURES,requiere_referencia_normal_previa=True,version=3),DESTINO/'svm_v3_offline.joblib')
    resultado=dict(version=3,protocolo='SVM RBF C=1 gamma=scale balanceado, sin búsqueda de hiperparámetros. Referencia por captura: mediana de características de cinco segundos normales confirmados, desde dos segundos después de iniciar la primera etiqueta. Calibración excluida de evaluación. Ventanas 512, sin solapamiento, margen 2 s y control de calidad temporal. Evaluación deja fuera cada captura completa, ajustando scaler/SVM solo con las restantes.',
                   limitaciones=['Desarrollo retrospectivo, no validación independiente. Diseño motivado por los errores ya observados.',
                                 'Requiere referencia normal confirmada antes de clasificar cada sesión. Los datos normales de calibración de la captura evaluada se usan únicamente para esa referencia local; no para ajustar SVM ni scaler.',
                                 'V2 ya usó la captura antigua de botones y los dos ensayos normales de caudal. Las tres se excluyen del resumen comparable de modelos congelados. Se mantienen en la evaluación V3 por captura completa y en su resumen global para no ocultar falsas alarmas.',
                                 'No modifica panel, LED ni J4. No diagnostica por sí solo cavitación ni sustituye verificación hidráulica.',
                                 'Los ensayos cortos tras excluir calibración y bordes aportan pocas ventanas. Una ventana no equivale a un ensayo independiente.'],
                   modelos_previos_sha256=anteriores,caracteristicas=FEATURES,sesiones=sesiones,exclusiones=exclusiones,
                   comparaciones=comparaciones,resumen_comparable=resumen,resumen_global_v3=metricas(y,pred),ventanas=registros)
    (DESTINO/'evaluacion_svm_v3.json').write_text(json.dumps(resultado,ensure_ascii=False,indent=2),encoding='utf-8')
    for v,f in [('v1','svm_preliminar_offline.joblib'),('v2','svm_v2_offline.joblib')]:assert hashlib.sha256((DESTINO/f).read_bytes()).hexdigest()==anteriores[v]
    print(json.dumps(dict(sesiones=sesiones,exclusiones=exclusiones,resumen=resumen,por_captura=comparaciones),ensure_ascii=True,indent=2))


def incorporar(libro):
    ruta=DESTINO/'evaluacion_svm_v3.json'
    if not ruta.exists():return
    from openpyxl.styles import Font,Alignment,PatternFill
    from openpyxl.chart import BarChart,Reference
    from openpyxl.utils import get_column_letter
    d=json.loads(ruta.read_text(encoding='utf-8'));s=libro.create_sheet('Candidata SVM V3',1)
    for texto in ['V3: características relativas a referencia normal previa. Evaluación de desarrollo, sin control de bomba.',d['protocolo'],*d['limitaciones'],*d['exclusiones']]:
        s.append([texto]);s.merge_cells(start_row=s.max_row,start_column=1,end_row=s.max_row,end_column=10);s.row_dimensions[s.max_row].height=60
    s.append(['Modelo','VN','FP','FN','VP','Exactitud por ventana','Sensibilidad','Especificidad']);h=s.max_row
    for v in ('v1','v2','v3'):
        m=d['resumen_comparable'][v];s.append([v.upper(),m['tn'],m['fp'],m['fn'],m['tp'],m['exactitud'],m['sensibilidad'],m['especificidad']])
        for c in (6,7,8):s.cell(s.max_row,c).number_format='0.0%'
    s.append([])
    s.append(['V3: todas las capturas de desarrollo, incluyendo caudales normales difíciles','VN','FP','FN','VP','Exactitud por ventana','Sensibilidad','Especificidad'])
    hall=s.max_row
    m=d['resumen_global_v3'];s.append(['V3 global',m['tn'],m['fp'],m['fn'],m['tp'],m['exactitud'],m['sensibilidad'],m['especificidad']])
    for c in (6,7,8):s.cell(s.max_row,c).number_format='0.0%'
    s.append([]);s.append(['Captura','Calibración inicio (s)','Calibración fin (s)','Ventanas calibración','Referencia RMS (cuentas ADC)','VN V3','FP V3','FN V3','VP V3','Sensibilidad V3']);h2=s.max_row
    for e in d['sesiones']:
        m=next(c['v3'] for c in d['comparaciones'] if c['archivo']==e['archivo'])
        s.append([e['archivo'],e['calibracion_inicio_s'],e['calibracion_fin_s'],e['ventanas_calibracion'],e['referencia'][0],m['tn'],m['fp'],m['fn'],m['tp'],m['sensibilidad']]);s.cell(s.max_row,10).number_format='0.0%'
        s.row_dimensions[s.max_row].height=55
    ch=BarChart();ch.title='Errores en mismas ventanas comparables';ch.y_axis.title='Cantidad de ventanas';ch.x_axis.title='Modelo'
    ch.add_data(Reference(s,min_col=3,max_col=4,min_row=h,max_row=h+3),titles_from_data=True);ch.set_categories(Reference(s,min_col=1,min_row=h+1,max_row=h+3));ch.width=26;ch.height=10;s.add_chart(ch,f'A{s.max_row+3}')
    s.freeze_panes=f'B{h2+1}';s.sheet_view.showGridLines=False;s.sheet_view.zoomScale=80
    for row in s:
        for c in row:c.font=Font(name='Arial',size=11,color='24364A');c.alignment=Alignment(wrap_text=True,vertical='center')
    for col in range(1,11):s.column_dimensions[get_column_letter(col)].width=21
    s.column_dimensions['A'].width=48
    for j in (h,hall,h2):
        s.row_dimensions[j].height=75
        for c in s[j]:c.fill=PatternFill('solid',fgColor='16324F');c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')
    nuevas=DESTINO/'pruebas_svm_v3_fijo.json'
    if nuevas.exists():
        resultados=json.loads(nuevas.read_text(encoding='utf-8'))
        hoja=libro.create_sheet('Pruebas nuevas V3',1)
        for texto in ['Pruebas posteriores con V3 congelada, sin reentrenar ni ajustar el scaler.',
                      'Cada captura requiere referencia normal previa confirmada. Calibración, transiciones y dos segundos de cada borde se excluyen. Solo se evalúan ventanas que pasan calidad.',
                      'Un porcentaje por ventana no es una tasa de éxito por ensayo. Pocas capturas y segmentos correlacionados no establecen validación general.']:
            hoja.append([texto]);hoja.merge_cells(start_row=hoja.max_row,start_column=1,end_row=hoja.max_row,end_column=10);hoja.row_dimensions[hoja.max_row].height=50
        hoja.append(['Captura','VN','FP','FN','VP','Exactitud por ventana','Sensibilidad','Especificidad','Muestras faltantes','Bloques perdidos']);hn=hoja.max_row
        ventanas=libro.create_sheet('Predicciones V3 nuevas')
        ventanas.append(['Captura','Inicio (s)','Fin (s)','Condición humana (0 normal; 1 cavitación)','Predicción V3 (0/1)','Resultado'])
        for e in resultados.values():
            hoja.append([e['archivo'],e['tn'],e['fp'],e['fn'],e['tp'],e['exactitud'],e['sensibilidad'],e['especificidad'],e['muestras_faltantes'],e['bloques_perdidos']])
            for col in (6,7,8):hoja.cell(hoja.max_row,col).number_format='0.0%'
            for r in e['ventanas']:
                resultado=('VP' if r['prediccion'] else 'FN') if r['clase'] else ('FP' if r['prediccion'] else 'VN')
                ventanas.append([e['archivo'],r['inicio_s'],r['fin_s'],r['clase'],r['prediccion'],resultado])
        fin_tabla=hoja.max_row
        for e in resultados.values():
            hoja.append([f"{e['archivo']}: duración {e['duracion_s']:.2f} s; referencia normal {e['calibracion_inicio_s']:.2f}–{e['calibracion_fin_s']:.2f} s ({e['ventanas_calibracion']} ventanas); {e['rechazadas']} ventanas rechazadas. SHA256 modelo: {e['modelo_sha256']}."])
            hoja.merge_cells(start_row=hoja.max_row,start_column=1,end_row=hoja.max_row,end_column=10);hoja.row_dimensions[hoja.max_row].height=60
        graf=BarChart();graf.title='Resultado de ventanas en capturas nuevas';graf.y_axis.title='Cantidad de ventanas';graf.x_axis.title='Captura'
        graf.add_data(Reference(hoja,min_col=2,max_col=5,min_row=hn,max_row=fin_tabla),titles_from_data=True);graf.set_categories(Reference(hoja,min_col=1,min_row=hn+1,max_row=fin_tabla));graf.width=26;graf.height=10;hoja.add_chart(graf,f'A{hoja.max_row+3}')
        for tab,header in [(hoja,hn),(ventanas,1)]:
            tab.sheet_view.showGridLines=False;tab.freeze_panes=f'B{header+1}'
            for col in range(1,tab.max_column+1):tab.column_dimensions[get_column_letter(col)].width=22
            tab.column_dimensions['A'].width=48
            for row in tab:
                for c in row:c.font=Font(name='Arial',size=11,color='24364A');c.alignment=Alignment(wrap_text=True,vertical='center')
            tab.row_dimensions[header].height=75
            for c in tab[header]:c.fill=PatternFill('solid',fgColor='16324F');c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')
        for row in range(hn+1,fin_tabla+1):hoja.row_dimensions[row].height=55


if __name__=='__main__':ejecutar()
