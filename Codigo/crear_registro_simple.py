"""Comparativo de tres capturas reales y registro breve para diez ensayos."""
from pathlib import Path
from datetime import datetime
import sys
import csv
import json
import html
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'validacion_runtime'))
from openpyxl import Workbook,load_workbook
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.chart import BarChart,Reference
from openpyxl.worksheet.page import PageMargins

destino=ROOT/'Validacion_10_pruebas'
carpeta=ROOT/'Registros_Protoboard'
casos=[('151200_816743',(20,35),(40,45)),
       ('151312_726640',(35,55),(75,90)),
       ('151536_718602',(15,25),(40,55))]
res=[]
fig,ejes=plt.subplots(3,1,figsize=(12,10),layout='constrained')
plt.rcParams['font.family']='DejaVu Sans'
for numero,(stamp,normal,evento) in enumerate(casos,1):
    nombre='adc_continuo_20261124_'+stamp
    archivo=carpeta/(nombre+'.csv')
    a=np.loadtxt(archivo,delimiter=',',skiprows=1,usecols=(0,1,4))
    meta=json.loads(archivo.with_suffix('.json').read_text())
    t=a[:,1]/1e6
    rms=[]
    for i in range(int(t[-1])):
        l,r=np.searchsorted(t,[i,i+1]);z=a[l:r]
        valido=len(z)>=3800 and np.max(np.diff(z[:,1]),initial=0)<=5000
        rms.append(float(z[:,2].std()) if valido else np.nan)
    def mediana(intervalo):
        v=np.asarray(rms)[intervalo[0]:intervalo[1]]
        return float(np.nanmedian(v))
    ini=datetime.strptime('20261124_'+stamp,'%Y%m%d_%H%M%S_%f')
    avisos=[]
    with (carpeta/(nombre+'_avisos.csv')).open() as f:
        for fila in csv.DictReader(f):
            seg=(datetime.fromisoformat(fila['hora_pc'])-ini).total_seconds()
            estado=int(fila['aviso_activo'])
            if not avisos or estado!=avisos[-1][1]:avisos.append((seg,estado))
    activaciones=[v[0] for v in avisos if v[1]==1]
    cobertura=len(a)/(int(a[-1,0]-a[0,0])+1)
    r={'numero':numero,'nombre':nombre,'normal':normal,'evento':evento,
       'rms_normal':mediana(normal),'rms_evento':mediana(evento),
       'duracion':float(t[-1]),'cobertura':cobertura,
       'bloques':meta.get('bloques_perdidos_esp32',0),'huecos':meta.get('huecos_detectados',0),
       'activaciones':activaciones,'inicia_activo':bool(avisos and avisos[0][1]==1)}
    res.append(r)
    eje=ejes[numero-1]
    eje.plot(np.arange(len(rms))+.5,rms,color='#1565a0',lw=1.5,label='RMS por segundo')
    eje.axvspan(*normal,color='#41a878',alpha=.18,label='Normal propuesto')
    eje.axvspan(*evento,color='#e1a53c',alpha=.23,label='Cavitación: tramo propuesto')
    for i,(seg,estado) in enumerate(avisos):
        if estado:
            fin=avisos[i+1][0] if i+1<len(avisos) else t[-1]
            eje.axvspan(max(0,seg),fin,ymin=.94,ymax=1,color='#c62937',alpha=.9,
                        label='Aviso activo' if not any(v[1] for v in avisos[:i]) else None)
    eje.set_title(f'Prueba {numero} · {ini:%H:%M:%S} · tramos pendientes de confirmar',loc='left')
    eje.set_ylabel('RMS (cuentas ADC)')
    eje.set_xlabel('Tiempo desde inicio de captura (s)')
    eje.grid(alpha=.2);eje.legend(loc='lower left',fontsize=8,ncol=2)
fig.savefig(destino/'Tres_pruebas_24nov.png',dpi=150);plt.close(fig)

w=Workbook();s=w.active;s.title='Comparativo'
fuentes=w.create_sheet('Fuentes y tramos')
s.append(['Diez ensayos · comparación normal / cavitación'])
s.append(['Tres capturas del 24/11/2026. Cavitación confirmada por el profesor, según el usuario.'])
s.append(['Los intervalos coloreados son propuestas del análisis de señal. Confirmar sus tiempos antes de evaluar el éxito.'])
s.append(['Completar únicamente las columnas azules de resultado, demora, confirmación y observaciones. Los porcentajes se calculan solos.'])
s.append(['Prueba','Normal RMS (cuentas ADC)','Cavitación RMS (cuentas ADC)','Cambio (%)',
          'Aviso en captura','Resultado verificado','Demora (s)','Tramos confirmados','Observaciones'])
for numero in range(1,11):
    fila=numero+5
    datos=res[numero-1] if numero<=3 else None
    s.append([numero,datos['rms_normal'] if datos else None,datos['rms_evento'] if datos else None,
              f'=IF(OR(B{fila}="",C{fila}="",B{fila}=0),"",(C{fila}-B{fila})/B{fila})',
              'Sí' if datos and datos['activaciones'] else None,'Pendiente',None,'No',
              'Aviso activo desde el inicio; verificar tiempos.' if datos else None])
for col,opciones in [('F','Acierto,Error,Pendiente'),('H','Sí,No')]:
    dv=DataValidation(type='list',formula1='"'+opciones+'"');dv.showErrorMessage=True
    s.add_data_validation(dv);dv.add(f'{col}6:{col}15')
s.append([])
s.append(['Aciertos','=COUNTIFS(F6:F15,"Acierto",H6:H15,"Sí")',
          'Errores','=COUNTIFS(F6:F15,"Error",H6:H15,"Sí")',
          'Evaluadas','=B17+D17'])
s.append(['Tasa de éxito','=IF(F17=0,"Pendiente",B17/F17)',
          'Tasa de error','=IF(F17=0,"Pendiente",D17/F17)',
          'Pendientes','=10-F17'])
s.append(['Un acierto exige ausencia de aviso en el tramo normal y aviso dentro del plazo acordado durante cavitación confirmada.'])
s.append(['Aviso en captura solo constata su presencia en el archivo. También puede responder a un arranque o una parada.'])
s.append(['Antes de las nuevas pruebas, fijar el plazo máximo de aviso, los límites de calidad de datos y los parámetros del detector con el profesor.'])
s.append(['Las capturas anteriores usadas para ajustar umbrales son calibración. La evaluación requiere ensayos independientes.'])
s.append(['Las cuentas ADC son amplitud digital. El error de medida en amperios necesita calibración y una referencia externa.'])

fuentes.append(['Prueba','CSV original','Duración (s)','Muestras recibidas (%)','Bloques descartados',
                'Normal propuesto (s)','Cavitación propuesta (s)','Activaciones del aviso (s)','Fuente de la etiqueta'])
for r in res:
    fuentes.append([r['numero'],r['nombre']+'.csv',r['duracion'],r['cobertura'],r['bloques'],
                    f"{r['normal'][0]}–{r['normal'][1]}",f"{r['evento'][0]}–{r['evento'][1]}",
                    ', '.join(f'{v:.1f}' for v in r['activaciones']),
                    'Usuario informa confirmación del profesor; tiempos y criterio hidráulico pendientes.'])
fuentes.append(['Los porcentajes se calculan como muestras recibidas / slots esperados según el índice real.'])
fuentes.append(['RMS calculado por segundo tras quitar la media. Se descartan segundos con menos de 3800 muestras o saltos mayores a 5 ms.'])
fuentes.append(['Los valores del Comparativo están precargados desde estos tramos. Si cambian los intervalos, se debe recalcular el análisis desde el CSV.'])
fuentes.append(['Cambios de estado del aviso agrupados para eliminar eventos duplicados del registro. Tiempo de aviso obtenido de hora PC menos hora de inicio del archivo.'])
fuentes.append(['Para el registro de prueba, anotar también frecuencia del variador, caudal, presión de succión, presión de descarga y cómo se confirmó cavitación.'])
fuentes.cell(11,1,'Gráfico de las tres capturas')
fuentes.cell(11,2,'Abrir gráfico');fuentes.cell(11,2).hyperlink='Tres_pruebas_24nov.png'
for hoja in w:
    hoja.sheet_view.showGridLines=False
    hoja.freeze_panes='B6' if hoja==s else 'C2'
    hoja.sheet_properties.pageSetUpPr.fitToPage=True
    hoja.page_setup.orientation='landscape';hoja.page_setup.paperSize=hoja.PAPERSIZE_A3
    hoja.page_setup.fitToWidth=1;hoja.page_setup.fitToHeight=1
    hoja.page_margins=PageMargins(left=.3,right=.3,top=.3,bottom=.3,header=.1,footer=.1)
    for row in hoja:
        for c in row:
            c.font=Font(name='Arial',size=11,color='25364a')
            c.alignment=Alignment(wrap_text=True,vertical='center')
    for col in range(1,10):hoja.column_dimensions[hoja.cell(1,col).column_letter].width=19
    for fila in range(1,hoja.max_row+1):hoja.row_dimensions[fila].height=34
for fila in (1,2,3,4,19,20,21,22,23):
    s.merge_cells(start_row=fila,start_column=1,end_row=fila,end_column=9)
    s.row_dimensions[fila].height=30
for hoja,fila in [(s,5),(fuentes,1)]:
    hoja.row_dimensions[fila].height=48
    for c in hoja[fila]:
        c.fill=PatternFill('solid',fgColor='16324f');c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')
for fila in range(6,16):
    s.cell(fila,4).number_format='0.0%'
    for col in (2,3,7):s.cell(fila,col).number_format='0.0'
    for col in (6,7,8,9):
        s.cell(fila,col).font=Font(name='Arial',size=11,color='1265b0')
        s.cell(fila,col).fill=PatternFill('solid',fgColor='eaf3ff')
for col in (2,4):s.cell(18,col).number_format='0.0%'
s.column_dimensions['A'].width=12;s.column_dimensions['I'].width=36
fuentes.column_dimensions['B'].width=48;fuentes.column_dimensions['I'].width=45
for fila in range(2,5):fuentes.cell(fila,4).number_format='0.0%'
for fila in range(5,10):
    fuentes.merge_cells(start_row=fila,start_column=1,end_row=fila,end_column=9)
    fuentes.row_dimensions[fila].height=32
s.print_area='A1:I23';fuentes.print_area='A1:I11'
archivo=destino/'Registro_simple_10_ensayos.xlsx'
w.save(archivo)
assert load_workbook(archivo)['Comparativo'].max_row==23

filas=''.join(f"<tr><td>{r['numero']}</td><td>{r['duracion']:.1f}</td><td>{100*r['cobertura']:.2f}</td><td>{r['rms_normal']:.1f}</td><td>{r['rms_evento']:.1f}</td><td>{100*(r['rms_evento']/r['rms_normal']-1):+.1f}</td><td>{r['bloques']}</td></tr>" for r in res)
contenido=f'''<!doctype html><html lang="es"><meta charset="utf-8"><title>Tres pruebas de la bomba</title>
<style>body{{font:17px Arial;color:#20354a;max-width:1100px;margin:35px auto;padding:20px;line-height:1.5}}table{{border-collapse:collapse;width:100%}}td,th{{padding:9px;border-bottom:1px solid #ccd5df;text-align:left}}th{{background:#eef3f7}}img{{width:100%}}</style>
<h1>Tres capturas del 24 de noviembre de 2026</h1>
<p>El usuario confirmó que el profesor identificó cavitación en estos ensayos. Los segundos del evento siguen pendientes. Para comparar provisionalmente se eligieron tramos estables y tramos de señal elevada indicados en el gráfico. Esa elección depende de la señal y necesita validación temporal independiente antes de calcular éxito.</p>
<table><tr><th>Prueba</th><th>Duración (s)</th><th>Muestras (%)</th><th>Normal RMS (ADC)</th><th>Evento RMS (ADC)</th><th>Cambio (%)</th><th>Bloques descartados</th></tr>{filas}</table>
<img src="Tres_pruebas_24nov.png" alt="Tres capturas reales con periodos propuestos para comparar y barras de aviso activo">
<p>Las tres capturas empiezan con el aviso activo. Esto impide atribuir esa primera activación a un evento dentro de cada captura. Los avisos posteriores son observables en rojo. Un aviso durante la parada también puede deberse a la disminución de corriente.</p>
<p>La tabla usa medianas de RMS por segundo, en cuentas ADC. Las cuentas ADC son pasos del convertidor digital. Los huecos en la línea corresponden a ventanas rechazadas por calidad. Comparar la fecha y hora del archivo y confirmar los tramos en Fuentes y tramos del Excel.</p>
<p><a href="Registro_simple_10_ensayos.xlsx">Abrir registro simplificado</a>. Completar una fila por prueba. Los resultados de acierto/error y la confirmación de tiempos son manuales. Las tasas y los cambios porcentuales usan fórmulas. La medición del error en amperios requiere un instrumento de referencia y calibración.</p></html>'''
(destino/'Resultados_tres_pruebas.html').write_text(contenido,encoding='utf-8')
(destino/'resumen_tres_pruebas.json').write_text(json.dumps(res,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(res,ensure_ascii=False,indent=2))
