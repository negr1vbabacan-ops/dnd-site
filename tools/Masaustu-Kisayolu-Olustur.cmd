@echo off
rem Masaustune "Vaelthar Guncelle ve Baslat" kisayolu olusturur (OneDrive masaustu dahil).
chcp 65001 >nul
set "TARGET=%~dp0Vaelthar-Guncelle-Baslat.cmd"
set "WORKDIR=%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Vaelthar Guncelle ve Baslat.lnk')); $s.TargetPath=[IO.Path]::GetFullPath($env:TARGET); $s.WorkingDirectory=[IO.Path]::GetFullPath($env:WORKDIR); $s.Description='Vaelthar: guncelle ve sunucuyu baslat'; $s.Save(); Write-Host ('Kisayol olusturuldu: ' + (Join-Path $d 'Vaelthar Guncelle ve Baslat.lnk'))"
if errorlevel 1 (echo Kisayol olusturulamadi.) 
pause
