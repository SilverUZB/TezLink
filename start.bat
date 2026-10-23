@echo off
setlocal
title TezLink start
cd /d "%~dp0"

rem ---- Demo PIN sozlamalari ----
set "DISPATCHER_PIN=1234"
set "DRIVER_PIN=5678"

if not exist "%~dp0cloudflared.exe" (
  echo XATO: cloudflared.exe topilmadi. TezLink web papkasida bo'lishi kerak.
  pause
  exit /b 1
)

netstat -ano -p tcp | findstr /R /C:":8000 .*LISTENING" >nul
if not errorlevel 1 (
  echo.
  echo Port 8000 band. Avval ishlayotgan server CMD oynasiga o'tib Ctrl+C bosing,
  echo so'ng start.bat ni qayta ishga tushiring.
  pause
  exit /b 1
)

echo [1/3] Server ishga tushmoqda...
start "TezLink server" cmd /k "cd /d ""%~dp0"" && set ""DISPATCHER_PIN=%DISPATCHER_PIN%"" && set ""DRIVER_PIN=%DRIVER_PIN%"" && set ""BASE_URL=http://127.0.0.1:8000"" && python -m uvicorn main:app --host 127.0.0.1 --port 8000 --no-use-colors"

powershell -NoProfile -Command "$ready=$false; for($i=0;$i -lt 20;$i++){ try{$r=Invoke-WebRequest -Uri 'http://127.0.0.1:8000/' -UseBasicParsing -TimeoutSec 1; if($r.StatusCode -eq 200){$ready=$true;break}}catch{}; Start-Sleep -Milliseconds 500 }; if(-not $ready){Write-Output 'Server ishga tushmadi; server oynasidagi xatoni tekshiring.'; exit 1}"
if errorlevel 1 (
  pause
  exit /b 1
)

echo [2/3] Tunnel ochilmoqda...
if exist tunnel.log del /q tunnel.log
if exist tunnel_url.txt del /q tunnel_url.txt
start "TezLink tunnel" cmd /k ""%~dp0cloudflared.exe" tunnel --url http://127.0.0.1:8000 >> "%~dp0tunnel.log" 2>&1"

powershell -NoProfile -Command "$url=$null; for($i=0;$i -lt 90;$i++){ $log=Get-Content -Path 'tunnel.log' -Raw -ErrorAction SilentlyContinue; $match=[regex]::Match($log, 'https://[a-z0-9-]+\.trycloudflare\.com'); if($match.Success -and $log -match 'Registered tunnel connection'){ try{$page=Invoke-WebRequest -Uri ($match.Value + '/d') -UseBasicParsing -TimeoutSec 2; if($page.StatusCode -eq 200){$url=$match.Value;break}}catch{} }; Start-Sleep 1 }; if($url){ Set-Content -Path 'tunnel_url.txt' -Value $url -NoNewline } else { Write-Output 'Tunnel 90 soniyada ulanmagan yoki HTTPS sahifa ochilmagan. Tunnel CMD oynasi va tunnel.log faylini tekshiring.'; exit 1 }"
if errorlevel 1 (
  pause
  exit /b 1
)

if not exist tunnel_url.txt (
  echo.
  echo XATO: HTTPS tunnel manzili ishga tayyor bo'lmadi. tunnel.log faylini tekshiring.
  pause
  exit /b 1
)
set /p URL=<tunnel_url.txt

echo.
echo ==================================================
echo  Dispetcher : %URL%/d
echo  Haydovchi  : %URL%/b
echo  PIN dispetcher: %DISPATCHER_PIN%   haydovchi: %DRIVER_PIN%
echo ==================================================
echo.
start "" "%URL%/d"
echo Server va tunnel CMD oynalarini ochiq qoldiring.
echo PIN kiritgach Dispetcher PIN maydonida Enter bosing.
pause
