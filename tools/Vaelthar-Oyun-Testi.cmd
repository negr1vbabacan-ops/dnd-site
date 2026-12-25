@echo off
rem Otomatik uctan uca oyun testi. Cift tikla: hizli mod (sahte DM, kotasiz). "canli" yazarsan gercek DM (kota harcar).
cd /d "%~dp0\.."
if not exist ".venv\Scripts\python.exe" (
  echo Proje ortami eksik: .venv yok. Once tools\Vaelthar-Guncelle-Baslat.cmd dosyasini calistirin.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import playwright" 2>nul
if errorlevel 1 (
  echo Playwright kuruluyor...
  ".venv\Scripts\python.exe" -m pip install -r tools\requirements-e2e.txt
  ".venv\Scripts\python.exe" -m playwright install chromium
)
if /i "%~1"=="canli" (
  ".venv\Scripts\python.exe" -B tools\e2e_play.py --live
) else (
  ".venv\Scripts\python.exe" -B tools\e2e_play.py
)
set "result=%errorlevel%"
for /f "delims=" %%d in ('dir /b /ad /o-n "PLAYTEST_LOGS\e2e" 2^>nul') do (
  start "" "PLAYTEST_LOGS\e2e\%%d\report.html"
  goto :done
)
:done
pause
exit /b %result%
