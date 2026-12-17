"""Evaluación exploratoria offline, sin conexión con LED ni J4."""
import json
from pathlib import Path
import numpy as np
import joblib
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from sklearn.metrics import confusion_matrix
from filtro_visual import espectro_temporal
from analizar_adc import procesar, NOMBRES

ROOT = Path(__file__).resolve().parents[1]
DESTINO = ROOT / 'Validacion_10_pruebas'


def metricas(y, pred):
    tn, fp, fn, tp = map(int, confusion_matrix(y, pred, labels=[0, 1]).ravel())
    return dict(tn=tn, fp=fp, fn=fn, tp=tp,
                exactitud=(tn+tp)/len(y), sensibilidad=tp/(tp+fn) if tp+fn else None,
                especificidad=tn/(tn+fp) if tn+fp else None)


def modelo():
    return make_pipeline(StandardScaler(), SVC(C=1.0, kernel='rbf', gamma='scale', class_weight='balanced'))


def ejecutar():
    etiquetas = json.loads((DESTINO/'intervalos_confirmados.json').read_text(encoding='utf-8'))['ensayos']
    registros = []
    resumen = []
    # Desarrollo congelado: las nuevas pruebas nunca entran por accidente al entrenamiento.
    nombres = ['adc_continuo_20261124_165622_738610', 'adc_continuo_20261124_170244_297021',
               'adc_continuo_20261124_170847_323288', 'adc_continuo_20261124_171715_425558']
    for grupo, nombre in enumerate(nombres):
        e = etiquetas[nombre]
        a = np.loadtxt(ROOT/'Registros_Protoboard'/f'{nombre}.csv', delimiter=',', skiprows=1, usecols=range(5))
        a[:, 1] -= a[0, 1]
        inicio, fin = e['cavitacion_inicio_cronometro_s'], e['normalidad_retorno_cronometro_s']
        # No se presume normalidad antes de mover la válvula: solo retorno confirmado.
        rangos = [(inicio+2, fin-2, 1), (fin+2, min(a[-1,1]/1e6, e['duracion_cronometro_s'])-1, 0)]
        aceptadas = [0, 0]
        rechazadas = 0
        for l, r, clase in rangos:
            datos = a[(a[:,1] >= l*1e6) & (a[:,1] < r*1e6)]
            for k in range(0, len(datos)-511, 512):
                v = datos[k:k+512]
                if not np.all((v[:,2:4] > 4) & (v[:,2:4] < 4091)):
                    rechazadas += 1
                    continue
                res, estado = espectro_temporal(v, procesar, True)
                if res is None or not np.all(np.isfinite(res[4])):
                    rechazadas += 1
                    continue
                registros.append(dict(grupo=grupo, archivo=nombre, inicio_s=float(v[0,1]/1e6),
                                      fin_s=float(v[-1,1]/1e6), clase=clase, caracteristicas=list(map(float,res[4]))))
                aceptadas[clase] += 1
        resumen.append(dict(archivo=nombre, normal=aceptadas[0], cavitacion=aceptadas[1], rechazadas=rechazadas))
    x = np.array([r['caracteristicas'] for r in registros])
    y = np.array([r['clase'] for r in registros])
    grupos = np.array([r['grupo'] for r in registros])
    if len(nombres) != 4:
        raise ValueError('Este protocolo requiere exactamente los cuatro ensayos identificados; revisar el diseño antes de ampliarlo.')
    predicciones = np.full(len(y), -1)
    evaluaciones = []
    for prueba in range(3):
        train = (grupos < 3) & (grupos != prueba)
        test = grupos == prueba
        if len(np.unique(y[train])) != 2 or len(np.unique(y[test])) != 2:
            raise ValueError('Faltan segmentos de ambas clases en un ensayo de desarrollo.')
        m = modelo().fit(x[train], y[train])
        predicciones[test] = m.predict(x[test])
        evaluaciones.append(dict(tipo='Desarrollo: ensayo completo excluido', archivo=nombres[prueba], **metricas(y[test],predicciones[test])))
    train, test = grupos < 3, grupos == 3
    m = modelo().fit(x[train], y[train])
    predicciones[test] = m.predict(x[test])
    evaluaciones.append(dict(tipo='Cuarto ensayo reservado; modelo fijo', archivo=nombres[3], **metricas(y[test],predicciones[test])))
    for r, pred in zip(registros, predicciones):
        r['prediccion'] = int(pred)
        r['resultado'] = ('VP' if pred else 'FN') if r['clase'] else ('FP' if pred else 'VN')
    salida = dict(version=1, alcance='Evaluación preliminar a 60 Hz. Sin control de hardware.',
                  protocolo='SVM RBF C=1, gamma=scale, clases balanceadas; estandarización ajustada solo en entrenamiento. Tres ensayos de desarrollo y cuarto reservado. Ventanas 512 sin solapamiento; se excluyen huecos, saturación y bordes de eventos ±2 s. Normal solo tras retorno confirmado y hasta un segundo antes del fin más corto.',
                  limitaciones=['Etiquetas manuales comunicadas por usuario; no verificación hidráulica independiente del analista.',
                                'Duraciones CSV y cronómetro difieren; no se ha medido el desfase. Margen de dos segundos es una precaución, no una calibración de tiempo.',
                                'Pocas pruebas y ventanas correlacionadas: porcentajes por ventana no equivalen a tasa de éxito por ensayo.',
                                'No incluye como normales arranque, apagado ni movimiento de válvula; el resultado no demuestra robustez ante esas condiciones.',
                                'El cuarto ensayo fue inspeccionado descriptivamente antes de entrenar: reserva de entrenamiento, no evaluación ciega.',
                                'No se usa el color del LED para generar etiquetas. Sin validación para seguridad ni otras frecuencias.'],
                  caracteristicas=NOMBRES, ensayos=resumen, evaluaciones=evaluaciones, ventanas=registros)
    (DESTINO/'evaluacion_svm.json').write_text(json.dumps(salida,ensure_ascii=False,indent=2),encoding='utf-8')
    joblib.dump(m, DESTINO/'svm_preliminar_offline.joblib')
    print(json.dumps(dict(ensayos=resumen,evaluaciones=evaluaciones),ensure_ascii=True,indent=2))


def incorporar(libro):
    ruta = DESTINO/'evaluacion_svm.json'
    if not ruta.exists():
        return
    from openpyxl.styles import Font, Alignment, PatternFill
    from openpyxl.chart import BarChart, Reference
    from openpyxl.utils import get_column_letter
    datos = json.loads(ruta.read_text(encoding='utf-8'))
    nuevas = DESTINO/'pruebas_svm_fijo.json'
    if nuevas.exists():
        for e in json.loads(nuevas.read_text(encoding='utf-8')).values():
            datos['evaluaciones'].append(e)
            datos['ventanas'].extend(e['ventanas'])
            cronometro=f"{e['duracion_cronometro_s']:.2f} s" if e['duracion_cronometro_s'] is not None else 'sin uso; etiquetas del panel'
            datos['limitaciones'].append(f"Prueba nueva {e['archivo']}: CSV {e['duracion_csv_s']:.2f} s; cronómetro {cronometro}. {e['muestras_faltantes']} muestras faltantes; {e['rechazadas']} ventanas rechazadas. Modelo congelado SHA256: {e['modelo_sha256']}.")
            if e.get('protocolo_especifico'):
                datos['limitaciones'].append(e['protocolo_especifico'])
                for tramo in e.get('tramos',[]):
                    datos['limitaciones'].append(f"Tramo {'cavitación' if tramo['clase'] else 'normal'} {tramo['inicio_s']:.2f}–{tramo['fin_s']:.2f} s: {tramo['ventanas']} ventanas; FP={tramo.get('fp','no evaluable')}, FN={tramo.get('fn','no evaluable')}.")
                for etapa in e.get('etapas',[]):
                    datos['limitaciones'].append(f"Sin cavitación: {etapa['etapa']}, {etapa['inicio_s']:.2f}–{etapa['fin_s']:.2f} s: {etapa['fp']} falsas alarmas en {etapa['ventanas']} ventanas evaluadas. Son segmentos, no episodios de alarma.")
    s = libro.create_sheet('SVM preliminar', 1)
    for texto in [datos['alcance'], datos['protocolo'], *datos['limitaciones']]:
        s.append([texto]); s.merge_cells(start_row=s.max_row,start_column=1,end_row=s.max_row,end_column=10)
        s.row_dimensions[s.max_row].height=60
    cabecera=s.max_row+2
    for j,t in enumerate(['Evaluación','Archivo','Verdaderos negativos','Falsos positivos','Falsos negativos','Verdaderos positivos','Exactitud por ventana','Sensibilidad','Especificidad'],1): s.cell(cabecera,j,t)
    for e in datos['evaluaciones']:
        s.append([e['tipo'],e['archivo'],e['tn'],e['fp'],e['fn'],e['tp'],e['exactitud'],e['sensibilidad'],e['especificidad']])
        for j in (7,8,9): s.cell(s.max_row,j).number_format='0.0%'
    ch=BarChart();ch.title='Resultados fuera de entrenamiento por ventana';ch.y_axis.title='Cantidad de ventanas';ch.x_axis.title='Ensayo evaluado'
    fin_resultados=cabecera+len(datos['evaluaciones'])
    ch.add_data(Reference(s,min_col=3,max_col=6,min_row=cabecera,max_row=fin_resultados),titles_from_data=True)
    ch.set_categories(Reference(s,min_col=2,min_row=cabecera+1,max_row=fin_resultados));ch.width=29;ch.height=11
    s.add_chart(ch,f'A{fin_resultados+3}')
    detalle=libro.create_sheet('Ventanas SVM')
    detalle.append(['Archivo','Inicio (s)','Fin (s)','Condición reportada (0 normal; 1 cavitación)','Predicción (0/1)','Resultado',*datos['caracteristicas']])
    for r in datos['ventanas']: detalle.append([r['archivo'],r['inicio_s'],r['fin_s'],r['clase'],r['prediccion'],r['resultado'],*r['caracteristicas']])
    for hoja in (s,detalle):
        hoja.sheet_view.showGridLines=False;hoja.sheet_view.zoomScale=85
        hoja.freeze_panes=f'C{cabecera+1}' if hoja==s else 'C2'
        for fila in hoja:
            for c in fila:
                c.font=Font(name='Arial',size=11,color='24364A');c.alignment=Alignment(wrap_text=True,vertical='center')
        for j in range(1,hoja.max_column+1): hoja.column_dimensions[get_column_letter(j)].width=23
        hoja.column_dimensions['A'].width=44
        if hoja==s: hoja.column_dimensions['B'].width=48
        h=cabecera if hoja==s else 1
        hoja.row_dimensions[h].height=75
        for c in hoja[h]: c.fill=PatternFill('solid',fgColor='16324F');c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')
    for j in range(cabecera+1,fin_resultados+1): s.row_dimensions[j].height=70


if __name__ == '__main__': ejecutar()
