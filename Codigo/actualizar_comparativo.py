"""Agrega una vista compacta al registro existente sin reemplazar sus entradas."""
from pathlib import Path
import sys
import shutil

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'validacion_runtime'))
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.worksheet.page import PageMargins

ruta=ROOT/'Validacion_10_pruebas/Registro_10_ensayos.xlsx'
respaldo=ruta.with_suffix('.xlsx.bak')
if not respaldo.exists():
    shutil.copy2(ruta,respaldo)
w=load_workbook(ruta)
if 'Comparativo corto' in w.sheetnames:
    raise SystemExit('La hoja comparativa ya existe. Se conserva su contenido.')
s=w.create_sheet('Comparativo corto',0)
s.append(['Comparativo de diez ensayos'])
s.append(['Completar los datos en Diez pruebas. Esta tabla y las tasas se calculan automáticamente al editar el libro.'])
s.append(['Los CSV del panel se guardan automáticamente. Excel todavía requiere ingresar los datos de cada ensayo.'])
s.append(['Pendiente significa que faltan medidas o etiquetas. Los cierres parciales se identifican como cambios de caudal.'])
s.append(['Ensayo','Normal RMS (cuentas ADC)','Ensayo RMS (cuentas ADC)','Cambio (%)','Condición confirmada','Aviso observado','Resultado del ensayo','Demora del aviso (s)'])
for i in range(1,11):
    r=i+5
    normal=2*i
    evento=normal+1
    def referencia(col,fila):
        celda=f"'Diez pruebas'!{col}{fila}"
        return f'=IF({celda}="","",{celda})'
    s.append([i,referencia('N',normal),referencia('N',evento),
              f'=IF(OR(B{r}="",C{r}="",B{r}=0),"",(C{r}-B{r})/B{r})',
              referencia('K',evento),referencia('Q',evento),
              f"='Resultados'!B{i+27}",referencia('U',evento)])
s.append([])
s.append(['Ensayos evaluables',"='Resultados'!B38",'Éxito por ensayo',"='Resultados'!B39",'Error por ensayo',"='Resultados'!B40"])
s.append(['El resultado conjunto exige acertar las dos ventanas del ensayo. La tasa de cavitación requiere evidencia hidráulica independiente.'])
s.append([])
s.append(['Ejemplos reales de cierres parciales del 19-11-2026'])
s.append(['Maniobra','Normal RMS (cuentas ADC)','Cierre RMS (cuentas ADC)','Cambio (%)','Condición documentada'])
s.append(['Primer cierre',363.4,383.0,'=(C22-B22)/B22','Cambio de caudal'])
s.append(['Segundo cierre',362.9,387.3,'=(C23-B23)/B23','Cambio de caudal'])
s.append(['Fuente de los ejemplos: adc_continuo_20261119_162754_431089.csv. Medianas de RMS por segundo.'])
s.append(['Normal/cierre 1: 35–48 s / 55–65 s. Normal/cierre 2: 80–100 s / 110–125 s. Estos ejemplos son calibración, fuera de los diez ensayos nuevos.'])
s.sheet_view.showGridLines=False
s.freeze_panes='B6'
for r in (1,2,3,4,18,20,24,25):
    s.merge_cells(start_row=r,start_column=1,end_row=r,end_column=8)
    s.row_dimensions[r].height=32
for row in s:
    for c in row:
        c.font=Font(name='Arial',size=11,color='20354A')
        c.alignment=Alignment(wrap_text=True,vertical='center')
for r in (5,21):
    s.row_dimensions[r].height=46
    for c in s[r]:
        c.fill=PatternFill('solid',fgColor='16324F')
        c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')
for r in range(6,16):
    s.row_dimensions[r].height=32
    for c in s[r]:
        c.fill=PatternFill('solid',fgColor='EEF3F7' if r%2==0 else 'FFFFFF')
    for col in (2,3,8):s.cell(r,col).number_format='0.0'
    s.cell(r,4).number_format='0.0%'
for r in (22,23):
    s.row_dimensions[r].height=32
    s.cell(r,4).number_format='0.0%'
for col in (4,6):s.cell(17,col).number_format='0.0%'
for col,width in {'A':18,'B':22,'C':22,'D':16,'E':28,'F':20,'G':22,'H':20}.items():
    s.column_dimensions[col].width=width
s.print_area='A1:H25'
s.sheet_properties.pageSetUpPr.fitToPage=True
s.page_setup.orientation='landscape'
s.page_setup.paperSize=s.PAPERSIZE_A3
s.page_setup.fitToWidth=1
s.page_setup.fitToHeight=1
s.page_margins=PageMargins(left=.25,right=.25,top=.3,bottom=.3,header=.1,footer=.1)
w.active=0
w.save(ruta)
print(ruta)
