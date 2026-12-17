"""Etiquetas humanas: no usa LED, modelos ni manda órdenes a la placa."""
import csv
from datetime import datetime


class RegistroTramos:
    def __init__(self, captura):
        self.ruta=captura.with_name(captura.stem+'_etiquetas.csv')
        self.activa=None

    def marcar(self, condicion, reloj, motivo='operador', edad_s=0):
        if condicion not in (None,'normal','cavitacion'):
            raise ValueError('Condición no reconocida')
        indice, tiempo_us = reloj[:2]
        if condicion==self.activa:
            return False
        filas=[]
        if self.activa:
            filas.append(['fin',self.activa])
        if condicion:
            filas.append(['inicio',condicion])
        if not filas:
            return False
        cabecera=not self.ruta.exists() or self.ruta.stat().st_size==0
        with self.ruta.open('a',encoding='utf-8',newline='') as f:
            w=csv.writer(f)
            if cabecera:
                w.writerow(['hora_pc','evento','condicion_confirmada','indice_ultima_muestra',
                            'tiempo_csv_us','edad_recepcion_s','motivo','origen_tiempo','frecuencia_vfd_reportada_hz'])
            for evento,clase in filas:
                w.writerow([datetime.now().isoformat(),evento,clase,indice,tiempo_us,
                            f'{edad_s:.6f}',motivo,'ultima_muestra_recibida; sin compensar retardo de red',60])
        self.activa=condicion
        return True


def incorporar(libro,carpeta):
    from openpyxl.styles import Font, Alignment, PatternFill
    from openpyxl.utils import get_column_letter
    hoja=libro.create_sheet('Etiquetas del operador')
    hoja.append(['Marcas humanas para entrenamiento; no son predicciones del SVM. Tiempo referido a la última muestra recibida; incluye incertidumbre de red y reacción del operador. Las transiciones sin etiqueta no se presumen normales.'])
    hoja.merge_cells('A1:I1');hoja.row_dimensions[1].height=60
    hoja.append(['Captura','Hora PC','Evento','Condición confirmada','Tiempo CSV (s)',
                  'Índice muestra','Edad de recepción (s)','Cierre / origen','Frecuencia reportada (Hz)'])
    for ruta in sorted(carpeta.glob('adc_continuo_*_etiquetas.csv')):
        with ruta.open(encoding='utf-8',newline='') as f:
            for r in csv.DictReader(f):
                hoja.append([ruta.name.removesuffix('_etiquetas.csv'),r['hora_pc'],r['evento'],r['condicion_confirmada'],
                             int(r['tiempo_csv_us'])/1e6,int(r['indice_ultima_muestra']),float(r['edad_recepcion_s']),
                             r['motivo'],int(r['frecuencia_vfd_reportada_hz'])])
    if hoja.max_row==2:
        hoja.append(['Todavía no hay marcas guardadas con los botones del panel.'])
        hoja.merge_cells('A3:I3')
    hoja.freeze_panes='C3';hoja.sheet_view.showGridLines=False
    for row in hoja:
        for c in row:
            c.font=Font(name='Arial',size=11,color='24364A');c.alignment=Alignment(wrap_text=True,vertical='center')
    for j in range(1,10):hoja.column_dimensions[get_column_letter(j)].width=24
    hoja.column_dimensions['A'].width=46;hoja.column_dimensions['H'].width=38
    for c in hoja[2]:c.fill=PatternFill('solid',fgColor='16324F');c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')
    for i in range(2,hoja.max_row+1):hoja.row_dimensions[i].height=48
