"""Rótulos y explicaciones visibles del panel de adquisición."""
ROTULOS = {
    'canales': ('Señal del sensor y referencia eléctrica', 'Nivel digital', 'cuentas ADC',
                'Azul: señal del SCT (CH0). Violeta: referencia eléctrica (CH1). Una cuenta ADC es un paso de la lectura digital, entre 0 y 4095.'),
    'diferencia': ('Señal del sensor respecto de su referencia', 'Nivel de señal', 'cuentas ADC',
                   'La diferencia CH0 − CH1 muestra las variaciones de la señal. La curva naranja suaviza la vista. Los cortes indican datos faltantes.'),
    'limpia': ('Señal suavizada alrededor de cero', 'Variación de señal', 'cuentas ADC',
               'Permite ver la forma de la señal tras suavizarla. El cálculo usa las lecturas originales.'),
    'intervalos': ('Tiempo entre dos lecturas', 'Intervalo', 'µs',
                    'µs significa microsegundo. A 4000 lecturas por segundo, el intervalo esperado es 250 µs. Los picos señalan retrasos.'),
    'sin_dc': ('Señal antes y después de quitar el promedio', 'Nivel de señal', 'cuentas ADC',
               'Al quitar el promedio, la señal queda centrada en cero y se puede medir su parte alterna.'),
    'hann': ('Señal preparada para analizar frecuencias', 'Nivel ponderado', 'cuentas ADC',
             'La ventana Hann reduce el peso de los extremos del fragmento para calcular el espectro.'),
    'ventanas': ('Fragmento de señal que se está analizando', 'Nivel de señal', 'cuentas ADC',
                 'Cada ventana contiene 2048 lecturas. El eje horizontal indica segundos desde el inicio de la captura.'),
    'fft': ('Amplitud de las frecuencias de la señal', 'Amplitud pico', 'cuentas ADC',
            'Hz significa ciclos por segundo. Un pico cerca de 30 o 60 Hz puede acompañar la salida del variador a esa frecuencia. La amplitud depende de la calibración.'),
    'psd': ('Distribución de la variación entre frecuencias', 'Densidad de señal', 'cuentas ADC²/Hz',
            'Esta densidad muestra dónde se concentra la variación. Su integral en una banda se expresa en cuentas ADC². La escala vertical es logarítmica.'),
}

CARACTERISTICAS = ['RMS (cuentas ADC)', 'Dispersión (cuentas ADC)',
                   'Forma de los picos (sin unidad)', 'Pico / RMS (sin unidad)',
                   'Frecuencia principal (Hz)', 'Centro del espectro (Hz)',
                   'Distribución espectral (0 a 1)', 'Variación de 100–500 Hz (cuentas ADC²)']

FORMULAS = {
    'canales': 'CH0 y CH1 son lecturas del convertidor de 12 bits, de 0 a 4095 cuentas ADC. Tiempo = marca de adquisición en microsegundos / 1 000 000, en segundos.',
    'diferencia': 'x = CH0 − CH1, en cuentas ADC. Tiempo en segundos desde el inicio de captura.',
    'limpia': 'Se aplica un filtro Butterworth pasa bajos de orden 4, hacia adelante y atrás, y se resta el promedio del tramo visible. Resultado en cuentas ADC. El corte se elige en Hz.',
    'intervalos': 'Intervalo = tiempo de la lectura actual − tiempo de la lectura anterior, en microsegundos (µs). Intervalo objetivo = 1 000 000 / 4000 = 250 µs.',
    'sin_dc': 'promedio = Σx / N; señal centrada = x − promedio, en cuentas ADC. x = CH0 − CH1; N es el número de lecturas de la ventana.',
    'hann': 'Señal ponderada = (x − promedio) × w[n], en cuentas ADC. w[n] = 0,5 − 0,5 cos(2πn/N) es la ventana Hann periódica, sin unidad.',
    'ventanas': 'Cada ventana contiene N = 2048 lecturas. A 4000 lecturas/s ocupa aproximadamente 0,512 s si las lecturas son continuas. La altura es CH0 − CH1 en cuentas ADC.',
    'fft': 'Amplitud[k] = 2 × |FFT((x − promedio) × Hann)[k]| / ΣHann. Para los extremos de frecuencia se usa factor 1. Amplitud en cuentas ADC; frecuencia[k] = k × fs / N, en Hz. fs es la frecuencia de muestreo.',
    'psd': 'Welch promedia |FFT(segmento × Hann)|² / (fs × ΣHann²), con el factor unilateral correspondiente. Resultado en cuentas ADC²/Hz. La suma de densidad × paso de frecuencia en una banda se expresa en cuentas ADC².',
}
