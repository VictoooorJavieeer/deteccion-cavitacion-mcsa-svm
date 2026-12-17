"""Observación V4: solo lecturas y CSV; ninguna orden a placa o entrenamiento."""
# GUÍA: este archivo usa el modelo ya entrenado para analizar la corriente.
# Entrega predicciones al panel; no confirma cavitación ni controla J4.

import csv
import hashlib
import json
import queue
import threading
import time
from datetime import datetime
from pathlib import Path
import joblib
import numpy as np
from entrenar_svm_v3 import vector, normalizar
from analizar_adc import procesar
from filtro_visual import espectro_temporal

ROOT=Path(__file__).resolve().parents[1]


# 1. Análisis: prepara la referencia y decide qué indica cada segundo de señal.
class MotorV4:
    # Recibe el modelo guardado y empieza una sesión sin referencia.
    def __init__(self,bundle,exigir_referencia_completa=False):
        self.exigir_referencia_completa=exigir_referencia_completa;self.cal_tiempos=[]
        self.modelo=bundle['modelo'];self.inicio=None;self.fin_normal=None
        self.base=None;self.cal=[];self.buffer=np.empty((0,7));self.bins={}
        self.estado='esperando_normal';self.ultimo_fin=None

    # Una marca permite iniciar la referencia o cancelar una preparación demasiado corta.
    def marcar(self,condicion,t):
        if self.base is not None:return
        if condicion=='normal':
            if self.inicio is None:
                self.inicio=t;self.fin_normal=None;self.cal=[];self.cal_tiempos=[];self.bins={};self.buffer=np.empty((0,7));self.estado='calibrando'
        elif self.inicio is not None:
            self.fin_normal=t
            if t<self.inicio+9:
                self.inicio=None;self.cal=[];self.bins={};self.buffer=np.empty((0,7));self.estado='normal_demasiado_corto'

    # Revisa que haya suficientes lecturas repartidas en el tiempo, sin pausas grandes.
    # Tener datos suficientes no demuestra que la bomba esté funcionando normalmente.
    def calidad_referencia(self):
        """Cobertura temporal de las ventanas válidas, sin asumir que son normales."""
        tiempos=self.cal_tiempos
        cobertura=sum(b-a for a,b in tiempos)
        extension=tiempos[-1][1]-tiempos[0][0] if tiempos else 0
        hueco=max((b[0]-a[1] for a,b in zip(tiempos,tiempos[1:])),default=0)
        return dict(suficiente=bool(len(tiempos)>=25 and cobertura>=3 and extension>=4 and hueco<=.3),
                    ventanas=len(tiempos),cobertura_s=float(cobertura),extension_s=float(extension),hueco_max_s=float(hueco))

    # 2. Recibe lecturas nuevas y las analiza en grupos de 512.
    def datos(self,filas):
        eventos=[]
        if self.inicio is None or not len(filas):return eventos
        self.buffer=np.concatenate((self.buffer,filas))
        self.buffer=self.buffer[self.buffer[:,1]>=(self.inicio+2)*1e6]
        # Descarta 2 s iniciales y usa los 5 s siguientes para preparar la referencia.
        cal_fin=self.inicio+7
        while len(self.buffer)>=512:
            v=self.buffer[:512];self.buffer=self.buffer[512:]
            ini,fin=v[[0,-1],1]/1e6
            # Resume el tamaño, la forma y las frecuencias de este grupo de lecturas.
            res,_=espectro_temporal(v,procesar,True)
            vec=vector(res) if res is not None and np.all((v[:,2:4]>4)&(v[:,2:4]<4091)) else None
            if vec is not None and not np.all(np.isfinite(vec)):vec=None
            if fin<cal_fin and self.base is None:
                if vec is not None:
                    self.cal.append(vec);self.cal_tiempos.append((ini,fin))
            elif ini>=cal_fin:
                segundo=int(np.floor(ini))
                if fin<segundo+1:self.bins.setdefault(segundo,[]).append((ini,fin,vec))
        ultimo=float(filas[-1,1]/1e6)
        # Espera hasta los 9 s de preparación; si faltan datos, no habilita la clasificación.
        if self.base is None and ultimo>=self.inicio+9:
            calidad=self.calidad_referencia()
            if len(self.cal)<5 or (self.exigir_referencia_completa and not calidad['suficiente']):
                self.inicio=None;self.estado='referencia_insuficiente';self.buffer=np.empty((0,7));self.bins={}
                return [dict(estado=self.estado,subventanas=len(self.cal),calidad_referencia=calidad)]
            # Guarda valores centrales de referencia y los mantiene durante esta sesión.
            self.base=np.median(self.cal,axis=0);self.estado='referencia_lista'
            eventos.append(dict(estado='referencia_lista',inicio_s=self.inicio+2,fin_s=cal_fin,subventanas=len(self.cal),referencia=self.base.tolist(),calidad_referencia=calidad))
        if self.base is None:return eventos
        # Cada segundo completo recibe resultado, incluso si no tenía ninguna ventana válida.
        if self.ultimo_fin is None:self.ultimo_fin=int(np.floor(cal_fin))+1
        while self.ultimo_fin+1<=ultimo:
            s=self.ultimo_fin;self.ultimo_fin+=1
            v=[x for x in self.bins.pop(s,[]) if x[2] is not None]
            # Para evaluar un segundo exige varios grupos válidos y próximos entre sí.
            correcto=(len(v)>=4 and v[-1][1]-v[0][0]>=.5 and
                      all(b[0]-a[1]<=.3 for a,b in zip(v,v[1:])))
            e=dict(inicio_s=s,fin_s=s+1,subventanas=len(v),fraccion_positivos=None)
            if correcto:
                # Compara con lo aprendido: si al menos la mitad indica cavitación, genera aviso.
                # No vuelve a entrenar el modelo con estas lecturas.
                pred=self.modelo.predict([normalizar(x[2],self.base) for x in v])
                e['fraccion_positivos']=float(np.mean(pred));e['estado']='posible_cavitacion' if e['fraccion_positivos']>=.5 else 'normal'
            else:e['estado']='lecturas_insuficientes'
            self.estado=e['estado'];eventos.append(e)
        # No conserva intervalos anteriores a los ya emitidos.
        self.bins={k:v for k,v in self.bins.items() if k>=self.ultimo_fin}
        return eventos


# 3. Organización: analiza en segundo plano para no frenar la llegada de lecturas.
class ObservadorV4:
    def __init__(self,captura,referencia_automatica=True):
        self.referencia_automatica=referencia_automatica
        self.primer_tiempo=None;self.auto_intentada=False
        self.ruta=captura.with_name(captura.stem+'_svm_v4_live.csv')
        self.cola=queue.Queue(maxsize=64);self.mandos=queue.SimpleQueue();self.lock=threading.Lock()
        self.estado=dict(estado='esperando_normal',reloj=time.monotonic());self.descartados=0;self.cierre_confirmado=False
        # Carga la versión entrenada y comprueba que el archivo sea el esperado.
        path=ROOT/'Validacion_10_pruebas/svm_v4_offline.joblib'
        sha=hashlib.sha256(path.read_bytes()).hexdigest()
        info=json.loads((ROOT/'Validacion_10_pruebas/evaluacion_svm_v4.json').read_text(encoding='utf-8'))
        if sha!=info['modelo_v4_sha256']:raise ValueError('La V4 guardada no coincide con la candidata congelada')
        bundle=joblib.load(path)
        if bundle.get('version')!=4 or bundle.get('estrategia')!='mayoria_por_segundo':raise ValueError('Modelo V4 incompatible')
        self.sha=sha;self.motor=MotorV4(bundle,exigir_referencia_completa=True)
        self.hilo=threading.Thread(target=self.ejecutar,name='svm_observacion',daemon=True);self.hilo.start()

    # 4. Deja el resultado disponible para el panel y lo guarda con su tiempo en un CSV.
    def publicar(self,e,writer,archivo):
        e=dict(e,reloj=time.monotonic(),modelo_sha256=self.sha)
        with self.lock:self.estado=e
        writer.writerow([datetime.now().isoformat(),e.get('inicio_s'),e.get('fin_s'),e['estado'],e.get('fraccion_positivos'),e.get('subventanas'),self.sha,json.dumps(e.get('referencia'),ensure_ascii=False) if e.get('referencia') is not None else '',json.dumps(e.get('calidad_referencia'),ensure_ascii=False) if e.get('calidad_referencia') is not None else ''])
        archivo.flush()

    # Recibe grupos nuevos. Si no alcanza a procesarlos, informa el atraso.
    def alimentar(self,filas):
        try:self.cola.put_nowait(filas.copy())
        except queue.Full:
            self.descartados+=1
            with self.lock:self.estado=dict(estado='observador_atrasado',reloj=time.monotonic())

    def marcar(self,condicion,t):self.mandos.put((condicion,t))

    # Devuelve el último resultado sin modificarlo.
    def vista(self):
        with self.lock:return dict(self.estado)

    # Repite el ciclo: recibe datos, prepara la referencia, analiza y guarda los resultados.
    def ejecutar(self):
        try:
            with self.ruta.open('x',encoding='utf-8',newline='') as f:
                w=csv.writer(f);w.writerow(['hora_pc','inicio_csv_s','fin_csv_s','estado_svm','fraccion_positivos','subventanas_validas','modelo_sha256','referencia_vector','calidad_referencia'])
                self.publicar(dict(estado='esperando_normal'),w,f)
                while True:
                    try:filas=self.cola.get(timeout=.1)
                    except queue.Empty:filas=False
                    while not self.mandos.empty():
                        condicion,t=self.mandos.get_nowait();sin_referencia=self.motor.base is None
                        self.auto_intentada=True  # Una marca humana tiene prioridad sobre el inicio asumido.
                        self.motor.marcar(condicion,t)
                        if sin_referencia:self.publicar(dict(estado=self.motor.estado),w,f)
                    if filas is None:break
                    if filas is False:continue
                    self.preparar_referencia_automatica(filas,w,f)
                    for e in self.motor.datos(filas):self.publicar(e,w,f)
                self.cierre_confirmado=True
        except Exception as e:
            with self.lock:self.estado=dict(estado='error_svm',error=str(e),reloj=time.monotonic())

    # 5. Inicio automático: espera 10 s de lecturas antes de preparar la referencia.
    # La bomba debe comenzar normal; el programa lo supone, no lo confirma.
    def preparar_referencia_automatica(self,filas,writer,archivo):
        """Referencia de inicio asumido normal; nunca crea etiquetas humanas."""
        if not self.referencia_automatica or self.auto_intentada or not len(filas):return
        if self.motor.base is not None or self.motor.inicio is not None:
            self.auto_intentada=True
            return
        primero=float(filas[0,1]/1e6);ultimo=float(filas[-1,1]/1e6)
        if self.primer_tiempo is None:
            self.primer_tiempo=primero
            self.publicar(dict(estado='esperando_arranque'),writer,archivo)
        if ultimo-self.primer_tiempo<10:return
        # Empieza con muestras del lote actual, sin recuperar datos antiguos.
        self.auto_intentada=True
        self.motor.marcar('normal',max(primero,self.primer_tiempo+10))
        self.publicar(dict(estado='calibrando',origen_referencia='inicio_asumido_normal'),writer,archivo)

    # Pide terminar el trabajo pendiente y espera un momento al cierre.
    def cerrar(self):
        try:self.cola.put(None,timeout=.5)
        except queue.Full:
            with self.lock:self.estado=dict(estado='observador_atrasado',reloj=time.monotonic())
            return
        self.hilo.join(timeout=2)


# 6. Excel: reúne las predicciones guardadas en una hoja del mismo libro.
def incorporar(libro,carpeta):
    from openpyxl.styles import Font,Alignment,PatternFill
    from openpyxl.utils import get_column_letter
    hoja=libro.create_sheet('SVM en vivo observado',1)
    hoja.append(['Predicciones experimentales registradas en vivo. No son confirmación de cavitación ni etiquetas para entrenar. La referencia se mantiene congelada durante la sesión. En capturas nuevas puede proceder del inicio asumido normal, sin confirmación humana; consultar el modo de referencia de la captura.'])
    hoja.merge_cells('A1:H1');hoja.row_dimensions[1].height=60
    hoja.append(['Captura','Hora PC','Inicio CSV (s)','Fin CSV (s)','Estado SVM','Fracción positiva','Subventanas válidas','SHA256 modelo'])
    for ruta in sorted(carpeta.glob('*_svm_v4_live.csv')):
        meta=ruta.with_name(ruta.name.removesuffix('_svm_v4_live.csv')+'.json')
        if not meta.exists() or not json.loads(meta.read_text(encoding='utf-8')).get('svm_cierre_confirmado'):continue
        with ruta.open(encoding='utf-8',newline='') as f:
            for r in csv.DictReader(f):
                hoja.append([ruta.name.removesuffix('_svm_v4_live.csv'),r['hora_pc'],
                             float(r['inicio_csv_s']) if r['inicio_csv_s'] else None,
                             float(r['fin_csv_s']) if r['fin_csv_s'] else None,r['estado_svm'],
                             float(r['fraccion_positivos']) if r['fraccion_positivos'] else None,
                             int(r['subventanas_validas']) if r['subventanas_validas'] else None,r['modelo_sha256']])
    if hoja.max_row==2:
        hoja.append(['Todavía no hay capturas cerradas con predicciones del observador en vivo.']);hoja.merge_cells('A3:H3')
    hoja.freeze_panes='C3';hoja.sheet_view.showGridLines=False
    for row in hoja:
        for c in row:c.font=Font(name='Arial',size=11,color='24364A');c.alignment=Alignment(wrap_text=True,vertical='center')
    for col in range(1,9):hoja.column_dimensions[get_column_letter(col)].width=23
    hoja.column_dimensions['A'].width=46;hoja.column_dimensions['E'].width=34;hoja.column_dimensions['H'].width=40
    for j in range(2,hoja.max_row+1):hoja.row_dimensions[j].height=48
    for c in hoja[2]:c.fill=PatternFill('solid',fgColor='16324F');c.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')
