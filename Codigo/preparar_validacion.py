from pathlib import Path
import sys
import json
import html
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'validacion_runtime'))
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.worksheet.datavalidation import DataValidation

DESTINO = ROOT / 'Validacion_10_pruebas'
DESTINO.mkdir(exist_ok=True)
libro = Workbook()
resumen = libro.active
resumen.title = 'Resultados'
ensayos = libro.create_sheet('Diez pruebas')
calibracion = libro.create_sheet('Calibracion')
antecedentes = libro.create_sheet('Capturas anteriores')
resumen.append(['Evaluación de diez ensayos de la bomba'])
resumen.append(['Completar las celdas azules. Cada ensayo contiene una ventana normal y otra condición verificada por el encargado.'])
resumen.append(['Evaluar el detector con la misma versión y parámetros en los diez ensayos. Registrar versión del panel y firmware.'])
resumen.append(['Los cierres de caudal se registran como tales. Cavitación requiere confirmación hidráulica independiente.'])
resumen.append(['Indicador', 'Resultado', 'Definición'])
filas = [
 ('Verdaderos positivos', '=COUNTIFS(\'Diez pruebas\'!V2:V21,"VP")', 'Aviso presente y cavitación confirmada'),
 ('Verdaderos negativos', '=COUNTIFS(\'Diez pruebas\'!V2:V21,"VN")', 'Sin aviso en condición normal confirmada'),
 ('Falsos positivos', '=COUNTIFS(\'Diez pruebas\'!V2:V21,"FP")', 'Aviso en condición normal confirmada'),
 ('Falsos negativos', '=COUNTIFS(\'Diez pruebas\'!V2:V21,"FN")', 'Sin aviso ante cavitación confirmada'),
 ('Ventanas evaluables', '=SUM(B6:B9)', 'Solo normal/cavitación confirmadas y con datos utilizables'),
 ('Tasa de éxito', '=IF(B10=0,"Pendiente",(B6+B7)/B10)', 'Aciertos / ventanas evaluables'),
 ('Tasa de error de clasificación', '=IF(B10=0,"Pendiente",(B8+B9)/B10)', 'Errores / ventanas evaluables'),
 ('Sensibilidad', '=IF(B6+B9=0,"Pendiente",B6/(B6+B9))', 'Cavitaciones detectadas / cavitaciones confirmadas'),
 ('Tasa de falsas alarmas', '=IF(B7+B8=0,"Pendiente",B8/(B7+B8))', 'Falsas alarmas / ventanas normales'),
 ('Cobertura del protocolo', '=B10/20', 'Ventanas evaluables / 20 ventanas previstas'),
 ('Demora promedio de avisos correctos (s)', '=IF(B6=0,"Pendiente",AVERAGEIFS(\'Diez pruebas\'!U2:U21,\'Diez pruebas\'!V2:V21,"VP"))', 'Solo verdaderos positivos con hora de inicio y aviso registradas'),
 ]
for fila in filas:
 resumen.append(fila)
# Intervalo de Wilson para la proporción de aciertos. El conjunto es pequeño y pareado.
resumen.append(['Nivel de confianza descriptivo', .95, 'Wilson. Dos ventanas del mismo ensayo pueden estar correlacionadas.'])
resumen.append(['Valor z', 1.96, 'Usado para el intervalo descriptivo del 95 %.'])
resumen.append(['Centro del intervalo', '=IF(B10=0,"Pendiente",(B11+B18^2/(2*B10))/(1+B18^2/B10))'])
resumen.append(['Semiancho del intervalo', '=IF(B10=0,"Pendiente",B18*SQRT(B11*(1-B11)/B10+B18^2/(4*B10^2))/(1+B18^2/B10))'])
resumen.append(['Límite inferior de éxito', '=IF(B10=0,"Pendiente",MAX(0,B19-B20))'])
resumen.append(['Límite superior de éxito', '=IF(B10=0,"Pendiente",MIN(1,B19+B20))'])
resumen.append(['Diez ensayos dan una estimación inicial. Informar cantidades VP/VN/FP/FN y resultados por ensayo junto al porcentaje.'])
resumen.append(['El error de medida en amperios se calcula en Calibracion. Requiere una lectura calibrada y una pinza apta para el variador.'])
resumen.append(['Si solo se confirma cambio de caudal, informar detección de cambios de carga. La exactitud de cavitación permanece pendiente.'])
resumen.append([])
resumen.append(['Ensayo','Resultado conjunto','Dos ventanas del mismo ensayo'])
for i in range(1,11):
 n=2*i
 condicion=f'AND(OR(\'Diez pruebas\'!V{n}="VN",\'Diez pruebas\'!V{n}="VP",\'Diez pruebas\'!V{n}="FP",\'Diez pruebas\'!V{n}="FN"),OR(\'Diez pruebas\'!V{n+1}="VN",\'Diez pruebas\'!V{n+1}="VP",\'Diez pruebas\'!V{n+1}="FP",\'Diez pruebas\'!V{n+1}="FN"))'
 resumen.append([i,f'=IF({condicion},IF(AND(\'Diez pruebas\'!V{n}="VN",\'Diez pruebas\'!V{n+1}="VP"),"Acierto","Error"),"Pendiente")'])
resumen.append(['Ensayos evaluables','=COUNTIFS(B28:B37,"Acierto")+COUNTIFS(B28:B37,"Error")'])
resumen.append(['Éxito por ensayo','=IF(B38=0,"Pendiente",COUNTIFS(B28:B37,"Acierto")/B38)','Exige acertar tanto la ventana normal como la de cavitación.'])
resumen.append(['Error por ensayo','=IF(B38=0,"Pendiente",COUNTIFS(B28:B37,"Error")/B38)'])

cabecera = ['Ensayo','Ventana','Fecha','CSV original','Inicio ventana (s)','Fin ventana (s)',
 'Hz del variador','Caudal (L/min)','Presión succión (bar)','Presión descarga (bar)',
 'Condición confirmada','Confirmada por / evidencia','Datos utilizables (Sí/No)',
 'RMS mediano (cuentas ADC)','Componente RMS a Hz del variador (cuentas ADC)',
 'Muestras recibidas (%)','Aviso (Sí/No/Sin datos)','Inicio evento (s)',
 'Primer aviso (s)','Plazo de evaluación (s)','Demora (s)','Resultado',
 'Gráfico / ruta','Versión panel y firmware','Observaciones']
ensayos.append(cabecera)
for i in range(1,11):
 for tipo in ('Normal','Condición de ensayo'):
  r=ensayos.max_row+1
  ensayos.append([i,tipo])
  ensayos.cell(r,21,f'=IF(OR(R{r}="",S{r}=""),"",S{r}-R{r})')
  # Clasificación por ventana con evidencia y tiempos para evitar considerar un aviso tardío como acierto.
  ensayos.cell(r,22,f'=IF(OR(L{r}="",M{r}<>"Sí",E{r}="",F{r}="",F{r}<=E{r}),"Pendiente",IF(K{r}="Normal",IF(Q{r}="Sí","FP",IF(Q{r}="No","VN","Pendiente")),IF(K{r}="Cavitación confirmada",IF(OR(R{r}="",T{r}="",T{r}<=0),"Pendiente",IF(Q{r}="No","FN",IF(AND(Q{r}="Sí",ISNUMBER(U{r}),U{r}>=0),IF(U{r}<=T{r},"VP","FN"),IF(Q{r}="Sí","Revisar tiempo","Pendiente")))),"Fuera de clasificación")))')
def lista(hoja,col,texto):
 d=DataValidation(type='list',formula1='"'+texto+'"');d.errorTitle='Valor no admitido';d.error='Selecciona una opción de la lista.';d.showErrorMessage=True;d.errorStyle='stop';hoja.add_data_validation(d);d.add(f'{col}2:{col}21')
lista(ensayos,'K','Normal,Cavitación confirmada,Cambio de caudal,Sin confirmar')
lista(ensayos,'M','Sí,No')
lista(ensayos,'Q','Sí,No,Sin datos')
calibracion.append(['Punto','Referencia AC (A)','Lectura calibrada del sistema (A)','Error (A)','Error absoluto (A)','Error relativo absoluto (%)','RMS ADC','Instrumento / condición'])
for r in range(2,12):
 calibracion.append([r-1,None,None,f'=IF(OR(B{r}="",C{r}=""),"",C{r}-B{r})',f'=IF(D{r}="","",ABS(D{r}))',f'=IF(OR(B{r}="",C{r}="",B{r}=0),"",ABS(D{r})/ABS(B{r}))'])
calibracion.append(['La columna C requiere calibración documentada. Las cuentas ADC no se comparan directamente con amperios.'])
calibracion.append(['Con referencia de 0 A se informa error absoluto. El error relativo queda sin definir.'])
antecedentes.append(['CSV','Duración (s)','Muestras','Bloques descartados','Huecos detectados','Clasificación disponible'])
for f in sorted((ROOT/'Registros_Protoboard').glob('adc_continuo_20261119*.json')):
 m=json.loads(f.read_text());n=m['n_recibidas'];fs=m.get('fs_recibida_hz')
 antecedentes.append([f.with_suffix('.csv').name,(n-1)/fs if fs else None,n,m.get('bloques_perdidos_esp32'),m.get('huecos_detectados'),'Condición hidráulica sin etiqueta independiente'])
for s in libro:
 s.sheet_view.showGridLines=False
 s.freeze_panes='C2' if s==ensayos else 'A2'
 for cell in s[1]:
  cell.fill=PatternFill('solid',fgColor='16324F');cell.font=Font(name='Arial',color='FFFFFF',bold=True,size=11)
 for row in s.iter_rows(min_row=2):
  for c in row:
   c.font=Font(name='Arial',size=11,color='1C2938' if c.data_type=='f' else '145DA0')
   c.alignment=Alignment(vertical='top',wrap_text=True)
   if c.data_type=='f':c.fill=PatternFill('solid',fgColor='EEF3F7')
   c.number_format='0.0' if c.data_type=='f' else 'General'
 for col in range(1,s.max_column+1):s.column_dimensions[s.cell(1,col).column_letter].width=24
 s.row_dimensions[1].height=64 if s==ensayos else 36
 for r in range(2,s.max_row+1):s.row_dimensions[r].height=34
 if s!=resumen:s.auto_filter.ref=s.dimensions
resumen.column_dimensions['A'].width=46;resumen.column_dimensions['B'].width=22;resumen.column_dimensions['C'].width=85
for r in (1,2,3,4,23,24,25):
 resumen.merge_cells(start_row=r,start_column=1,end_row=r,end_column=3)
 resumen.row_dimensions[r].height=38
for r in (11,12,13,14,15,17,19,20,21,22):resumen.cell(r,2).number_format='0.0%'
for r in range(2,12):calibracion.cell(r,6).number_format='0.0%'
for r in (12,13):
 calibracion.merge_cells(start_row=r,start_column=1,end_row=r,end_column=8)
 calibracion.row_dimensions[r].height=36
for r in (39,40):resumen.cell(r,2).number_format='0.0%'
ensayos.column_dimensions['D'].width=48
ensayos.column_dimensions['L'].width=40
ensayos.column_dimensions['X'].width=36
antecedentes.column_dimensions['A'].width=54
antecedentes.column_dimensions['F'].width=56
archivo=DESTINO/'Registro_10_ensayos.xlsx'
libro.save(archivo)
assert load_workbook(archivo)['Diez pruebas'].max_row==21

# Comparación ilustrativa de cambios de caudal sobre una captura real, con ventanas indicadas por el usuario.
f=ROOT/'Registros_Protoboard/adc_continuo_20261119_162754_431089.csv'
a=np.loadtxt(f,delimiter=',',skiprows=1,usecols=(0,1,4));t=a[:,1]/1e6
segundos=[];rms=[];cobertura=[]
for i in range(int(t[-1])):
 z=a[(t>=i)&(t<i+1)];segundos.append(i+.5);rms.append(z[:,2].std() if len(z)>=3800 and np.max(np.diff(z[:,1]),initial=0)<=5000 else np.nan);cobertura.append(len(z)/4000*100)
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11})
fig,axes=plt.subplots(2,1,figsize=(11,7),sharex=True,layout='constrained')
axes[0].plot(segundos,rms,color='#126A9A',label='RMS por segundo')
for eje in axes:
 eje.axvspan(50,65,color='#EAB450',alpha=.3,label='Cierre parcial aproximado')
 eje.axvspan(105,125,color='#EAB450',alpha=.3)
 eje.grid(alpha=.2)
axes[0].set_title('Prueba real de cambio de caudal a frecuencia fija')
axes[0].set_ylabel('Tamaño de señal RMS\n(cuentas ADC)');axes[0].legend(loc='upper left')
axes[1].plot(segundos,cobertura,color='#147C58');axes[1].set_ylabel('Muestras recibidas\n(% de 4000 por segundo)');axes[1].set_xlabel('Tiempo desde inicio de captura (segundos)')
fig.savefig(DESTINO/'Comparacion_cierres_parciales.png',dpi=160);plt.close(fig)
tabla=[]
for nombre,l,h in [('Normal antes del primer cierre',35,48),('Primer cierre parcial',55,65),('Normal entre cierres',80,100),('Segundo cierre parcial',110,125),('Normal después del segundo cierre',130,142)]:
 v=np.array(rms)[l:h];v=v[np.isfinite(v)]
 tabla.append([nombre,l,h,round(float(np.median(v)),1),len(v)])
filas=''.join('<tr>'+''.join(f'<td>{html.escape(str(c))}</td>' for c in fila)+'</tr>' for fila in tabla)
reporte=f'''<!doctype html><html lang="es"><meta charset="utf-8"><title>Comparación de la señal y protocolo de diez ensayos</title>
<style>body{{font:17px Arial;max-width:1050px;margin:40px auto;color:#19324a;line-height:1.5;padding:20px}}table{{border-collapse:collapse;width:100%}}td,th{{padding:10px;text-align:left;border-bottom:1px solid #ccd5df}}th{{background:#edf3f8}}img{{width:100%}}h1{{font-size:29px}}</style>
<h1>Comparación de señal y evaluación de diez ensayos</h1>
<p>Captura original {f.name}. El usuario confirmó dos cierres parciales a frecuencia fija, en intervalos aproximados de 50–65 s y 105–125 s. Se excluyen transiciones al resumir cada tramo. La cavitación permanece sin etiqueta hidráulica confirmada.</p>
<img src="Comparacion_cierres_parciales.png" alt="RMS de señal y proporción de muestras recibidas durante dos cierres parciales">
<table><tr><th>Condición observada</th><th>Inicio (s)</th><th>Fin (s)</th><th>RMS mediano (cuentas ADC)</th><th>Ventanas válidas</th></tr>{filas}</table>
<p>Cada punto usa un segundo de datos. Se omiten segundos con menos de 3800 muestras o saltos mayores a 5 ms. La señal se centra restando su promedio. Las cuentas ADC expresan pasos del convertidor digital. La corriente en amperios necesita calibración.</p>
<h2>Cómo completar las diez pruebas</h2>
<p>Hacer diez adquisiciones independientes, con un identificador y CSV distinto por ensayo. Cada una tendrá un tramo normal y un tramo de condición de ensayo. La duración de una condición hidráulica la determina el encargado dentro del protocolo del banco. Registrar en segundos el comienzo y el final de cada ventana, el momento confirmado del evento y el primer aviso. Registrar también frecuencia (Hz), caudal (L/min), presión de succión y descarga (bar), evidencia y responsable de la etiqueta.</p>
<p>Usar una versión fija de firmware, panel y parámetros durante la evaluación. Las capturas usadas para elegir el umbral pertenecen a calibración. Las diez adquisiciones nuevas sirven para evaluación independiente del criterio elegido. Un SVM requiere su propio modelo entrenado con otras adquisiciones.</p>
<p>Antes del ensayo, el profesor define cómo confirmar cavitación, el plazo permitido para el aviso y la calidad mínima de datos. El libro distingue Normal, Cavitación confirmada, Cambio de caudal y Sin confirmar. Solo las dos primeras categorías entran en la tasa de acierto de cavitación. Los datos insuficientes quedan pendientes y se informa la cobertura junto al éxito.</p>
<p>La tasa de éxito es (VP + VN) / (VP + VN + FP + FN). La tasa de error usa (FP + FN) sobre el mismo denominador. Se informa sensibilidad y falsas alarmas por separado. Si un aviso llega después del plazo, revisar y clasificar el resultado según el protocolo fijado antes de medir. El intervalo de Wilson del 95 % es descriptivo y la dependencia de ventanas de un mismo ensayo limita su interpretación. Presentar los diez resultados individuales.</p>
<p>El margen de error de una medida de corriente exige comparar amperios calibrados con amperios de referencia medidos simultáneamente con equipo apto para variadores. Para una referencia distinta de cero, error relativo absoluto = |lectura − referencia| / |referencia|. Diez pruebas sin referencia externa no permiten cuantificarlo.</p>
<p>Los gráficos del panel muestran tiempo en segundos, intervalos en microsegundos, frecuencia en Hz, amplitud y RMS en cuentas ADC y densidad espectral en cuentas ADC²/Hz. Los indicadores de estado son categorías sin unidad.</p>
<p><a href="Registro_10_ensayos.xlsx">Abrir registro y fórmulas de diez ensayos</a></p></html>'''
(DESTINO/'Comparacion_y_protocolo.html').write_text(reporte,encoding='utf-8')
print(archivo)
print(tabla)
