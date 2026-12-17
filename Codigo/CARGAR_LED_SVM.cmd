@echo off
cd /d "%~dp0"
echo Preparando ADC-20261130-LED-SVM-1. LED segun SVM; J4 MANUAL.
"%USERPROFILE%\.platformio\penv\Scripts\platformio.exe" run
if errorlevel 1 (
    echo Fallo la compilacion. No se cargara ningun archivo.
    pause
    exit /b 1
)
echo SUCCESS hasta aqui significa COMPILACION. Falta escribir la PCB.
echo Con bomba detenida, cierra panel y monitor serie.
echo Usa el puente de programacion habitual y entra con BOOT y RESET de la PCB.
echo Pulsa una tecla para iniciar la escritura por COM11.
pause
call "%~dp0CARGAR_SIN_STUB.cmd" rapida
