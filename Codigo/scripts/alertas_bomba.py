"""Portada de alertas observadas, independiente de las etiquetas humanas."""
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.chart import BarChart, Reference

ADVERTENCIA = ('OPERADOR: VERIFIQUE LA BOMBA Y EVALÚE EL AJUSTE MANUAL '
               'DEL VARIADOR DE FRECUENCIA')
NOMBRES = {'normal': 'Sin alerta según SVM',
           'posible_cavitacion': 'ALERTA: POSIBLE CAVITACIÓN',
           'lecturas_insuficientes': 'Lecturas insuficientes'}


def intervalos(prueba):
    salida = []
    for r in prueba['predicciones']:
        a, b = float(r['inicio_csv_s']), float(r['fin_csv_s'])
        if b <= a:
            raise ValueError('Intervalo SVM no positivo')
        estado = r['estado_svm']
        if salida and salida[-1][2] == estado and abs(salida[-1][1]-a) < 1e-6:
            salida[-1] = (salida[-1][0], b, estado)
        else:
            salida.append((a, b, estado))
    return salida


def duraciones(prueba):
    return {estado: sum(b-a for a,b,e in intervalos(prueba) if e == estado)
            for estado in NOMBRES}


def incorporar(libro, pruebas):
    # Conserva la comparación con confirmaciones humanas como evidencia separada.
    if 'Comparación confirmada' in libro:
        del libro['Comparación confirmada']
    if 'Entender la bomba' in libro:
        libro['Entender la bomba'].title = 'Comparación confirmada'
    if 'Pruebas en palabras' in libro:
        del libro['Pruebas en palabras']
    s = libro.create_sheet('Entender la bomba', 0)
    h = libro.create_sheet('Pruebas en palabras', 1)
    azul, rojo, verde = '16324F', 'B71C1C', 'E2F0D9'

    def texto(row, value, height=40, fill=None, bold=False):
        s.cell(row,1,value);s.merge_cells(start_row=row,start_column=1,end_row=row,end_column=6)
        s.row_dimensions[row].height=height
        s.cell(row,1).font=Font(name='Arial',size=12,bold=bold,color='FFFFFF' if fill==rojo else azul)
        if fill:s.cell(row,1).fill=PatternFill('solid',fgColor=fill)

    texto(1,'Qué pasó con la bomba: avisos del sistema',34,bold=True)
    s['A1'].font=Font(name='Arial',size=18,bold=True,color=azul)
    if not pruebas:
        texto(3,'No hay capturas cerradas con registro SVM disponible.')
        return
    p=pruebas[-1];d=duraciones(p);alerta=d['posible_cavitacion']>0
    texto(2,'Última prueba guardada: '+p['fecha'].strftime('%d/%m/%Y %H:%M:%S'),28)
    texto(3, 'SÍ HUBO ALERTA DE POSIBLE CAVITACIÓN' if alerta else
          'NO SE REGISTRARON ALERTAS DE POSIBLE CAVITACIÓN' if p['predicciones'] else
          'SIN CLASIFICACIÓN DISPONIBLE: NO SE PUEDE CONCLUIR NORMALIDAD',45,
          rojo if alerta else 'E7EEF5',True)
    texto(4,ADVERTENCIA if alerta else 'La ausencia de alertas no confirma por sí sola que no hubo cavitación.',54,
          rojo if alerta else None,True)
    texto(5,f"El sistema generó alerta durante {d['posible_cavitacion']:g} s; clasificó sin alerta {d['normal']:g} s; "
          f"no pudo evaluar {d['lecturas_insuficientes']:g} s de los intervalos registrados.",42)
    texto(6,'Estos son avisos realmente guardados por el SVM, no una confirmación del estado de la bomba. '
          'La referencia automática asume un inicio normal y no crea confirmaciones humanas.',48)
    texto(7,'Tiempos desde el inicio de las lecturas guardadas. Arranque, calibración y periodos sin predicción no se cuentan como normales.',42)
    for col,value in enumerate(['Desde (s)','Hasta (s)','Duración (s)','Qué indicó el sistema','Aviso para el operador','Cómo interpretarlo'],1):s.cell(9,col,value)
    for row,(a,b,e) in enumerate(intervalos(p),10):
        values=[a,b,b-a,NOMBRES[e],ADVERTENCIA if e=='posible_cavitacion' else 'Sin aviso de cavitación' if e=='normal' else 'Revisar la adquisición de lecturas',
                'Revisar la bomba; posible cavitación según SVM.' if e=='posible_cavitacion' else
                'Se parece a la referencia; no es normalidad confirmada.' if e=='normal' else 'El sistema no pudo clasificar este tramo.']
        for col,value in enumerate(values,1):s.cell(row,col,value)
        s.row_dimensions[row].height=72
        for col in (1,2,3):s.cell(row,col).number_format='0.00'
        for cell in s[row]:cell.fill=PatternFill('solid',fgColor='FCE4D6' if e=='posible_cavitacion' else verde if e=='normal' else 'FFF2CC')
    row=s.max_row+2
    texto(row,'Resumen del tiempo con y sin alerta (segundos)',32,bold=True)
    for j,(e,value) in enumerate(d.items(),row+1):
        s.cell(j,1,NOMBRES[e]);s.merge_cells(start_row=j,start_column=1,end_row=j,end_column=3)
        s.cell(j,4,value);s.cell(j,4).number_format='0.00" s"';s.row_dimensions[j].height=30
    chart=BarChart();chart.type='bar';chart.title='Avisos registrados en la última prueba'
    chart.x_axis.title='Tiempo registrado (s)';chart.legend=None;chart.width=23;chart.height=7
    chart.add_data(Reference(s,min_col=4,min_row=row+1,max_row=row+3))
    chart.set_categories(Reference(s,min_col=1,min_row=row+1,max_row=row+3));s.add_chart(chart,f'A{row+5}')
    texto(row+20,'J4 sigue manual. El aviso no modifica automáticamente la frecuencia ni detiene la bomba.',40)
    texto(row+21,'La comparación con condiciones confirmadas se conserva en «Comparación confirmada». '
          'Sin marcas humanas no se calculan aciertos ni falsas alarmas.',44)
    texto(row+22,'Origen: '+p['nombre']+'_svm_v4_live.csv',30)
    h.append(['Historial de avisos de todas las capturas con registro SVM cerrado']);h.merge_cells('A1:G1')
    h.append(['Incluye capturas sin etiquetas manuales. «Sin alerta» no equivale a «normal confirmado». Los tiempos son segundos registrados.']);h.merge_cells('A2:G2')
    h.append(['Fecha y hora','¿Hubo alerta?','Con alerta (s)','Sin alerta (s)','Sin lectura suficiente (s)','Confirmación manual disponible','Qué significa'])
    for p in reversed(pruebas):
        d=duraciones(p);hay=d['posible_cavitacion']>0
        h.append([p['fecha'],'SÍ: POSIBLE CAVITACIÓN' if hay else 'Sin alertas registradas' if p['predicciones'] else 'Sin clasificación',
                  d['posible_cavitacion'],d['normal'],d['lecturas_insuficientes'],
                  'Hay tramos confirmados; ver comparación' if p['tramos'] else 'No se guardaron marcas humanas',
                  'El sistema avisó: verificar la bomba y evaluar el variador.' if hay else
                  'No hubo avisos; esto no confirma ausencia de cavitación.' if p['predicciones'] else
                  'No se puede interpretar como funcionamiento normal.'])
        h.cell(h.max_row,1).number_format='dd/mm/yyyy hh:mm:ss';h.row_dimensions[h.max_row].height=70
        if hay:
            for c in h[h.max_row]:c.fill=PatternFill('solid',fgColor='FCE4D6')
    for hoja,header,widths in [(s,9,[15,15,17,30,46,40]),(h,3,[24,28,17,17,23,38,53])]:
        for i,width in enumerate(widths,1):hoja.column_dimensions[chr(64+i)].width=width
        hoja.sheet_view.showGridLines=False;hoja.sheet_view.zoomScale=80
        for cells in hoja:
            for c in cells:
                if c.font.name!='Arial':c.font=Font(name='Arial',size=12,color=azul)
                c.alignment=Alignment(wrap_text=True,vertical='center',horizontal='right' if isinstance(c.value,(int,float)) else 'left')
        for c in hoja[header]:c.fill=PatternFill('solid',fgColor=azul);c.font=Font(name='Arial',size=12,bold=True,color='FFFFFF')
        hoja.row_dimensions[header].height=45
        hoja.freeze_panes=f'A{header+1}'
        hoja.page_setup.orientation='landscape';hoja.page_setup.fitToWidth=1;hoja.page_setup.fitToHeight=0
        hoja.sheet_properties.pageSetUpPr.fitToPage=True
    h.row_dimensions[1].height=32;h.row_dimensions[2].height=42
