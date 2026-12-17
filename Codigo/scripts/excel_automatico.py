"""Resumen reproducible de CSV cerrados y concordancia interna del aviso RMS."""
from pathlib import Path
from datetime import datetime
import csv
import json
import os
import sys
import tempfile
import shutil
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / 'validacion_runtime'))
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.chart import BarChart, ScatterChart, Series, Reference

INICIO = 'adc_continuo_20261124_151200'


def actualizar_historial_bomba(origen):
    """Publica el mismo libro completo en la carpeta de presentación."""
    carpeta = ROOT / 'Historial de bomba'
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / 'Funcionamiento de bomba.xlsx'
    descriptor, temporal = tempfile.mkstemp(suffix='.xlsx', dir=carpeta)
    os.close(descriptor)
    try:
        shutil.copyfile(origen, temporal)
        os.replace(temporal, destino)
    finally:
        Path(temporal).unlink(missing_ok=True)
    return destino


def episodios(estados):
    resultado = []
    inicio = None
    for i, activo in enumerate([*estados, False]):
        if activo and inicio is None:
            inicio = i
        if not activo and inicio is not None:
            resultado.append((inicio, i))
            inicio = None
    return resultado


def analizar(archivo):
    a = np.loadtxt(archivo, delimiter=',', skiprows=1, usecols=(0, 1, 2, 3, 4))
    if a.ndim != 2 or len(a) < 12000:
        raise ValueError('La captura requiere al menos tres segundos de lecturas.')
    if np.any(np.diff(a[:, 0]) <= 0) or np.any(np.diff(a[:, 1]) <= 0):
        raise ValueError('La captura tiene tiempos o índices no crecientes.')
    t = (a[:, 1] - a[0, 1]) / 1e6
    cantidad = int(t[-1])
    rms = np.full(cantidad, np.nan)
    for i in range(cantidad):
        l, r = np.searchsorted(t, [i, i + 1])
        z = a[l:r]
        if (len(z) >= 3800 and np.max(np.diff(z[:, 1]), initial=0) <= 5000
                and np.all((z[:, 2:4] > 4) & (z[:, 2:4] < 4091))):
            rms[i] = np.std(z[:, 4])
    resultado = dict(csv=archivo.name, duracion=float(t[-1]), muestras=len(a),
                     cobertura=len(a) / (a[-1, 0] - a[0, 0] + 1),
                     segundos_validos=int(np.isfinite(rms).sum()),
                     base=None, alterada=None, cambio=None, comparados=0, coincidencias=0,
                     demora=None, avisos=0, aviso_inicial=None, episodios=[],
                     nota='Sin referencia estable automática', inicio_base=None, fin_base=None)
    resultado['rms_segundo'] = [float(v) if np.isfinite(v) else None for v in rms]
    # Protocolo explícito: tres segundos iniciales con la bomba apagada.
    if len(rms) < 3 or not np.all(np.isfinite(rms[:3])):
        resultado['nota'] = 'Los tres segundos iniciales no pasan el control de calidad.'
        return resultado
    fondo = float(np.median(rms[:3]))
    referencia = None
    for i in range(3, len(rms) - 9):
        tramo = rms[i:i + 10]
        if (np.all(np.isfinite(tramo)) and np.mean(tramo) > 1.25 * fondo
                and np.std(tramo) / np.mean(tramo) <= .05):
            referencia = float(np.mean(tramo))
            resultado.update(base=referencia, inicio_base=i, fin_base=i + 10)
            break
    if referencia is None:
        return resultado
    fin_base = resultado['fin_base']
    esperado = np.zeros(cantidad, dtype=bool)
    evaluable = np.zeros(cantidad, dtype=bool)
    activo = False
    persistencia = 0
    for i in range(fin_base, cantidad):
        tramo = rms[max(fin_base, i - 4):i + 1]
        if len(tramo) < 5 or not np.all(np.isfinite(tramo)) or rms[i] <= 1.25 * fondo:
            persistencia = 0
            activo = False
            continue
        cambio = abs(float(np.mean(tramo)) / referencia - 1)
        if cambio >= .05:
            persistencia += 1
            if persistencia >= 2:
                activo = True
        else:
            persistencia = 0
            if cambio <= .03:
                activo = False
        evaluable[i] = True
        esperado[i] = activo
    resultado['episodios'] = episodios(esperado)
    resultado['criterio_segundo'] = [int(v) if evaluable[i] else None for i, v in enumerate(esperado)]
    valores = rms[esperado & evaluable]
    if len(valores):
        resultado['alterada'] = float(np.median(valores))
        resultado['cambio'] = resultado['alterada'] / referencia - 1
    resultado['nota'] = 'Criterio automático de señal; validar protocolo de tres segundos iniciales apagada.'
    log = archivo.with_name(archivo.stem + '_avisos.csv')
    if log.exists():
        inicio_pc = datetime.strptime(archivo.stem.replace('adc_continuo_', ''), '%Y%m%d_%H%M%S_%f')
        transiciones = []
        with log.open(encoding='utf-8') as f:
            for fila in csv.DictReader(f):
                seg = (datetime.fromisoformat(fila['hora_pc']) - inicio_pc).total_seconds()
                estado = int(fila['aviso_activo'])
                if not transiciones or estado != transiciones[-1][1]:
                    transiciones.append((seg, estado))
        if transiciones:
            resultado['aviso_inicial'] = bool(transiciones[0][1])
            centros = np.arange(cantidad) + .5
            registrados = np.full(cantidad, -1, dtype=int)
            for seg, estado in transiciones:
                registrados[centros >= seg] = estado
            resultado['aviso_segundo'] = [int(v) if v >= 0 else None for v in registrados]
            mascara = evaluable & (registrados >= 0)
            resultado['comparados'] = int(mascara.sum())
            resultado['coincidencias'] = int((esperado[mascara] == registrados[mascara]).sum())
            subidas = [seg for k, (seg, estado) in enumerate(transiciones)
                       if k > 0 and estado == 1]
            resultado['avisos'] = len(subidas)
            demoras = []
            for principio, fin in resultado['episodios']:
                # La latencia solo se calcula si se observó una transición posterior.
                previos = [estado for seg, estado in transiciones if seg <= principio]
                posteriores = [seg for seg in subidas if principio <= seg < fin]
                if previos and previos[-1] == 0 and posteriores:
                    demoras.append(posteriores[0] - principio)
            if demoras:
                resultado['demora'] = float(np.median(demoras))
    resultado['rms_segundo'] = [float(v) if np.isfinite(v) else None for v in rms]
    return resultado


def generar():
    carpeta = ROOT / 'Registros_Protoboard'
    archivos = []
    omitidas = []
    for meta in sorted(carpeta.glob('adc_continuo_*.json')):
        datos = json.loads(meta.read_text(encoding='utf-8'))
        if datos.get('cierre_confirmado') and datos.get('n_recibidas', 0) >= 12000:
            archivos.append(meta.with_suffix('.csv'))
        else:
            omitidas.append(f'{meta.name}: captura corta (menos de 12000 muestras) o sin cierre confirmado; no comparable con el protocolo.')
    resultados = []
    for archivo in archivos:
        try:
            resultados.append(analizar(archivo))
        except (ValueError, OSError) as error:
            omitidas.append(f'{archivo.name}: {error}')
    destino = ROOT / 'Validacion_10_pruebas'
    destino.mkdir(exist_ok=True)
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Comparativo automático'
    detalle = libro.create_sheet('Criterio y trazabilidad')
    hoja.append(['Comparación automática de todas las capturas guardadas'])
    hoja.append(['Se actualiza al terminar una captura del panel. Lectura de CSV originales sin rellenar resultados a mano.'])
    hoja.append(['Concordancia = coincidencia temporal del aviso registrado con el criterio automático de cambio RMS.'])
    hoja.append(['La tabla evalúa señales y funcionamiento del aviso. La validación de cavitación requiere una referencia hidráulica independiente.'])
    hoja.append(['Prueba', 'Referencia RMS (cuentas ADC)', 'Señal alterada RMS (cuentas ADC)',
                 'Cambio (%)', 'Activaciones nuevas', 'Concordancia (%)',
                 'Muestras recibidas (%)', 'Demora mediana (s)', 'Situación'])
    detalle.append(['Prueba', 'CSV original', 'Duración (s)', 'Inicio referencia (s)', 'Fin referencia (s)',
                    'Coincidencias (s)', 'Segundos comparados', 'Aviso inicial activo', 'Segundos válidos',
                    'Periodos alterados por criterio (s)'])
    cantidad_filas = max(1, len(resultados))
    ultima_fuente = len(resultados) + 1
    fila_total = cantidad_filas + 7
    for i in range(1, cantidad_filas + 1):
        fila = i + 5
        if i <= len(resultados):
            r = resultados[i - 1]
            fuente = i + 1
            hoja.append([i, r['base'], r['alterada'],
                         f'=IF(OR(B{fila}="",C{fila}="",B{fila}=0),"",(C{fila}-B{fila})/B{fila})',
                         r['avisos'],
                         f'=IF(\'Criterio y trazabilidad\'!G{fuente}=0,"Sin datos",\'Criterio y trazabilidad\'!F{fuente}/\'Criterio y trazabilidad\'!G{fuente})',
                         r['cobertura'], r['demora'], 'Ver criterio' if r['base'] else 'Sin referencia'])
            detalle.append([i, r['csv'], r['duracion'], r['inicio_base'], r['fin_base'],
                            r['coincidencias'], r['comparados'],
                            'Sin registro' if r['aviso_inicial'] is None else ('Sí' if r['aviso_inicial'] else 'No'),
                            r['segundos_validos'], str(r['episodios'])])
        else:
            hoja.append([i, None, None, None, None, None, None, None, 'Sin captura'])
    hoja.append([])
    hoja.append(['Capturas procesadas', len(resultados), 'Concordancia global',
                 f'=IF(SUM(\'Criterio y trazabilidad\'!G2:G{max(2,ultima_fuente)})=0,"Sin datos",SUM(\'Criterio y trazabilidad\'!F2:F{max(2,ultima_fuente)})/SUM(\'Criterio y trazabilidad\'!G2:G{max(2,ultima_fuente)}))',
                 'Discrepancia global', f'=IF(ISNUMBER(D{fila_total}),1-D{fila_total},"Sin datos")'])
    hoja.append(['El cambio detectado puede incluir rampas de parada. La demora se mide desde el criterio de señal hasta una nueva activación registrada.'])
    hoja.append(['Celda vacía = medida no disponible. La coincidencia de criterios relacionados mide consistencia interna y puede ser alta sin identificar cavitación.'])
    reglas = [
        'Versión del análisis: 1. Los tres primeros segundos deben corresponder a bomba apagada y lecturas válidas.',
        'Referencia automática: primer tramo de diez segundos válidos tras el segundo 3, con RMS medio > 1,25 veces el fondo inicial y CV ≤ 5 %. Esta regla es exploratoria.',
        'Cada RMS resume un segundo de datos sin media. Ventana válida: al menos 3800 muestras, salto máximo 5 ms y canales entre 5 y 4090.',
        'Cambio de señal: promedio de cinco segundos consecutivos válidos con diferencia absoluta ≥ 5 % durante dos segundos. Retorno al rango ≤ 3 %.',
        'Se excluyen referencia, datos insuficientes y segundos con RMS ≤ 1,25 veces el fondo inicial (apagado probable).',
        'Las rampas previas al apagado probable todavía pueden ser señal alterada. Una disminución de RMS no se atribuye automáticamente a cavitación.',
        'Señal alterada RMS: mediana de los RMS por segundo durante los periodos que activa el criterio automático.',
        'Aviso registrado: estado inferido entre transiciones del archivo _avisos.csv. Su ausencia no prueba un estado normal.',
        'El emparejamiento usa hora PC menos hora de inicio del archivo. Los retrasos de telemetría y del PC introducen incertidumbre.',
        'Concordancia: segundos donde ambos estados coinciden / segundos comparables. Es comprobación interna de un criterio relacionado con el firmware; no es exactitud del SVM ni de cavitación.',
        'Las capturas usadas para ajustar el criterio no constituyen evaluación independiente de detección. Las frecuencias y maniobras reales requieren evidencia del banco.',
        f'Selección: todas las capturas cerradas con al menos 12000 muestras de Registros_Protoboard. Las restantes se enumeran con su motivo de exclusión. Resultados generados {datetime.now().isoformat(timespec="seconds")}.',
    ]
    inicio_reglas = max(13, detalle.max_row + 2)
    for j, regla in enumerate(reglas, inicio_reglas):
        detalle.cell(j, 1, regla)
        detalle.merge_cells(start_row=j, start_column=1, end_row=j, end_column=10)
        detalle.row_dimensions[j].height = 38
    for j, texto in enumerate(omitidas, inicio_reglas + len(reglas)):
        detalle.cell(j, 1, texto)
        detalle.merge_cells(start_row=j, start_column=1, end_row=j, end_column=10)
        detalle.row_dimensions[j].height = 42
    for s in libro:
        s.sheet_view.showGridLines = False
        s.freeze_panes = 'B6' if s == hoja else 'C2'
        for row in s:
            for c in row:
                c.font = Font(name='Arial', size=11, color='24364a')
                c.alignment = Alignment(wrap_text=True, vertical='center')
        for col in range(1, s.max_column + 1):
            s.column_dimensions[s.cell(1, col).column_letter].width = 20
        for j in range(1, s.max_row + 1):
            if s.row_dimensions[j].height is None:
                s.row_dimensions[j].height = 32
        encabezado = 5 if s == hoja else 1
        s.row_dimensions[encabezado].height = 48
        for c in s[encabezado]:
            c.fill = PatternFill('solid', fgColor='16324f')
            c.font = Font(name='Arial', size=11, color='FFFFFF', bold=True)
    for j in (1, 2, 3, 4, fila_total+1, fila_total+2):
        hoja.merge_cells(start_row=j, start_column=1, end_row=j, end_column=9)
    for j in range(6, 6+cantidad_filas):
        for col in (4, 6, 7): hoja.cell(j, col).number_format = '0.0%'
        for col in (2, 3, 8): hoja.cell(j, col).number_format = '0.0'
    for col in (4, 6): hoja.cell(fila_total, col).number_format = '0.0%'
    detalle.column_dimensions['B'].width = 48
    detalle.column_dimensions['J'].width = 42
    chart = BarChart()
    chart.title = 'Referencia frente a señal alterada'
    chart.y_axis.title = 'RMS (cuentas ADC)'
    chart.x_axis.title = 'Captura'
    if resultados:
        chart.add_data(Reference(hoja, min_col=2, max_col=3, min_row=5, max_row=5 + len(resultados)), titles_from_data=True)
        chart.set_categories(Reference(hoja, min_col=1, min_row=6, max_row=5 + len(resultados)))
        chart.width = 26; chart.height = 9
        hoja.add_chart(chart, f'A{fila_total+4}')
    # Curvas nativas de Excel: las series y sus valores viajan dentro del libro.
    curvas = libro.create_sheet('Gráficas de las pruebas', 1)
    datos_curvas = libro.create_sheet('Datos de las gráficas')
    curvas.append(['Lecturas reales y avisos de cada prueba'])
    curvas.append(['Celeste: RMS por segundo. Verde: referencia. Rojo: RMS mientras el aviso registrado está activo.'])
    curvas.append(['Los huecos indican segundos sin calidad suficiente. Aviso de variación no equivale a diagnóstico validado de cavitación.'])
    for fila in (1, 2, 3):
        curvas.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=13)
        curvas.row_dimensions[fila].height = 30
    for i, r in enumerate(resultados):
        col = 1 + 7 * i
        encabezados = ['Tiempo (s)', 'RMS AC (cuentas ADC)', 'Referencia (cuentas ADC)',
                       'RMS con aviso (cuentas ADC)', 'Aviso registrado (0/1)',
                       'Criterio automático (0/1)']
        datos_curvas.cell(1, col, f"Prueba {i + 1}: {r['csv']}")
        for j, titulo in enumerate(encabezados):
            datos_curvas.cell(2, col + j, titulo)
        valores = r.get('rms_segundo', [])
        for k, valor in enumerate(valores):
            aviso = r.get('aviso_segundo', [None] * len(valores))[k]
            criterio = r.get('criterio_segundo', [None] * len(valores))[k]
            for j, v in enumerate([k + .5, valor, r['base'], valor if aviso == 1 else None, aviso, criterio]):
                datos_curvas.cell(k + 3, col + j, v)
        fila = 5 + 19 * i
        curvas.cell(fila, 1, f"Prueba {i + 1} · {r['csv']} · Duración: {r['duracion']:.1f} s")
        curvas.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=13)
        curva = ScatterChart()
        curva.title = f'Prueba {i + 1}: señal de corriente y referencia'
        curva.x_axis.title = 'Tiempo desde inicio de captura (s)'
        curva.y_axis.title = 'RMS AC (cuentas ADC)'
        curva.width = 27
        curva.height = 10
        curva.display_blanks = 'gap'
        for offset, color in [(1, '00A9C0'), (2, '25934A'), (3, 'D52B30')]:
            serie = Series(Reference(datos_curvas, min_col=col + offset, min_row=2, max_row=len(valores) + 2),
                           Reference(datos_curvas, min_col=col, min_row=3, max_row=len(valores) + 2),
                           title_from_data=True)
            serie.graphicalProperties.line.solidFill = color
            serie.graphicalProperties.line.width = 20000
            curva.series.append(serie)
        curvas.add_chart(curva, f'A{fila + 1}')
    reglas_extra = [
        'Cálculo RMS AC: x = CH0 − CH1; media = suma(x)/N; RMS AC = raíz(suma((x − media)²)/N). Unidad: cuentas ADC. N es el número de muestras válidas en un segundo.',
        'Cambio (%) = 100 × (mediana del RMS alterado − referencia RMS) / referencia RMS. La referencia es la media de diez RMS por segundo del tramo estable seleccionado.',
        'Tiempo de las curvas: centro de cada ventana de un segundo desde el inicio de captura. Las curvas usan los datos incorporados en la hoja Datos de las gráficas.',
    ]
    for texto in reglas_extra:
        j = detalle.max_row + 1
        detalle.cell(j, 1, texto)
        detalle.merge_cells(start_row=j, start_column=1, end_row=j, end_column=10)
        detalle.row_dimensions[j].height = 42
        detalle.cell(j, 1).alignment = Alignment(wrap_text=True, vertical='center')
    for s in (curvas, datos_curvas):
        s.sheet_view.showGridLines = False
        s.freeze_panes = 'A4' if s == curvas else 'B3'
        for row in s:
            for c in row:
                c.font = Font(name='Arial', size=11, color='24364A')
                c.alignment = Alignment(wrap_text=True, vertical='center')
        for c in s[1]:
            c.fill = PatternFill('solid', fgColor='16324F')
            c.font = Font(name='Arial', size=11, bold=True, color='FFFFFF')
        s.sheet_view.zoomScale = 85
    for col in range(1, datos_curvas.max_column + 1):
        datos_curvas.column_dimensions[datos_curvas.cell(2, col).column_letter].width = 23
    datos_curvas.row_dimensions[1].height = 48
    datos_curvas.row_dimensions[2].height = 44
    from excel_espectros import incorporar
    incorporar(libro, resultados, carpeta)
    from evaluar_svm import incorporar as incorporar_svm
    incorporar_svm(libro)
    from registro_tramos import incorporar as incorporar_etiquetas
    incorporar_etiquetas(libro,carpeta)
    from entrenar_svm_v2 import incorporar as incorporar_svm_v2
    incorporar_svm_v2(libro)
    from entrenar_svm_v3 import incorporar as incorporar_svm_v3
    incorporar_svm_v3(libro)
    from revisar_confusion_svm import incorporar as incorporar_revision
    incorporar_revision(libro)
    from entrenar_svm_v4 import incorporar as incorporar_svm_v4
    incorporar_svm_v4(libro)
    from svm_en_vivo import incorporar as incorporar_svm_live
    incorporar_svm_live(libro,carpeta)
    from revisar_svm_live import incorporar as incorporar_evaluacion_live
    incorporar_evaluacion_live(libro)
    from resumen_tesis import incorporar as incorporar_resumen
    incorporar_resumen(libro)
    from informe_sencillo import incorporar as incorporar_sencillo
    incorporar_sencillo(libro)
    destino_excel = destino / 'Registro_automatico_10_ensayos.xlsx'
    descriptor, temporal = tempfile.mkstemp(suffix='.xlsx', dir=destino)
    os.close(descriptor)
    try:
        libro.save(temporal)
        os.replace(temporal, destino_excel)
    finally:
        Path(temporal).unlink(missing_ok=True)
    historial = actualizar_historial_bomba(destino_excel)
    print(f'Excel actualizado: {historial}', flush=True)
    for r in resultados:
        print(r['csv'], 'referencia', r['base'], 'alterada', r['alterada'],
              'coincidencias', r['coincidencias'], '/', r['comparados'], flush=True)


if __name__ == '__main__':
    try:
        generar()
    except PermissionError:
        print('No se pudo actualizar el Excel. Cierra Funcionamiento de bomba.xlsx y Registro_automatico_10_ensayos.xlsx en Excel y ejecuta ACTUALIZAR_EXCEL.cmd.', flush=True)
        sys.exit(1)
