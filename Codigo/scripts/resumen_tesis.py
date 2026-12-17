"""Resumen reproducible del trabajo, sin mezclar entrenamiento y comprobaciones."""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DESTINO=ROOT/'Validacion_10_pruebas'


def incorporar(libro):
    from openpyxl.styles import Font,Alignment,PatternFill
    from openpyxl.chart import BarChart,Reference
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.hyperlink import Hyperlink
    desarrollo=json.loads((DESTINO/'evaluacion_svm_v4.json').read_text(encoding='utf-8'))
    posteriores=json.loads((DESTINO/'pruebas_svm_v4_fijo.json').read_text(encoding='utf-8'))
    vivo=json.loads((DESTINO/'evaluacion_svm_en_vivo.json').read_text(encoding='utf-8'))
    vivo_no_evaluable={k:e for k,e in vivo.items() if not e.get('evaluacion_disponible',sum(e['resultados_por_margen']['0'][m] for m in ('tn','fp','fn','tp'))>0)}
    vivo={k:e for k,e in vivo.items() if k not in vivo_no_evaluable}
    s=libro.create_sheet('Resumen tesis',0)
    led_confirmado=None
    for p in sorted((ROOT/'Registros_Protoboard').glob('adc_continuo_*.json'),reverse=True):
        m=json.loads(p.read_text(encoding='utf-8'))
        if m.get('cierre_confirmado') and m.get('led_fuente_confirmada')=='svm':
            led_confirmado=p.stem;break
    estado_led=(f'Fuente LED SVM confirmada por telemetría en {led_confirmado}.' if led_confirmado else
                'Integración LED SVM preparada en ADC-20261130-LED-SVM-1; pendiente de carga y comprobación física.')
    textos=[
        'Detección experimental de posible cavitación mediante corriente SCT-013',
        'Banco de pruebas a 60 Hz. ESP32 + MCP3202; adquisición real y observación SVM en el computador.',
        'V4 congelada y funcionando en vivo. '+estado_led+' J4 permanece manual; el SVM no ajusta la frecuencia del variador.',
        'Las condiciones reales corresponden a etiquetas registradas por el operador según confirmación del profesor. El analista no verificó independientemente las condiciones hidráulicas.',
        'Los porcentajes siguientes describen segundos válidos, no la proporción de ensayos exitosos. No se calcula un porcentaje global mezclando las etapas.',
    ]
    for texto in textos:
        s.append([texto]);s.merge_cells(start_row=s.max_row,start_column=1,end_row=s.max_row,end_column=12)
    s.append([])
    s.append(['Etapa','Capturas','Segundos evaluados','VN','FP','FN','VP','Exactitud local','Sensibilidad','Especificidad','Intervalos excluidos','Alcance'])
    cabecera=s.max_row
    filas=[]
    m=desarrollo['resumen_candidata']
    filas.append(['Desarrollo retrospectivo',len(desarrollo['capturas_evaluadas']),len(desarrollo['segundos']),m['tn'],m['fp'],m['fn'],m['tp'],None,None,None,desarrollo['segundos_excluidos_por_calidad'],
                  f"{len(desarrollo['capturas_evaluadas'])} de {len(desarrollo['capturas_fuente'])} capturas con calidad suficiente. Separación por captura; selección del enfoque en desarrollo."])
    for nombre,e in posteriores.items():
        filas.append(['Prueba posterior sin cavitación' if e['tp']+e['fn']==0 else 'Prueba posterior con cavitación',1,len(e['segundos']),e['tn'],e['fp'],e['fn'],e['tp'],None,None,None,e['segundos_rechazados'],'Modelo congelado, evaluado offline; referencia inicial separada.'])
    for nombre,e in vivo.items():
        m=e['resultados_por_margen']['2']
        filas.append(['Observación real en vivo',1,sum(m[k] for k in ('tn','fp','fn','tp')),m['tn'],m['fp'],m['fn'],m['tp'],None,None,None,m['sin_etiqueta']+m['insuficientes'],'Margen de 2 s en cada borde; predicciones del registro real. Excluidos incluye periodos sin etiqueta comparable.'])
    for fila in filas:
        s.append(fila);r=s.max_row
        s.cell(r,8,f'=IF(SUM(D{r}:G{r})=0,"",(D{r}+G{r})/SUM(D{r}:G{r}))')
        s.cell(r,9,f'=IF(SUM(F{r}:G{r})=0,"",G{r}/SUM(F{r}:G{r}))')
        s.cell(r,10,f'=IF(SUM(D{r}:E{r})=0,"",D{r}/SUM(D{r}:E{r}))')
    fin_tabla=s.max_row
    post_normal=sum(e['tn']+e['fp'] for e in posteriores.values())
    post_cavi=sum(e['tp']+e['fn'] for e in posteriores.values())
    post_error=sum(e['fp']+e['fn'] for e in posteriores.values())
    live2={k:sum(e['resultados_por_margen']['2'][k] for e in vivo.values()) for k in ('tn','fp','fn','tp')}
    live0={k:sum(e['resultados_por_margen']['0'][k] for e in vivo.values()) for k in ('tn','fp','fn','tp')}
    notas=[
        'VN: normal identificado como normal. FP: normal marcado por SVM como posible cavitación. FN: cavitación etiquetada que el SVM marca como normal. VP: cavitación etiquetada marcada como posible cavitación.',
        'Exactitud = (VN + VP)/(VN + FP + FN + VP). Sensibilidad = VP/(VP + FN). Especificidad = VN/(VN + FP). Celda vacía: el denominador no existe en esa prueba.',
        f'En {len(posteriores)} comprobaciones posteriores: {post_normal} segundos normales y {post_cavi} segundos de cavitación evaluables; {post_error} errores. Son pocas capturas y pocos segundos de cavitación; no garantizan generalización.',
        f"Observación en vivo por separado, {len(vivo)} captura(s). Con margen 2 s: {live2['tn']+live2['fp']} segundos normales y {live2['tp']+live2['fn']} de cavitación evaluables. Sin margen: {live0['tn']+live0['fp']} normales y {live0['tp']+live0['fn']} de cavitación. Son alternativas sobre las mismas capturas, no pruebas adicionales.",
        'No se estima un margen de error estadístico general: hay pocos ensayos y segundos correlacionados. Los porcentajes favorables no prueban fiabilidad ante todos los caudales o niveles de cavitación.',
        'Hubo falsas alarmas en versiones y condiciones anteriores. Se conservan en las hojas de V1, V2, V3 y Revisión falsas alarmas. La selección y evaluación de desarrollo no sustituyen las pruebas posteriores.',
        'Solo se usan lecturas del SCT y las etiquetas humanas: no se incorporaron sensores de presión ni caudal al clasificador. Alcance limitado a 60 Hz y al banco utilizado.',
        'La salida debe describirse como Posible cavitación según SVM. Cavitación confirmada es una etiqueta humana independiente, no una certeza generada por el modelo.',
        f'Capturas sin evaluación SVM comparable: {len(vivo_no_evaluable)}. Se conservan como no evaluables en Evaluación SVM en vivo; no cuentan como ensayos sin errores.',
    ]
    s.append([])
    for texto in notas:
        s.append([texto]);s.merge_cells(start_row=s.max_row,start_column=1,end_row=s.max_row,end_column=12);s.row_dimensions[s.max_row].height=44
    s.append([]);s.append(['Funcionamiento del modelo y unidades']);r_titulo=s.max_row;s.merge_cells(start_row=r_titulo,start_column=1,end_row=r_titulo,end_column=12)
    conceptos=[
        ('Adquisición','4000 pares CH0/CH1 por segundo como objetivo. x = CH0 − CH1. Los índices y tiempos permiten identificar huecos; no se inventan lecturas faltantes.'),
        ('RMS AC','Raíz de la media de (x − media(x))². Unidad: cuentas ADC. No equivale a amperios sin calibración.'),
        ('FFT','Frecuencia en Hz; amplitud pico en cuentas ADC. Muestra componentes periódicas de la corriente. Un pico aislado no confirma cavitación.'),
        ('PSD','Densidad de potencia de señal en cuentas ADC²/Hz. La integral en una banda tiene unidades cuentas ADC²; no son vatios.'),
        ('Referencia SVM','Primer tramo Normal confirmado: cinco segundos desde dos segundos después de la marca, con control de calidad. El observador espera al menos 9 s de normalidad para aceptar esa referencia.'),
        ('Características','RMS relativo a referencia, curtosis, factor de cresta, centroide relativo, entropía PSD y características relativas de bandas. Solo corriente.'),
        ('Decisión V4','SVM RBF sobre ventanas de 512 muestras. Decisión por mayoría de un segundo con al menos 4 subventanas válidas, extensión ≥0,5 s y separación máxima 0,3 s. Un segundo puede contener menos de un segundo de datos aceptados.'),
        ('Control y etiquetas','Los botones registran condiciones humanas. Aprender referencia corresponde al RMS independiente. Con firmware compatible el panel comunica estados SVM exclusivamente a los LED; J4 conserva marcha y paro manuales.'),
    ]
    for concepto,explicacion in conceptos:
        s.append([concepto,explicacion]);r=s.max_row;s.merge_cells(start_row=r,start_column=2,end_row=r,end_column=12);s.row_dimensions[r].height=48
    s.append([]);s.append(['Dónde revisar la evidencia']);r=s.max_row;s.merge_cells(start_row=r,start_column=1,end_row=r,end_column=12)
    enlaces=[('SVM V4 solo corriente','Desarrollo y elección de la candidata; intervalos descartados.'),
             ('Pruebas nuevas V4','Dos pruebas posteriores con la misma V4 congelada.'),
             ('Evaluación SVM en vivo','Comparación de predicciones reales con las etiquetas; márgenes 0 y 2 s.'),
             ('SVM en vivo observado','Registro de estados efectivamente guardados por el observador.'),
             ('Etiquetas del operador','Marcas humanas referidas a las muestras del CSV.'),
             ('FFT y PSD valores','Valores, método y unidades de los espectros representativos.'),
             ('FFT y PSD gráficas','Gráficas de referencia y señal alterada por criterio; no son etiquetas hidráulicas automáticas.'),
             ('Revisión falsas alarmas','Errores y solapamiento de características en pruebas anteriores.')]
    for hoja,texto in enlaces:
        s.append([hoja,texto]);r=s.max_row;s.cell(r,1).hyperlink=Hyperlink(ref=f'A{r}',location=f"'{hoja}'!A1");s.merge_cells(start_row=r,start_column=2,end_row=r,end_column=12);s.row_dimensions[r].height=36
    s.append([])
    fuentes=[
        'Fuentes de desarrollo: evaluacion_svm_v4.json, generado de capturas reales y etiquetas confirmadas. Véanse SVM V4 solo corriente y Segundos SVM V4.',
        'Fuentes de pruebas posteriores: pruebas_svm_v4_fijo.json. Capturas: '+', '.join(posteriores)+'.',
        'Fuente de evaluación en vivo: evaluacion_svm_en_vivo.json y archivos originales _svm_v4_live.csv / _etiquetas.csv. Capturas: '+', '.join(vivo)+'.',
        'Todos esos archivos auxiliares se encuentran en el proyecto local; los valores, predicciones, etiquetas y gráficas de este libro se conservan dentro del mismo Excel, sin enlaces a libros externos.',
    ]
    for texto in fuentes:
        s.append([texto]);s.merge_cells(start_row=s.max_row,start_column=1,end_row=s.max_row,end_column=12);s.row_dimensions[s.max_row].height=44
    graf=BarChart();graf.title='Errores observados por etapa (segundos válidos)';graf.y_axis.title='Segundos';graf.x_axis.title='Etapa'
    graf.add_data(Reference(s,min_col=5,max_col=6,min_row=cabecera,max_row=fin_tabla),titles_from_data=True);graf.set_categories(Reference(s,min_col=1,min_row=cabecera+1,max_row=fin_tabla));graf.width=29;graf.height=11;s.add_chart(graf,f'A{s.max_row+3}')
    s.sheet_view.showGridLines=False;s.sheet_view.zoomScale=80;s.freeze_panes=f'D{cabecera+1}'
    widths=[35,11,16,9,9,9,9,16,16,16,18,45]
    for col,width in enumerate(widths,1):s.column_dimensions[get_column_letter(col)].width=width
    for row in s:
        for c in row:
            c.font=Font(name='Arial',size=11,color='24364A');c.alignment=Alignment(wrap_text=True,vertical='center')
    for i in range(1,6):s.row_dimensions[i].height=38 if i!=1 else 35
    s.cell(1,1).font=Font(name='Arial',size=16,bold=True,color='16324F')
    for c in s[cabecera]:c.fill=PatternFill('solid',fgColor='16324F');c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')
    s.row_dimensions[cabecera].height=70
    for row in range(cabecera+1,fin_tabla+1):
        s.row_dimensions[row].height=90
        for col in (8,9,10):s.cell(row,col).number_format='0.0%'
    s.page_setup.orientation='landscape';s.page_setup.paperSize=s.PAPERSIZE_A3
    s.page_setup.fitToWidth=1;s.page_setup.fitToHeight=0;s.sheet_properties.pageSetUpPr.fitToPage=True
    s.print_title_rows=f'1:{cabecera}'
    libro.active=0
