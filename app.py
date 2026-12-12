
import os
import io
import uuid
from datetime import datetime

from flask import Flask, render_template, request, jsonify, send_file
from werkzeug.utils import secure_filename
from google import genai
from google.genai import types

app = Flask(__name__)

app.secret_key = os.environ.get("FLASK_SECRET", "godspeed-secret")
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024

UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED_EXTENSIONS = {
    "pdf", "docx", "xlsx", "csv",
    "txt", "pptx", "md"
}


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in ALLOWED_EXTENSIONS
    )


def get_ai_client():
    api_key = os.environ.get("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing from Render environment variables."
        )

    return genai.Client(api_key=api_key)


def get_ai_model():
    return os.environ.get(
        "GEMINI_MODEL",
        "gemini-2.0-flash"
    )


# HOME PAGE
@app.route("/", methods=["GET"])
def home():
    return render_template("index.html", docs=[])


# BASIC FILE UPLOAD
@app.route("/upload", methods=["POST"])
def upload():
    if "file" not in request.files:
        return jsonify(error="Please choose a file."), 400

    file = request.files["file"]

    if not file.filename:
        return jsonify(error="Please choose a file."), 400

    if not allowed_file(file.filename):
        return jsonify(
            error="This file type is not supported."
        ), 400

    filename = secure_filename(file.filename)

    unique_name = str(uuid.uuid4()) + "_" + filename
    filepath = os.path.join(UPLOAD_DIR, unique_name)

    try:
        file.save(filepath)

        return jsonify(
            ok=True,
            name=filename,
            message="File uploaded successfully."
        )

    except Exception as error:
        app.logger.exception("File upload failed")
        return jsonify(error=str(error)), 500


# NORMAL AI CHAT
@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}

    message = (
        data.get("message")
        or data.get("question")
        or ""
    ).strip()

    if not message:
        return jsonify(
            error="Please enter a message."
        ), 400

    client = None

    try:
        client = get_ai_client()

        response = client.models.generate_content(
            model=get_ai_model(),
            contents=message,
            config=types.GenerateContentConfig(
                system_instruction=(
                    "You are GODSPEED, a professional and "
                    "helpful AI assistant. "
                    "Respond naturally, clearly and directly. "
                    "Keep simple answers short. "
                    "Help users with business, writing, "
                    "research, planning and general questions. "
                    "Do not claim to have read uploaded files "
                    "unless their contents have actually been "
                    "provided to you."
                ),
                temperature=0.5
            )
        )

        answer = response.text or "I couldn't generate a response."

        return jsonify(
            reply=answer,
            response=answer,
            answer=answer,
            result=answer
        )

    except Exception as error:
        app.logger.exception("AI chat request failed")

        return jsonify(
            error="AI request failed: " + str(error)
        ), 500


# EXPORT AI-GENERATED TEXT TO WORD
@app.route("/export", methods=["POST"])
def export_doc():
    data = request.get_json(silent=True) or {}

    title = (
        data.get("title")
        or "GODSPEED Document"
    ).strip()

    content = (
        data.get("content")
        or ""
    ).strip()

    if not content:
        return jsonify(
            error="There is no content to export."
        ), 400

    try:
        from docx import Document

        document = Document()
        document.add_heading(title, 0)

        for paragraph in content.splitlines():
            if paragraph.strip():
                document.add_paragraph(paragraph)

        buffer = io.BytesIO()
        document.save(buffer)
        buffer.seek(0)

        return send_file(
            buffer,
            as_attachment=True,
            download_name="godspeed-document.docx",
            mimetype=(
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            )
        )

    except Exception as error:
        app.logger.exception("Document export failed")

        return jsonify(
            error="Export failed: " + str(error)
        ), 500


# HEALTH CHECK
@app.route("/health", methods=["GET"])
def health():
    return jsonify(
        status="ok",
        application="GODSPEED"
    )


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
