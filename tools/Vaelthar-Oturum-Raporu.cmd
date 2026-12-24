@echo off
rem Son oyunun raporunu cikarir ve acar. Cift tikla; model cagrisi yok, kota harcamaz.
cd /d "%~dp0\.."
if not exist ".venv\Scripts\python.exe" (
  echo Proje ortami eksik: .venv yok. Once tools\Vaelthar-Guncelle-Baslat.cmd dosyasini calistirin.
  pause
  exit /b 1
)
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -B tools\session_report.py
if errorlevel 1 (
  pause
  exit /b 1
)
for /f "delims=" %%d in ('dir /b /a-d /o-n "PLAYTEST_LOGS\oturum\*.md" 2^>nul') do (
  start "" notepad "PLAYTEST_LOGS\oturum\%%d"
  goto :done
)
:done
exit /b 0
