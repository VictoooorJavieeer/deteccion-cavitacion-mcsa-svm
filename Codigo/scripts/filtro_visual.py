"""Filtro de visualizacion; nunca altera CSV, FFT ni caracteristicas."""
import numpy as np
from scipy.signal import butter, sosfiltfilt


def filtrar(t, x, corte):
    t, x = np.asarray(t, float), np.asarray(x, float)
    salida = np.full(x.shape, np.nan)
    validos = np.isfinite(t) & np.isfinite(x)
    # Un intervalo malo corta el tramo; no invalida los 5 s del buzon.
    dt_total = np.diff(t)
    buenos = np.isfinite(dt_total) & (dt_total > 0)
    if not np.any(buenos):
        return salida
    nominal = np.median(dt_total[buenos])
    validos[1:] &= buenos & (np.abs(dt_total-nominal) <= .1*nominal)
    bordes = np.flatnonzero(np.diff(np.r_[False, validos, False]))
    for a, b in zip(bordes[::2], bordes[1::2]):
        if b-a < 32:
            continue
        ts, xs = t[a:b], x[a:b]
        dt = np.diff(ts)
        periodo = np.median(dt)
        if periodo <= 0 or np.max(np.abs(dt-periodo)) > .1*periodo:
            continue
        fs = (len(ts)-1)/(ts[-1]-ts[0])
        if not 0 < corte < fs/2:
            continue
        uniforme = np.linspace(ts[0], ts[-1], len(ts))
        y = sosfiltfilt(butter(4, corte, fs=fs, output='sos'),
                        np.interp(uniforme, ts, xs))
        salida[a:b] = np.interp(ts, uniforme, y)
    return salida


def espectro_disponible(ventana, procesar, aproximar=False):
    """Busca datos continuos reales; nunca rellena muestras perdidas."""
    resultado, estado = espectro_temporal(ventana, procesar, aproximar)
    if resultado is not None:
        return resultado, estado, ventana
    dt = np.diff(ventana[:, 1])
    periodo = float(np.median(dt))
    tolerancia = .1 * periodo if aproximar else 1.01
    cortes = np.r_[0, np.flatnonzero((np.diff(ventana[:, 0]) != 1) |
                     (dt <= 0) | (np.abs(dt - periodo) > tolerancia)) + 1, len(ventana)]
    for cantidad in (1024, 512):
        for inicio, fin in reversed(list(zip(cortes[:-1], cortes[1:]))):
            if fin - inicio < cantidad:
                continue
            tramo = ventana[fin-cantidad:fin]
            res, modo = espectro_temporal(tramo, procesar, aproximar)
            if res is not None:
                fs = (cantidad-1)*1e6/(tramo[-1, 1]-tramo[0, 1])
                return res, (f'{modo} | tramo continuo de {cantidad} muestras '
                             f'| resolución FFT {fs/cantidad:.2f} Hz; menor detalle'), tramo
    return None, estado, ventana


def espectro_temporal(ventana, procesar, aproximar=False):
    """Limites exploratorios, no criterio de validacion metrologica."""
    t, x = ventana[:, 1], ventana[:, 4]
    if not np.all(np.isfinite(ventana)) or not np.all(np.diff(ventana[:, 0]) == 1):
        return None, 'Sin espectro: faltan muestras; no se interpolan huecos'
    dt = np.diff(t)
    periodo = float(np.median(dt))
    if periodo <= 0 or np.any(dt <= 0):
        return None, 'Sin espectro: tiempos no crecientes'
    desvio = float(np.max(np.abs(dt-periodo)))
    if desvio <= 1.01:
        return procesar(x, 1e6/periodo), 'FFT/PSD estricta; senal sin filtro visual'
    uniforme = np.linspace(t[0], t[-1], len(t))
    # No basta comprobar intervalos: limita tambien la deriva acumulada.
    if aproximar and desvio <= .1*periodo and np.max(np.abs(t-uniforme)) <= .25*periodo:
        fs = (len(t)-1)*1e6/(t[-1]-t[0])
        return procesar(np.interp(uniforme, t, x), fs), 'FFT/PSD APROXIMADA: interpolacion lineal; sin filtro visual'
    return None, f'Sin espectro: jitter maximo {desvio:.1f} us; revisar adquisicion (o habilitar aproximacion si es pequeno)'
