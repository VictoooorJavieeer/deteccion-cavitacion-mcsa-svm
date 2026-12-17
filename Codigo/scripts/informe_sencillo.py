"""Vistas para lectores no técnicos. Conserva todas las hojas de evidencia."""
import csv
import json
from datetime import datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CARPETA=ROOT/'Registros_Protoboard'
ESTADOS=('normal','posible_cavitacion','lecturas_insuficientes')


def leer_prueba(meta_path):
    meta=json.loads(meta_path.read_text(encoding='utf-8'))
    nombre=meta_path.stem
    log=meta_path.with_name(nombre+'_svm_v4_live.csv')
    if not meta.get('cierre_confirmado') or not meta.get('svm_cierre_confirmado') or not log.exists():return None
    with log.open(encoding='utf-8',newline='') as f:estados=list(csv.DictReader(f))
    etiquetas=meta_path.with_name(nombre+'_etiquetas.csv')
    marcas=[]
    if etiquetas.exists():
        with etiquetas.open(encoding='utf-8',newline='') as f:marcas=list(csv.DictReader(f))
    tramos=[];abierta=None
    for m in marcas:
        if m['evento']=='inicio':
            if abierta:raise ValueError('Marcas superpuestas: '+nombre)
            abierta=m
        else:
            if not abierta or abierta['condicion_confirmada']!=m['condicion_confirmada']:raise ValueError('Marcas no emparejadas: '+nombre)
            if m['motivo']!='sesion_interrumpida_no_validar_fin':
                tramos.append(dict(inicio=int(abierta['tiempo_csv_us'])/1e6,fin=int(m['tiempo_csv_us'])/1e6,condicion=m['condicion_confirmada']))
            abierta=None
    pred=[r for r in estados if r['estado_svm'] in ESTADOS and r['inicio_csv_s'] and r['fin_csv_s']]
    if len({r['inicio_csv_s'] for r in pred})!=len(pred):raise ValueError('Predicción repetida: '+nombre)
    total=dict(normal_correcto=0,cavitacion_detectada=0,falsa_alarma=0,cavitacion_sin_aviso=0,sin_lectura=0)
    for tramo in tramos:
        counts=dict.fromkeys(total,0)
        for r in pred:
            if float(r['inicio_csv_s'])<tramo['inicio'] or float(r['fin_csv_s'])>tramo['fin']:continue
            if r['estado_svm']=='lecturas_insuficientes':key='sin_lectura'
            elif tramo['condicion']=='normal':key='normal_correcto' if r['estado_svm']=='normal' else 'falsa_alarma'
            else:key='cavitacion_detectada' if r['estado_svm']=='posible_cavitacion' else 'cavitacion_sin_aviso'
            counts[key]+=1
        tramo['cuentas']=counts
    for tramo in tramos:
        for k,v in tramo['cuentas'].items():total[k]+=v
    comparados=sum(total[k] for k in total if k!='sin_lectura')
    calidad=meta.get('huecos_detectados',0)>0 or meta.get('bloques_perdidos_esp32',0)>0
    if comparados==0:
        lectura=('No hubo comparación: faltó mantener el primer tramo normal el tiempo necesario.'
                 if any(r['estado_svm']=='normal_demasiado_corto' for r in estados) else
                 'No hubo comparación suficiente entre condiciones confirmadas y avisos.')
    elif total['cavitacion_sin_aviso']:
        lectura=f"Avisó durante parte de la cavitación, pero no avisó en {total['cavitacion_sin_aviso']} segundos confirmados."
        if total['falsa_alarma']:lectura+=f" Hubo también {total['falsa_alarma']} segundos con alerta equivocada."
    elif total['falsa_alarma']:
        lectura=f"Hubo {total['falsa_alarma']} segundos con aviso aunque se confirmó normalidad: falsas alarmas."
    else:lectura='Coincidió con las condiciones confirmadas en los segundos comparables. No significa que acierte siempre.'
    if calidad:lectura+=' También faltaron algunas lecturas.'
    return dict(nombre=nombre,fecha=datetime.strptime(nombre.removeprefix('adc_continuo_'),'%Y%m%d_%H%M%S_%f'),
                meta=meta,tramos=tramos,total=total,comparados=comparados,interpretacion=lectura,predicciones=pred)


def incorporar(libro):
    from openpyxl.styles import Font,Alignment,PatternFill
    from openpyxl.chart import BarChart,Reference
    from openpyxl.chart.label import DataLabelList
    from openpyxl.worksheet.hyperlink import Hyperlink
    from openpyxl.utils import get_column_letter
    pruebas=[]
    for p in sorted(CARPETA.glob('adc_continuo_*.json')):
        prueba=leer_prueba(p)
        if prueba:pruebas.append(prueba)
    for titulo in ('Entender la bomba','Pruebas en palabras'):
        if titulo in libro:del libro[titulo]
    s=libro.create_sheet('Entender la bomba',0)
    lista=libro.create_sheet('Pruebas en palabras',1)
    def texto(fila,contenido,altura=36,color=None,bold=False):
        s.cell(fila,1,contenido);s.merge_cells(start_row=fila,start_column=1,end_row=fila,end_column=8)
        s.row_dimensions[fila].height=altura
        if color:
            for row in s.iter_rows(min_row=fila,max_row=fila,min_col=1,max_col=8):
                for c in row:c.fill=PatternFill('solid',fgColor=color)
        s.cell(fila,1).font=Font(name='Arial',size=12,bold=bold,color='24364A')
    texto(2,'Cómo estuvo la bomba en la última prueba',32,bold=True)
    s.cell(2,1).font=Font(name='Arial',size=17,bold=True,color='16324F')
    texto(3,'Este es un registro de una prueba terminada. No muestra cómo está funcionando la bomba en este momento.',34)
    if not pruebas:
        texto(5,'Todavía no hay una prueba terminada con etiquetas y avisos guardados. No se puede concluir cómo estuvo la bomba.',55)
        return
    e=pruebas[-1];t=e['total']
    s.cell(4,1,'Prueba del');s.cell(4,2,e['fecha']);s.cell(4,2).number_format='dd/mm/yyyy hh:mm:ss';s.merge_cells('B4:H4');s.row_dimensions[4].height=26
    hubo=any(r['condicion']=='cavitacion' for r in e['tramos'])
    if hubo:
        conclusion='El profesor confirmó cavitación y después se registró funcionamiento normal.' if e['tramos'][-1]['condicion']=='normal' else 'El profesor confirmó cavitación durante esta prueba.'
    elif e['tramos']:conclusion='En los tramos marcados por el operador se confirmó funcionamiento normal.'
    else:conclusion='No se registró una condición confirmada: no se puede decidir si hubo cavitación.'
    texto(5,conclusion,45,'E7EEF5',True)
    texto(6,e['interpretacion'],52,'FFF2CC' if t['cavitacion_sin_aviso'] or t['falsa_alarma'] else 'F0F4F7')
    texto(8,'Los tiempos comienzan en 00:00 al empezar las lecturas guardadas de esta prueba.',28)
    for col,titulo,fin in [(1,'Desde',1),(2,'Hasta',2),(3,'Lo que confirmó el profesor',4),(5,'Lo que indicó el sistema',6),(7,'Qué significa',8)]:
        s.cell(9,col,titulo)
        if fin>col:s.merge_cells(start_row=9,start_column=col,end_row=9,end_column=fin)
    s.row_dimensions[9].height=42
    fila=10
    for tramo in e['tramos']:
        c=tramo['cuentas'];normal=tramo['condicion']=='normal'
        s.cell(fila,1,tramo['inicio']/86400);s.cell(fila,2,tramo['fin']/86400)
        for col in (1,2):s.cell(fila,col).number_format='[m]:ss'
        s.cell(fila,3,'Funcionamiento normal' if normal else 'Cavitación confirmada')
        s.merge_cells(start_row=fila,start_column=3,end_row=fila,end_column=4)
        if normal:
            aviso=f"{c['normal_correcto']} segundos sin alerta; {c['falsa_alarma']} con alerta."
            lectura='La alerta fue equivocada en parte del tramo.' if c['falsa_alarma'] else 'No generó falsas alarmas en los segundos comparables.'
        else:
            aviso=f"Avisó {c['cavitacion_detectada']} segundos; no avisó {c['cavitacion_sin_aviso']} segundos."
            lectura='Hubo cavitación que el sistema no avisó durante parte del tramo.' if c['cavitacion_sin_aviso'] else 'Avisó en los segundos de cavitación que pudo comparar.'
        if sum(v for k,v in c.items() if k!='sin_lectura')==0:aviso='Sin comparación disponible.';lectura='No se puede medir si el sistema acertó en este tramo.'
        if c['sin_lectura']:aviso+=f" Sin lectura suficiente: {c['sin_lectura']} segundos."
        s.cell(fila,5,aviso);s.merge_cells(start_row=fila,start_column=5,end_row=fila,end_column=6)
        s.cell(fila,7,lectura);s.merge_cells(start_row=fila,start_column=7,end_row=fila,end_column=8)
        s.row_dimensions[fila].height=82
        s.cell(fila,3).fill=PatternFill('solid',fgColor='E2F0D9' if normal else 'FCE4D6')
        fila+=1
    texto(fila+1,'Los huecos entre tramos no tienen condición confirmada. No se cuentan automáticamente como funcionamiento normal ni como cavitación.',45)
    texto(fila+2,'Se comparan segundos completos dentro de las marcas del operador. Los primeros segundos preparan el sistema y no cuentan como evaluación. Los límites temporales son aproximados.',48)
    tabla=fila+5
    texto(tabla,'Cuando se confirmó cavitación: ¿el sistema avisó?',30,bold=True)
    for j,(titulo,valor) in enumerate([('Sí avisó',t['cavitacion_detectada']),('No avisó durante cavitación',t['cavitacion_sin_aviso']),('Lecturas insuficientes',sum(r['cuentas']['sin_lectura'] for r in e['tramos'] if r['condicion']=='cavitacion'))],tabla+1):
        s.cell(j,1,titulo);s.merge_cells(start_row=j,start_column=1,end_row=j,end_column=6)
        s.cell(j,7,valor);s.merge_cells(start_row=j,start_column=7,end_row=j,end_column=8);s.cell(j,7).number_format='0" s"';s.row_dimensions[j].height=32
    if hubo and sum(s.cell(j,7).value for j in range(tabla+1,tabla+4))>0:
        ch=BarChart();ch.type='bar';ch.title='Avisos durante la cavitación confirmada';ch.x_axis.title='Segundos completos de esta prueba';ch.legend=None
        ch.add_data(Reference(s,min_col=7,min_row=tabla+1,max_row=tabla+3));ch.set_categories(Reference(s,min_col=1,min_row=tabla+1,max_row=tabla+3))
        ch.dataLabels=DataLabelList();ch.dataLabels.showVal=True;ch.width=22;ch.height=7;s.add_chart(ch,f'A{tabla+5}')
    elif not hubo:texto(tabla+5,'Esta prueba no tiene cavitación marcada. Sirve para revisar falsas alarmas; no permite medir detección de cavitación.',50)
    leyenda=tabla+20
    texto(leyenda,'Qué significan las luces de la placa',30,bold=True)
    claves=[('Verde fijo','El programa considera que la señal se parece al funcionamiento normal.','E2F0D9'),
            ('Rojo fijo','El programa indica posible cavitación. La confirmación la hace el responsable del banco.','FCE4D6'),
            ('Rojo intermitente','No hay lecturas suficientes o la información no está actualizada.','FFF2CC'),
            ('Ambos parpadean','El sistema está preparando su referencia de funcionamiento normal.','E7EEF5'),
            ('Alterna verde y rojo','La señal y la predicción están cambiando. Puede ocurrir al mover la válvula; no confirma por sí solo cavitación.','FFF2CC'),
            ('Ambos apagados','Está esperando una referencia o una predicción, o ya terminó la captura.','F0F4F7')]
    for j,(luz,significado,color) in enumerate(claves,leyenda+1):
        s.cell(j,1,luz);s.merge_cells(start_row=j,start_column=1,end_row=j,end_column=2)
        s.cell(j,3,significado);s.merge_cells(start_row=j,start_column=3,end_row=j,end_column=8);s.cell(j,1).fill=PatternFill('solid',fgColor=color);s.row_dimensions[j].height=42
    texto(leyenda+8,'El aviso del sistema no detiene automáticamente la bomba. La marcha y el paro siguen siendo manuales. Las pruebas se realizaron a 60 Hz.',44)
    texto(leyenda+9,'Este sistema es experimental: puede equivocarse o no tener datos para avisar. Los resultados de una prueba no garantizan el resultado de todas las demás.',45,'FFF2CC')
    texto(leyenda+11,'Ver las otras pruebas en palabras',28,bold=True)
    s.cell(leyenda+11,1).hyperlink=Hyperlink(ref=f'A{leyenda+11}',location="'Pruebas en palabras'!A1")
    texto(leyenda+12,'Los datos y gráficos técnicos siguen en este mismo libro, en las pestañas de la derecha. No hace falta leerlos para entender esta primera hoja.',45)
    texto(leyenda+14,'Origen: condiciones marcadas por el operador según el profesor y avisos realmente guardados durante la prueba. El analista no confirmó por su cuenta el estado hidráulico.',45)
    texto(leyenda+15,'Registro de origen: '+e['nombre'],28)
    lista.append(['Resultados de las pruebas, explicados en palabras']);lista.merge_cells('A1:G1');lista.row_dimensions[1].height=35
    lista.append(['Se muestran registros en vivo terminados. Los números cuentan segundos comparables, no pruebas completas. Los periodos sin etiqueta no se juzgan.']);lista.merge_cells('A2:G2');lista.row_dimensions[2].height=45
    lista.append(['Fecha y hora','Lo que se confirmó','Segundos bien identificados','Segundos con falsa alarma','Cavitación sin aviso (s)','Sin lectura suficiente (s)','Qué podemos concluir'])
    for prueba in reversed(pruebas):
        total=prueba['total'];clases={r['condicion'] for r in prueba['tramos']}
        clase='Normal y cavitación en distintos tramos' if 'cavitacion' in clases else ('Solo normalidad en los tramos marcados' if clases else 'Sin condición confirmada')
        disponible=prueba['comparados']>0
        lista.append([prueba['fecha'],clase,total['normal_correcto']+total['cavitacion_detectada'] if disponible else None,
                      total['falsa_alarma'] if disponible else None,total['cavitacion_sin_aviso'] if disponible else None,
                      total['sin_lectura'],prueba['interpretacion']])
        lista.cell(lista.max_row,1).number_format='dd/mm/yyyy hh:mm';lista.row_dimensions[lista.max_row].height=84
    lista.freeze_panes='C4'
    for hoja in (s,lista):
        hoja.sheet_view.showGridLines=False;hoja.sheet_view.zoomScale=90 if hoja==s else 80
        hoja.sheet_properties.tabColor='16324F' if hoja==s else '527A9D'
        for row in hoja:
            for c in row:
                if c.font.name!='Arial':c.font=Font(name='Arial',size=12,color='24364A')
                c.alignment=Alignment(wrap_text=True,vertical='center',horizontal='left' if not isinstance(c.value,(int,float)) else 'right')
        header=9 if hoja==s else 3
        for c in hoja[header]:c.fill=PatternFill('solid',fgColor='16324F');c.font=Font(name='Arial',size=12,bold=True,color='FFFFFF')
        hoja.page_setup.orientation='landscape';hoja.page_setup.paperSize=hoja.PAPERSIZE_A3;hoja.page_setup.fitToWidth=1;hoja.page_setup.fitToHeight=0;hoja.sheet_properties.pageSetUpPr.fitToPage=True
    for i,width in enumerate([12,12,17,17,17,17,17,17],1):s.column_dimensions[get_column_letter(i)].width=width
    for i,width in enumerate([23,32,20,21,23,23,58],1):lista.column_dimensions[get_column_letter(i)].width=width
    lista.row_dimensions[3].height=75
    s.print_area=f'A1:H{leyenda+15}';lista.print_area=f'A1:G{lista.max_row}'
    from alertas_bomba import incorporar as incorporar_alertas
    incorporar_alertas(libro,pruebas)
    libro.active=0
