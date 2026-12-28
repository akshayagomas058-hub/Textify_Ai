"""Textify - OCR, summarization, translation, and history in one Flask app."""
import base64
import io
import os
import re
import shutil
import sqlite3
import threading
import webbrowser
from contextlib import contextmanager
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import Flask, Response, flash, jsonify, redirect, render_template, request, send_from_directory, session, url_for
from flask_bcrypt import Bcrypt
from PIL import Image, ImageOps
from werkzeug.utils import secure_filename

try:
    import pymupdf as fitz
except ImportError:
    fitz = None
try:
    import pytesseract
except ImportError:
    pytesseract = None
try:
    from langdetect import detect
except ImportError:
    detect = None
try:
    import requests
except ImportError:
    requests = None
try:
    from deep_translator import GoogleTranslator, MyMemoryTranslator
except ImportError:
    GoogleTranslator = MyMemoryTranslator = None

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_FOLDER = BASE_DIR / "static" / "uploads"
DOWNLOAD_FOLDER = BASE_DIR / "static" / "downloads"
TESSDATA_FOLDER = BASE_DIR / "tessdata"
DATABASE = BASE_DIR / "textify.db"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "bmp", "tiff", "pdf"}
OCR_LANGUAGES = {
    "auto": "Auto-detect (All installed)",
    "eng": "English",
    "tel+eng": "Telugu + English",
    "hin+eng": "Hindi + English",
    "tam+eng": "Tamil + English",
    "fra+eng": "French + English",
    "spa+eng": "Spanish + English",
}
SPEECH_LANGUAGES = {
    "auto": "en-US", "eng": "en-US", "tel+eng": "te-IN", "hin+eng": "hi-IN",
    "tam+eng": "ta-IN", "fra+eng": "fr-FR", "spa+eng": "es-ES",
    "en": "en-US", "te": "te-IN", "hi": "hi-IN", "ta": "ta-IN",
    "fr": "fr-FR", "es": "es-ES",
}
for folder in (UPLOAD_FOLDER, DOWNLOAD_FOLDER, TESSDATA_FOLDER):
    folder.mkdir(parents=True, exist_ok=True)


def prepare_tessdata_folder():
    """Keep OCR language data on the project drive instead of the C: drive."""
    installed_folder = Path(r"C:\Program Files\Tesseract-OCR\tessdata")
    for filename in ("eng.traineddata", "osd.traineddata"):
        source, destination = installed_folder / filename, TESSDATA_FOLDER / filename
        if source.exists() and not destination.exists():
            shutil.copy2(source, destination)


prepare_tessdata_folder()
if pytesseract and not shutil.which("tesseract"):
    default_tesseract = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if default_tesseract.exists():
        pytesseract.pytesseract.tesseract_cmd = str(default_tesseract)

app = Flask(__name__)
app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY", "change-this-secret-before-deploying"),
                  UPLOAD_FOLDER=str(UPLOAD_FOLDER), MAX_CONTENT_LENGTH=16 * 1024 * 1024)
bcrypt = Bcrypt(app)
summarizer_model = None


@contextmanager
def db():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_database():
    with db() as connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, fullname TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL, phone TEXT, password TEXT NOT NULL,
            created_at TEXT NOT NULL)""")
        connection.execute("""CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            feature TEXT NOT NULL, input_text TEXT, output_text TEXT NOT NULL,
            created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id))""")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_history(feature, output, input_text=""):
    with db() as connection:
        connection.execute("INSERT INTO history (user_id, feature, input_text, output_text, created_at) VALUES (?, ?, ?, ?, ?)",
                           (session["user_id"], feature, input_text, output, datetime.now().strftime("%d %b %Y, %I:%M %p")))


def _installed_ocr_parts():
    """Return installed Tesseract language codes with English last as fallback."""
    parts = []
    for code in OCR_LANGUAGES:
        if code == "auto":
            continue
        for part in code.split("+"):
            if part != "eng" and part not in parts and (TESSDATA_FOLDER / f"{part}.traineddata").exists():
                parts.append(part)
    if (TESSDATA_FOLDER / "eng.traineddata").exists():
        parts.append("eng")
    return parts


def available_ocr_languages():
    """Return only OCR language choices whose traineddata files are installed."""
    languages = {}
    if _installed_ocr_parts():
        languages["auto"] = OCR_LANGUAGES["auto"]
    for code, name in OCR_LANGUAGES.items():
        if code != "auto" and all((TESSDATA_FOLDER / f"{part}.traineddata").exists() for part in code.split("+")):
            languages[code] = name
    return languages


def _resolve_tesseract_language(language):
    """Map an OCR language selection to an installed Tesseract language string."""
    if language not in OCR_LANGUAGES:
        language = "auto"
    if language == "auto":
        parts = _installed_ocr_parts()
        if not parts:
            raise RuntimeError(f"Missing Tesseract language data in {TESSDATA_FOLDER}: eng.traineddata")
        return "+".join(parts)
    missing = [part for part in language.split("+") if not (TESSDATA_FOLDER / f"{part}.traineddata").exists()]
    if missing:
        missing_files = ", ".join(f"{part}.traineddata" for part in missing)
        raise RuntimeError(f"Missing Tesseract language data in {TESSDATA_FOLDER}: {missing_files}")
    return language


def _speech_language_for_ocr(language, text):
    """Pick the best TTS voice code for an OCR selection and extracted text."""
    if language == "auto" and text:
        return SPEECH_LANGUAGES.get(detect_language(text), "en-US")
    return SPEECH_LANGUAGES.get(language, "en-US")


def prepare_for_ocr(image):
    """Normalize orientation, transparency, tiny crops, and border padding for Tesseract."""
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        image = Image.alpha_composite(background, rgba).convert("RGB")
    elif image.mode != "RGB":
        image = image.convert("RGB")

    # Only upscale genuinely small crops; enlarging normal/high-res screenshots
    # blurs Telugu vowel marks and degrades Tesseract 5 LSTM accuracy.
    if max(image.size) < 400 or min(image.size) < 160:
        image = image.resize((image.width * 2, image.height * 2), Image.Resampling.BICUBIC)

    # Add a white margin so edge glyphs are not clipped by Tesseract.
    return ImageOps.expand(image, border=20, fill=(255, 255, 255))


def ocr_image(image, language="auto"):
    if not pytesseract:
        raise RuntimeError("pytesseract is not installed. Run the setup instructions in README.md.")
    tesseract_lang = _resolve_tesseract_language(language)

    prepared = prepare_for_ocr(image)
    try:
        # This D: path has no spaces. Passing it without embedded quote
        # characters is required when pytesseract builds the Windows command.
        text = pytesseract.image_to_string(
            prepared, lang=tesseract_lang,
            config=f"--tessdata-dir {TESSDATA_FOLDER} --oem 3 --psm 6",
        ).strip()
        if not text:
            text = pytesseract.image_to_string(
                prepared, lang=tesseract_lang,
                config=f"--tessdata-dir {TESSDATA_FOLDER} --oem 3 --psm 3",
            ).strip()
        return text
    except pytesseract.TesseractError as error:
        raise RuntimeError(f"OCR engine error: {error}") from error


def extract_text(path, language="auto"):
    if path.suffix.lower() == ".pdf":
        if not fitz:
            raise RuntimeError("PyMuPDF is not installed. Run the setup instructions in README.md.")
        with fitz.open(path) as document:
            pages = []
            for page in document:
                direct_text = page.get_text("text").strip()
                if direct_text and not page.get_images():
                    pages.append(direct_text)
                else:
                    pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2))
                    with Image.open(io.BytesIO(pixmap.tobytes("png"))) as page_image:
                        pages.append(ocr_image(page_image, language))
        return "\n\n".join(part for part in pages if part).strip()
    with Image.open(path) as image:
        return ocr_image(image, language)


def detect_language(text):
    try:
        return detect(text) if detect else "unknown"
    except Exception:
        return "unknown"


OFFLINE_WORDS = {
    "hello": {"hi": "नमस्ते", "te": "హలో"},
    "thank you": {"hi": "धन्यवाद", "te": "ధన్యవాదాలు"},
    "welcome": {"hi": "स्वागत है", "te": "స్వాగతం"},
    "good morning": {"hi": "सुप्रभात", "te": "శుభోదయం"},
}


def _chunk_text(text, max_chars=180):
    """Split text into sentence/word chunks within API length limits."""
    chunks = []
    for paragraph in text.splitlines():
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        while len(paragraph) > max_chars:
            split_at = max(paragraph.rfind(". ", 0, max_chars), paragraph.rfind(" ", 0, max_chars))
            if split_at <= 0:
                split_at = max_chars
            chunks.append(paragraph[:split_at].strip())
            paragraph = paragraph[split_at:].strip()
        if paragraph:
            chunks.append(paragraph)
    return chunks


def translate_text(text, target, source="auto"):
    source_lang = source if source and source != "unknown" else "auto"
    if requests:
        try:
            translated_parts = []
            detected_lang = source_lang
            for chunk in _chunk_text(text, max_chars=1500):
                response = requests.get(
                    "https://translate.googleapis.com/translate_a/single",
                    params={"client": "gtx", "sl": "auto", "tl": target, "dt": "t", "q": chunk},
                    timeout=10,
                )
                if response.ok:
                    data = response.json()
                    translated_parts.append("".join(seg[0] for seg in data[0] if seg and seg[0]))
                    if len(data) > 2 and data[2]:
                        detected_lang = data[2]
                else:
                    translated_parts = []
                    break
            if translated_parts:
                return "\n".join(translated_parts), False, detected_lang
        except Exception:
            pass
    if GoogleTranslator:
        try:
            return GoogleTranslator(source="auto", target=target).translate(text), False, source_lang
        except Exception:
            pass
    if MyMemoryTranslator and source_lang != "auto":
        try:
            return MyMemoryTranslator(source=source_lang, target=target).translate(text), False, source_lang
        except Exception:
            pass
    translated = OFFLINE_WORDS.get(text.strip().lower(), {}).get(target)
    return (translated or "Offline mode: translation is unavailable for this text."), True, source_lang


def synthesize_speech(text, language="en-US"):
    """Fetch MP3 speech audio for languages lacking a local browser voice."""
    if not requests:
        raise RuntimeError("requests is required for server-side text-to-speech.")
    lang_code = (language or "en-US").split("-")[0].lower()
    audio_parts = []
    for chunk in _chunk_text(text, max_chars=180):
        response = requests.get(
            "https://translate.google.com/translate_tts",
            params={"ie": "UTF-8", "q": chunk, "tl": lang_code, "client": "tw-ob"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10,
        )
        if not response.ok or not response.content:
            raise RuntimeError(f"Speech synthesis failed (HTTP {response.status_code}).")
        audio_parts.append(response.content)
    return b"".join(audio_parts)


def simple_summary(text, length):
    text = re.sub(r"\s+", " ", text).strip()
    sentences = re.split(r"(?<=[.!?])\s+", text)
    limits = {"short": 2, "medium": 4, "detailed": 7}
    return " ".join(sentences[:limits.get(length, 4)]).strip() or text[:500]


def summarize_text(text, length):
    """Use a Hugging Face model when available; retain a dependable local fallback."""
    global summarizer_model
    limits = {"short": (35, 90), "medium": (70, 160), "detailed": (120, 280)}
    minimum, maximum = limits.get(length, limits["medium"])
    # Models need an internet connection only the first time they are downloaded.
    # Importing Transformers can be slow on new Python releases. It is opt-in,
    # so the site always starts quickly for beginner/local installations.
    if os.environ.get("TEXTIFY_USE_TRANSFORMERS") == "1" and len(text.split()) >= 45:
        try:
            from transformers import pipeline
            if summarizer_model is None:
                summarizer_model = pipeline("summarization", model="sshleifer/distilbart-cnn-12-6")
            return summarizer_model(text[:4000], min_length=minimum, max_length=maximum, do_sample=False)[0]["summary_text"]
        except Exception:
            pass
    return simple_summary(text, length)


@app.route("/")
def index():
    return redirect(url_for("dashboard" if "user_id" in session else "login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        fullname, email = request.form.get("fullname", "").strip(), request.form.get("email", "").strip().lower()
        phone, password = request.form.get("phone", "").strip(), request.form.get("password", "")
        if not fullname or not email or len(password) < 6:
            flash("Enter your name, email, and a password of at least 6 characters.", "danger")
        else:
            try:
                with db() as connection:
                    connection.execute("INSERT INTO users (fullname,email,phone,password,created_at) VALUES (?,?,?,?,?)",
                        (fullname, email, phone, bcrypt.generate_password_hash(password).decode("utf-8"), datetime.now().isoformat()))
                flash("Account created. Please log in.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("That email is already registered.", "danger")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        with db() as connection:
            user = connection.execute("SELECT * FROM users WHERE email=?", (request.form.get("email", "").strip().lower(),)).fetchone()
        if user and bcrypt.check_password_hash(user["password"], request.form.get("password", "")):
            session.update(user_id=user["id"], fullname=user["fullname"])
            return redirect(url_for("dashboard"))
        flash("Incorrect email or password.", "danger")
    return render_template("login.html")


@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html")


@app.route("/ocr", methods=["GET", "POST"])
@login_required
def ocr():
    text = ""
    installed_languages = available_ocr_languages() or {"eng": OCR_LANGUAGES["eng"]}
    selected_language = request.form.get("language", "auto")
    if selected_language not in installed_languages:
        selected_language = next(iter(installed_languages))
    if request.method == "POST":
        file = request.files.get("file")
        if not file or not file.filename or not allowed_file(file.filename):
            flash("Choose an image or PDF file (PNG, JPG, JPEG, WEBP, BMP, TIFF, PDF).", "danger")
        else:
            filename = f"{datetime.now():%Y%m%d%H%M%S}_{secure_filename(file.filename)}"
            path = UPLOAD_FOLDER / filename
            file.save(path)
            try:
                text = extract_text(path, selected_language)
                if text:
                    save_history(f"OCR ({installed_languages[selected_language]})", text, filename)
                    flash("Text extracted successfully.", "success")
                else:
                    flash("No readable text was found. Make sure the selected language matches the image.", "warning")
            except Exception as error:
                flash(str(error), "danger")
    return render_template("ocr.html", text=text, selected_language=selected_language,
                           languages=installed_languages,
                           speech_language=_speech_language_for_ocr(selected_language, text))


@app.post("/process_live_ocr")
@login_required
def process_live_ocr():
    try:
        payload = request.get_json(silent=True) or {}
        data = payload.get("image", "")
        if "," not in data:
            return jsonify(error="Invalid camera frame data."), 400
        encoded = data.split(",", 1)[1]
        language = payload.get("language", "auto")
        if language not in OCR_LANGUAGES:
            language = "auto"
        with Image.open(io.BytesIO(base64.b64decode(encoded))) as image:
            text = ocr_image(image, language)
        if text:
            save_history(f"Live OCR ({OCR_LANGUAGES[language]})", text)
        return jsonify(text=text, speech_language=_speech_language_for_ocr(language, text))
    except Exception as error:
        return jsonify(error=str(error)), 400


@app.route("/summarize", methods=["GET", "POST"])
@login_required
def summarize():
    summary = ""
    key_points = []
    speech_language = "en-US"
    if request.method == "POST":
        text, length = request.form.get("text", "").strip(), request.form.get("length", "medium")
        if len(text) < 20:
            flash("Please enter at least 20 characters to summarize.", "danger")
        else:
            summary = summarize_text(text, length)
            speech_language = SPEECH_LANGUAGES.get(detect_language(text), "en-US")
            key_points = [s.strip() for s in re.split(r"(?<=[.!?])\s+", summary) if len(s.strip()) > 15][:5]
            save_history("Summarization", summary, text)
    return render_template("summarize.html", summary=summary, key_points=key_points, speech_language=speech_language)


@app.post("/tts")
@login_required
def tts():
    payload = request.get_json(silent=True) or {}
    text = (payload.get("text") or "").strip()
    language = payload.get("language") or "en-US"
    if not text:
        return jsonify(error="No text provided."), 400
    try:
        audio_bytes = synthesize_speech(text, language)
        return Response(audio_bytes, mimetype="audio/mpeg")
    except Exception as error:
        return jsonify(error=str(error)), 502


@app.route("/translate", methods=["GET", "POST"])
@login_required
def translate():
    result = detected = text = ""
    offline = False
    target = "hi"
    if request.method == "POST":
        text, target = request.form.get("text", "").strip(), request.form.get("target", "hi")
        if not text:
            flash("Please enter text to translate.", "danger")
        else:
            detected = detect_language(text)
            result, offline, detected = translate_text(text, target, detected)
            save_history("Translation", result, text)
    return render_template("translate.html", text=text, target=target, result=result, detected=detected, offline=offline,
                           speech_language=SPEECH_LANGUAGES.get(target, "en-US"))


@app.route("/history")
@login_required
def history():
    with db() as connection:
        entries = connection.execute("SELECT * FROM history WHERE user_id=? ORDER BY id DESC", (session["user_id"],)).fetchall()
    return render_template("history.html", entries=entries)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


init_database()

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "1") == "1"
    if (
        host in ("127.0.0.1", "localhost")
        and os.environ.get("WERKZEUG_RUN_MAIN") != "true"
        and os.environ.get("TEXTIFY_NO_BROWSER") != "1"
    ):
        threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    app.run(host=host, port=port, debug=debug)
