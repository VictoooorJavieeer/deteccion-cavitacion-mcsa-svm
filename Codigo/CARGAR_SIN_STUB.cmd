@echo off
cd /d "%~dp0"
set "PIO_DIR=%USERPROFILE%\.platformio"
set "BUILD_DIR=.pio\build\esp32dev"
set "CARGA_BAUD=38400"
if /i "%~1"=="rapida" set "CARGA_BAUD=115200"
echo Cargando en COM11 a %CARGA_BAUD% baudios...
"%PIO_DIR%\penv\Scripts\python.exe" "%PIO_DIR%\packages\tool-esptoolpy\esptool.py" --chip esp32 --port COM11 --baud %CARGA_BAUD% --before no_reset --after no_reset --no-stub write_flash --no-compress --flash_mode dio --flash_freq 40m --flash_size 4MB 0x1000 "%BUILD_DIR%\bootloader.bin" 0x8000 "%BUILD_DIR%\partitions.bin" 0xe000 "%PIO_DIR%\packages\framework-arduinoespressif32\tools\partitions\boot_app0.bin" 0x10000 "%BUILD_DIR%\firmware.bin"
if errorlevel 1 (
    echo Carga incompleta. Copia el mensaje de error.
) else (
    echo Carga completada. Pulsa RESET en la PCB con BOOT suelto.
)
pause
