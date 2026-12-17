"""Conversión de predicción a indicador. Nunca emite mando J4."""
FIRMWARE_LED_SVM='ADC-20261130-LED-SVM-1'


def comando_led(estado,reloj_muestra,ahora):
    if not reloj_muestra or ahora-reloj_muestra[2]>1:return b'U'
    clase=estado.get('estado')
    if clase in ('normal','posible_cavitacion','lecturas_insuficientes'):
        if (ahora-estado.get('reloj',0)>2.5 or
                reloj_muestra[1]/1e6-estado.get('fin_s',0)>2.5):return b'U'
    return {'normal':b'N','posible_cavitacion':b'C','esperando_normal':b'W',
            'esperando_arranque':b'W','calibrando':b'B','referencia_lista':b'W'}.get(clase,b'U')
