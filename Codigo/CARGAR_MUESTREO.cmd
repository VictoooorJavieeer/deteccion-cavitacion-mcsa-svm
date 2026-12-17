@echo off
cd /d "%~dp0"
echo Preparando firmware actual del proyecto ensayo_vfd...
"%USERPROFILE%\.platformio\penv\Scripts\platformio.exe" run
if errorlevel 1 (
    echo No se cargara nada: fallo la compilacion.
    pause
    exit /b 1
)
echo Cierra el monitor serie. Usa el puente USB solo para programar.
echo La bomba debe estar detenida para realizar la carga.
echo Entra en modo de programacion con BOOT y RESET como en las cargas anteriores.
pause
call "%~dp0CARGAR_SIN_STUB.cmd" rapida
