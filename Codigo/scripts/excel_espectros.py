"""Espectros de segmentos reales, incorporados al libro de ensayos."""
import numpy as np
from openpyxl.chart import ScatterChart, Reference, Series
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter
from analizar_adc import procesar
from filtro_visual import espectro_temporal


def incorporar(libro, resultados, carpeta):
    resumen = libro.create_sheet('FFT y PSD valores', 2)
    graficas = libro.create_sheet('FFT y PSD gráficas', 3)
    datos = libro.create_sheet('Datos FFT y PSD')
    validacion = libro.create_sheet('Evaluación de avisos')
    explicaciones = [
        'FFT: indica qué frecuencias contiene la corriente y su amplitud. Eje horizontal: Hz. Eje vertical: amplitud pico en cuentas ADC.',
        'PSD: indica cómo se distribuye la potencia de la variación de corriente por frecuencia. Unidad: cuentas ADC²/Hz. Su integral es potencia de señal, no potencia eléctrica en W.',
        'Se muestra un segmento representativo por condición: el segmento válido situado en el centro de la lista temporal de candidatos. No es el promedio de toda la prueba.',
        'Todos los segmentos tienen 512 muestras, aproximadamente 0,128 s. Resolución cercana a 7,81 Hz. No permite distinguir frecuencias muy próximas ni confirmar cavitación.',
        'Se usan únicamente muestras con índices consecutivos. Se admite interpolación temporal con jitter ≤10 % y deriva ≤25 % de un periodo; no se rellenan lecturas perdidas.',
        'Referencia: tramo estable elegido automáticamente. Señal alterada: periodos que activa el criterio de corriente; puede incluir parada o cambios de carga.',
        'Amplitud FFT = 2 × abs(FFT((x − media) × Hann))/suma(Hann); factor 1 en DC y Nyquist. x = CH0 − CH1. PSD: Welch con Hann y densidad de potencia.',
        'Potencia 100–500 Hz = suma(PSD × separación de frecuencias) en [100,500) Hz. RMS y amplitud son cuentas ADC; la conversión a amperios necesita calibración.',
    ]
    for texto in explicaciones:
        resumen.append([texto])
        resumen.merge_cells(start_row=resumen.max_row, start_column=1, end_row=resumen.max_row, end_column=10)
        resumen.row_dimensions[resumen.max_row].height = 40
    resumen.append(['Prueba', 'Condición de señal', 'Inicio (s)', 'Fin (s)', 'Resolución (Hz)',
                    'Pico FFT (Hz)', 'Amplitud pico (cuentas ADC)', 'Pico PSD (cuentas ADC²/Hz)',
                    'Potencia 100–500 Hz (cuentas ADC²)', 'RMS AC (cuentas ADC)'])
    graficas.append(['FFT y PSD de segmentos reales. Verde: referencia; rojo: señal alterada por criterio.'])
    graficas.merge_cells('A1:M1')
    graficas.row_dimensions[1].height = 36
    validacion.append(['Prueba', 'Activaciones nuevas', 'Aviso activo al iniciar', 'Cavitación por segundo confirmada independientemente', 'Verdaderos positivos', 'Falsos positivos', 'Falsos negativos', 'Verdaderos negativos'])
    validacion.append(['Cómo interpretar', 'Aviso y cavitación confirmada: verdadero positivo. Aviso sin cavitación confirmada: falso positivo. Cavitación confirmada sin aviso: falso negativo. Sin ambos: verdadero negativo.'])
    validacion.merge_cells('B2:H2')
    validacion.row_dimensions[2].height = 70
    for i, r in enumerate(resultados):
        validacion.append([i+1, r['avisos'] if r['aviso_inicial'] is not None else None, 'Sin registro' if r['aviso_inicial'] is None else ('Sí' if r['aviso_inicial'] else 'No'),
                           'Sin intervalos hidráulicos sincronizados', 'No evaluable', 'No evaluable', 'No evaluable', 'No evaluable'])
        a = np.loadtxt(carpeta / r['csv'], delimiter=',', skiprows=1, usecols=range(5))
        a[:, 1] -= a[0, 1]
        candidatos = {'Referencia': [], 'Señal alterada': []}
        if r['base'] is None:
            candidatos = {'Captura sin referencia': []}
        dt = np.diff(a[:, 1])
        cortes = np.r_[0, np.flatnonzero((np.diff(a[:, 0]) != 1) | (abs(dt-250) > 25)) + 1, len(a)]
        for ini, fin in zip(cortes[:-1], cortes[1:]):
            for k in range(ini, fin-511, 512):
                v = a[k:k+512]
                inicio, final = v[[0, -1], 1] / 1e6
                etiqueta = None
                if r['base'] is None:
                    etiqueta = 'Captura sin referencia'
                elif r['inicio_base'] is not None and inicio >= r['inicio_base'] and final < r['fin_base']:
                    etiqueta = 'Referencia'
                elif any(inicio >= x and final < y for x, y in r['episodios']):
                    etiqueta = 'Señal alterada'
                if etiqueta and np.all((v[:, 2:4] > 4) & (v[:, 2:4] < 4091)):
                    res, modo = espectro_temporal(v, procesar, True)
                    if res is not None:
                        candidatos[etiqueta].append((v, res))
        fila_g = 3 + 38*i
        graficas.cell(fila_g, 1, f"Prueba {i+1}: {r['csv']}")
        graficas.merge_cells(start_row=fila_g, start_column=1, end_row=fila_g, end_column=13)
        charts = []
        for titulo, unidad in [('FFT: amplitud por frecuencia', 'Amplitud pico (cuentas ADC)'),
                               ('PSD: potencia por frecuencia', 'PSD (cuentas ADC²/Hz)')]:
            ch = ScatterChart()
            ch.title = f'Prueba {i+1} · {titulo}'
            ch.x_axis.title = 'Frecuencia (Hz)'
            ch.y_axis.title = unidad
            ch.width, ch.height = 27, 9
            ch.display_blanks = 'gap'
            charts.append(ch)
        for j, (etiqueta, candidatos_grupo) in enumerate(candidatos.items()):
            if not candidatos_grupo:
                resumen.append([i+1, etiqueta + ': sin segmento válido'])
                continue
            v, res = candidatos_grupo[len(candidatos_grupo)//2]
            f, amp, fp, psd, caracteristicas = res
            pico = 1 + int(np.argmax(amp[1:]))
            resumen.append([i+1, etiqueta, v[0, 1]/1e6, v[-1, 1]/1e6, f[1]-f[0],
                            float(f[pico]), float(amp[pico]), float(np.max(psd)),
                            caracteristicas[-1], caracteristicas[0]])
            col = 1 + (i*2+j)*5
            datos.cell(1, col, f'Prueba {i+1}: {etiqueta}')
            for m, titulo in enumerate(['Frecuencia FFT (Hz)', 'Amplitud pico (cuentas ADC)', 'Frecuencia PSD (Hz)', 'PSD (cuentas ADC²/Hz)']):
                datos.cell(2, col+m, titulo)
            for m in range(len(f)):
                for n, valor in enumerate([f[m], amp[m], fp[m], psd[m]]):
                    datos.cell(m+3, col+n, float(valor))
            for n, ch in enumerate(charts):
                serie = Series(Reference(datos, min_col=col+2*n+1, min_row=3, max_row=2+len(f)),
                               Reference(datos, min_col=col+2*n, min_row=3, max_row=2+len(f)), title=etiqueta)
                serie.graphicalProperties.line.solidFill = '25934A' if j == 0 else 'D52B30'
                ch.series.append(serie)
        for n, ch in enumerate(charts):
            if ch.series:
                graficas.add_chart(ch, f'A{fila_g+1+18*n}')
    ultima = validacion.max_row+2
    validacion.cell(ultima, 1, 'Los CSV de corriente no contienen una referencia hidráulica por instante. La confirmación general del profesor no delimita cada evento; no se calculan tasas de éxito ni falsas alarmas a partir del mismo aviso que se evalúa.')
    validacion.merge_cells(start_row=ultima, start_column=1, end_row=ultima, end_column=8)
    validacion.row_dimensions[ultima].height = 75
    for s in (resumen, graficas, datos, validacion):
        s.sheet_view.showGridLines = False
        s.sheet_view.zoomScale = 85
        s.freeze_panes = 'C10' if s == resumen else 'B3'
        for row in s:
            for c in row:
                c.font = Font(name='Arial', size=11, color='24364A')
                c.alignment = Alignment(wrap_text=True, vertical='center')
                if c.row > 9 and s == resumen and c.column > 2:
                    c.number_format = '0.00'
        for c in s[9 if s == resumen else 1]:
            c.fill = PatternFill('solid', fgColor='16324F')
            c.font = Font(name='Arial', size=11, bold=True, color='FFFFFF')
        for col in range(1, s.max_column+1):
            s.column_dimensions[get_column_letter(col)].width = 21
        for row in range(1, s.max_row+1):
            if s.row_dimensions[row].height is None:
                s.row_dimensions[row].height = 42 if s != graficas else 20
    resumen.row_dimensions[9].height = 70
    datos.row_dimensions[1].height = 48
    datos.row_dimensions[2].height = 60
    validacion.row_dimensions[1].height = 80
