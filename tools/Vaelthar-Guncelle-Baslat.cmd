@echo off
rem Tek tik: eski sunucuyu kapat + git guncelle + bagimlilik/.env denetle + sunucuyu ac.
rem Ek arguman: --dry-run (hicbir sey degistirmez), --no-update, --check, --dev (gelistirici modu)
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0.."
set "VPY="
if exist ".venv\Scripts\python.exe" set "VPY=.venv\Scripts\python.exe"
if not defined VPY (
  where py >nul 2>nul && set "VPY=py -3"
)
if not defined VPY (
  where python >nul 2>nul && set "VPY=python"
)
if not defined VPY (
  echo Python bulunamadi. python.org'dan Python 3.13 kur ^(Add to PATH secili^) ve tekrar dene.
  pause
  exit /b 1
)
%VPY% -B "tools\guncelle_baslat.py" %*
set "RC=%errorlevel%"
if not "%RC%"=="0" (
  echo.
  echo Arac %RC% koduyla bitti. Pencere acik kaliyor; yukaridaki mesaji oku.
  pause
)
exit /b %RC%
