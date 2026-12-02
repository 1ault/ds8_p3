@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "PUERTO=rfc2217://localhost:4000"
set "MODULOS=config.py microgrid.py sensors.py actuators.py lcd_i2c.py clock.py storage.py net.py mqtt_client.py commands.py control.py inputs.py network_runner.py tasks.py utils.py rfid.py billetera.py app.py main.py"

rem --- Python: se prefiere el venv del proyecto (..\.venv) ---
for %%I in ("%~dp0..") do set "RAIZ=%%~fI"
set "PY=python"
if exist "%RAIZ%\.venv\Scripts\python.exe" set "PY=%RAIZ%\.venv\Scripts\python.exe"

echo ============================================================
echo  EV SmartCharge - subir los 19 modulos al Wokwi de VS Code
echo ============================================================
echo.
echo Pasos previos:
echo   1. Extension "Wokwi Simulator" instalada en VS Code (con licencia).
echo   2. VS Code: File -^> Open Folder -^>  %~dp0
echo   3. F1 -^> "Wokwi: Start Simulator"  (o abrir diagram.json y Play)
echo   4. Dejar la pestana de Wokwi VISIBLE: si se oculta, la simulacion
echo      se pausa y el puerto serie no responde.
echo.
echo El filesystem del simulador NO es persistente: cada vez que arrancas
echo la simulacion hay que volver a subir los archivos con este .bat.
echo.
pause

if not exist "wokwi.toml"   ( echo [ERROR] Falta wokwi.toml & pause & exit /b 1 )
if not exist "diagram.json" ( echo [ERROR] Falta diagram.json & pause & exit /b 1 )
if not exist "secretos.py" (
    echo [ERROR] Falta secretos.py con la clave CMD_KEY que firma los comandos.
    echo Copia secretos.example.py como secretos.py y pon la misma CMD_KEY
    echo que tiene el .env del backend.
    pause
    exit /b 1
)
if not exist *.uf2 (
    echo [ERROR] Falta el firmware de MicroPython ^(*.uf2^) en esta carpeta.
    echo Descargalo de https://micropython.org/download/RPI_PICO_W/
    echo con el nombre que figura en wokwi.toml.
    pause
    exit /b 1
)

"%PY%" -m mpremote --version >nul 2>nul
if errorlevel 1 (
    echo [ERROR] mpremote no esta instalado. Instalalo con:
    echo     "%PY%" -m pip install mpremote
    pause
    exit /b 1
)

echo.
echo Python: %PY%
echo Puerto: %PUERTO%
echo.
for %%f in (secretos.py %MODULOS%) do (
    echo   - %%f
    "%PY%" -m mpremote connect port:%PUERTO% fs cp "%%f" ":%%f"
    if errorlevel 1 (
        echo.
        echo [ERROR] Fallo la subida de %%f. Revisa:
        echo   - Que la simulacion este corriendo y la pestana de Wokwi visible.
        echo   - Que el puerto 4000 no este ocupado.
        echo   - Si dice "could not enter raw repl": clic en la pestana de
        echo     Wokwi, Ctrl+C y Ctrl+A, y vuelve a ejecutar este .bat.
        pause
        exit /b 1
    )
)

echo.
echo Reiniciando la Pico W (soft-reset: el reset completo corta el puerto serie del simulador)...
"%PY%" -m mpremote connect port:%PUERTO% soft-reset
if errorlevel 1 echo [AVISO] Archivos subidos; en la pestana de Wokwi presiona Ctrl+D.

echo.
echo ============================================================
echo  Listo. En el monitor serie debe verse:
echo    [ev] WiFi conectado: 10.10.0.x
echo    [ev] reloj sincronizado ...
echo    [ev] evento online
echo  Luego arranca el backend:  .venv\Scripts\python -m backend.main
echo  y abre el panel:           http://127.0.0.1:WEB_PORT  (8765 por defecto)
echo ============================================================
pause
