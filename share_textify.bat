@echo off
cd /d "%~dp0"
echo Creating a temporary public link for http://127.0.0.1:5000 ...
echo Make sure Textify AI is already running (double-click start_textify.bat first).
where cloudflared >nul 2>nul
if %errorlevel%==0 (
    echo Copy the https://...trycloudflare.com link shown below to open on your phone or share.
    cloudflared tunnel --url http://127.0.0.1:5000 --no-autoupdate
) else if exist "C:\Program Files (x86)\cloudflared\cloudflared.exe" (
    echo Copy the https://...trycloudflare.com link shown below to open on your phone or share.
    "C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel --url http://127.0.0.1:5000 --no-autoupdate
) else if exist "C:\Program Files\cloudflared\cloudflared.exe" (
    echo Copy the https://...trycloudflare.com link shown below to open on your phone or share.
    "C:\Program Files\cloudflared\cloudflared.exe" tunnel --url http://127.0.0.1:5000 --no-autoupdate
) else (
    echo Copy the https://...lhr.life link shown below to open on your phone or share.
    ssh -o StrictHostKeyChecking=accept-new -R 80:127.0.0.1:5000 nokey@localhost.run
)
pause
