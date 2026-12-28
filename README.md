# Textify AI

A beginner-friendly Flask web app with secure accounts, image/PDF OCR, webcam OCR, text summarization, translation, and separate history for each user.

## 1. Install Python

Install **Python 3.10 or newer** from https://www.python.org/downloads/. During installation, tick **Add Python to PATH**.

## 2. Install Tesseract OCR

Install Tesseract for Windows from the UB Mannheim installer: https://github.com/UB-Mannheim/tesseract/wiki. Keep the default location (`C:\Program Files\Tesseract-OCR`).

If Windows cannot find it, add `C:\Program Files\Tesseract-OCR` to the PATH environment variable, then close and reopen PowerShell.

## 3. Open this project in a terminal

```powershell
cd D:\Documents\ChatGPT\textify
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:5000** in your browser (running `app.py` also opens it automatically). Create an account, then use the dashboard.

## Other ways to open Textify

- **One-click launcher:** Double-click `start_textify.bat` to start the server and open your browser automatically.
- **IDE Run button:** `.vscode/settings.json` and `.vscode/launch.json` are preconfigured to run `app.py` with `.venv`.
- **Temporary public link (open on phone):** While `start_textify.bat` is running, double-click `share_textify.bat` to create an `https://` tunnel via `localhost.run`.
- **Cloud deployment (Render / Docker):** `Dockerfile`, `render.yaml`, and `Procfile` are included for deploying online with Tesseract preinstalled.

## Feature notes

- **OCR:** supports PNG, JPG, JPEG, WEBP, BMP, TIFF, and PDF files (up to 16 MB).
- **OCR languages:** English, Telugu, Hindi, Tamil, French, and Spanish are selectable. English works by default. For the other languages, download the matching Tesseract file (`tel.traineddata`, `hin.traineddata`, `tam.traineddata`, `fra.traineddata`, or `spa.traineddata`) from the higher-accuracy official [tessdata_best repository](https://github.com/tesseract-ocr/tessdata_best) and place it in `D:\Documents\ChatGPT\textify\tessdata`. Restart Textify and select the correct language before OCR. The app creates this folder and copies the required English files there automatically, so no extra C: drive space is needed.
- **Live OCR:** click “Live Camera OCR” and allow browser camera permission.
- **Summarization:** uses a fast local summary by default, so the app starts quickly. Advanced users can optionally run `$env:TEXTIFY_USE_TRANSFORMERS="1"` before starting the app to use a downloaded Hugging Face DistilBART model.
- **Translation:** uses Google Translate through `deep-translator` when online and includes a small offline fallback.
- **History:** stored in `textify.db`; every account sees only its own entries.

## Important before putting it online

Set a long random `SECRET_KEY`, use HTTPS, and turn off Flask debug mode. This classroom project is intended for local use.
