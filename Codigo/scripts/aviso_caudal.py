"""Criterio exploratorio calibrado con cierres parciales del 19-11-2026."""
from collections import deque
import math


class AvisoCaudal:
    def __init__(self):
        self.muestras = deque()
        self.base = None
        self.activo = False
        self.cambio_pct = None
        self.alto_desde = None

    def actualizar(self, tiempo, rms, base, estado):
        if (estado != 2 or base <= 0 or
                not all(math.isfinite(v) for v in (tiempo, rms, base))):
            self.__init__()
            return
        if self.base != base or (self.muestras and
                not 0 < tiempo - self.muestras[-1][0] <= 1):
            self.__init__()
        self.base = base
        self.muestras.append((tiempo, rms))
        while self.muestras and self.muestras[0][0] < tiempo - 5:
            self.muestras.popleft()
        if len(self.muestras) < 15 or tiempo - self.muestras[0][0] < 4.5:
            return
        promedio = sum(v for _, v in self.muestras) / len(self.muestras)
        self.cambio_pct = 100 * (promedio / base - 1)
        if abs(self.cambio_pct) >= 5:
            if self.alto_desde is None:
                self.alto_desde = tiempo
            if tiempo - self.alto_desde >= 2:
                self.activo = True
        else:
            self.alto_desde = None
            if abs(self.cambio_pct) <= 3:
                self.activo = False
