@echo off
rem Gelistirici modu: PROJECT\*.py degisince sunucu kendini yeniden baslatir. OYUN SIRASINDA KULLANMA:
rem prova odalari gecici veritabaninda tutuldugu icin her yeniden baslatmada sifirlanir.
call "%~dp0Vaelthar-Guncelle-Baslat.cmd" --dev %*
exit /b %errorlevel%
