@echo off
rem Gelistirici modu: PROJECT\*.py degisince sunucu kendini yeniden baslatir. OYUN SIRASINDA KULLANMA:
rem masa her degisiklikte birkac saniye kesilir (oyun kaydi durur: KAYITLAR\oyun.sqlite).
call "%~dp0Vaelthar-Guncelle-Baslat.cmd" --dev %*
exit /b %errorlevel%
