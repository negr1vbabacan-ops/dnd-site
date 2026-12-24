@echo off
cd /d "%~dp0\.."
if not exist ".venv\Scripts\python.exe" (
  echo Proje ortami eksik. tools\Vaelthar-Guncelle-Baslat.cmd dosyasini calistirin.
  if /i not "%~1"=="--check" pause
  exit /b 1
)
if /i "%~1"=="--check" (
  ".venv\Scripts\python.exe" -B tools\rehearsal_launcher.py --check
  exit /b
)
".venv\Scripts\python.exe" -B tools\rehearsal_launcher.py
set "result=%errorlevel%"
pause
exit /b %result%
