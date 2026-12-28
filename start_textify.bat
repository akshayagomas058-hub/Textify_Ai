@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Creating .venv and installing dependencies...
    python -m venv .venv
    .\.venv\Scripts\pip.exe install --no-cache-dir -r requirements.txt
)
echo Starting Textify AI at http://127.0.0.1:5000 ...
echo Keep this window open while using the website. Press Ctrl+C to stop.
.\.venv\Scripts\python.exe app.py
pause
