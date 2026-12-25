@echo off
rem Startet Passepartout. Beim ersten Mal werden die benoetigten Pakete eingerichtet.
setlocal
set "UMGEBUNG=%LOCALAPPDATA%\Passepartout\venv"
if exist "%UMGEBUNG%\bereit" goto start

where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>nul
if errorlevel 1 (
    echo Python 3.11 oder neuer wird benoetigt: https://www.python.org/downloads/
    pause
    exit /b 1
)
echo Passepartout wird einmalig eingerichtet. Das dauert einen Moment ...
%PY% -m venv "%UMGEBUNG%" || goto fehler
"%UMGEBUNG%\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r "%~dp0requirements.txt" || goto fehler
echo ok> "%UMGEBUNG%\bereit"

:start
start "" "%UMGEBUNG%\Scripts\pythonw.exe" "%~dp0start.py" %*
exit /b 0

:fehler
echo Die Einrichtung ist fehlgeschlagen. Bitte Internetverbindung pruefen und erneut starten.
pause
exit /b 1
