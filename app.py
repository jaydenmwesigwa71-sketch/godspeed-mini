
import os
import sqlite3
import uuid
import re
import io
from datetime import datetime

from flask import Flask, render_template, request, jsonify, send_file
from werkzeug.utils import secure_filename
from google import genai
from google.genai import types

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET", "change-this-secret")
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024

DB = os.environ.get("GODSPEED_DB", "godspeed.db")
UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "uploads")

os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED = {"pdf", "docx", "xlsx", "csv", "txt", "pptx", "md"}


def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row

    c.execute("""
        CREATE TABLE IF NOT EXISTS docs (
            id TEXT PRIMARY KEY,
            name TEXT,
            path TEXT,
            content TEXT,
            created TEXT
        )
    """)

    c.commit()
    return c


def extract(path, ext):
    if ext in {"txt", "md", "csv"}:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

    if ext == "pdf":
        import pypdf
        reader = pypdf.PdfReader(path)
        return "\n".join(
            p.extract_text() or "" for p in reader.pages
        )

    if ext == "docx":
        from docx import Document
        d = Document(path)
        return "\n".join(p.text for p in d.paragraphs)

    if ext == "xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(path, data_only=True, read_only=True)
        out = []

        for ws in wb.worksheets:
            out.append("SHEET: " + ws.title)

            for row in ws.iter_rows(values_only=True):
                vals = [str(v) for v in row if v is not None]
                if vals:
                    out.append(" | ".join(vals))

        return "\n".join(out)

    if ext == "pptx":
        from pptx import Presentation
        prs = Presentation(path)
        out = []

        for i, slide in enumerate(prs.slides, 1):
            out.append(f"SLIDE {i}")

            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text:
                    out.append(shape.text)

        return "\n".join(out)

    return ""


def chunks(text, size=3500):
    text = re.sub(r"\s+", " ", text).strip()
    return [
        text[i:i + size]
        for i in range(0, len(text), size)
    ] or [""]


@app.get("/")
def home():
    c = db()
    docs = c.execute(
        "SELECT id, name, created FROM docs ORDER BY created DESC"
    ).fetchall()
    c.close()

    return render_template("index.html", docs=docs)


@app.post("/upload")
def upload():
    if "file" not in request.files:
        return jsonify(error="Choose a file first."), 400

    f = request.files["file"]

    if not f.filename:
        return jsonify(error="Choose a file first."), 400

    name = secure_filename(f.filename)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""

    if ext not in ALLOWED:
        return jsonify(
            error="Supported: PDF, DOCX, XLSX, CSV, TXT, PPTX and MD."
        ), 400

    docid = str(uuid.uuid4())
    path = os.path.join(UPLOAD_DIR, docid + "_" + name)
    f.save(path)

    try:
        content = extract(path, ext)
    except Exception as e:
        os.remove(path)
        return jsonify(error="Could not read this file: " + str(e)), 400

    if not content.strip():
        return jsonify(error="No readable text found in this file."), 400

    c = db()
    c.execute(
        "INSERT INTO docs VALUES(?,?,?,?,?)",
        (
            docid,
            name,
            path,
            content,
            datetime.utcnow().isoformat()
        )
    )
    c.commit()
    c.close()

    return jsonify(ok=True, name=name)


@app.post("/delete/<docid>")
def delete_doc(docid):
    c = db()
    row = c.execute(
        "SELECT path FROM docs WHERE id=?",
        (docid,)
    ).fetchone()

    if row:
        try:
            os.remove(row["path"])
        except OSError:
            pass

        c.execute("DELETE FROM docs WHERE id=?", (docid,))
        c.commit()

    c.close()
    return jsonify(ok=True)


@app.post("/chat")
def chat():
    data = request.get_json(force=True)
    question = (data.get("message") or "").strip()

    if not question:
        return jsonify(error="Write a question first."), 400

    key = os.environ.get("GEMINI_API_KEY")

    if not key:
        return jsonify(
            error="Gemini API key not configured. Add GEMINI_API_KEY in Render Environment Variables."
        ), 400

    c = db()
    docs = c.execute(
        "SELECT name, content FROM docs"
    ).fetchall()
    c.close()

    # Find documents relevant to the user's question.
    terms = [
        w.lower()
        for w in re.findall(r"\w{3,}", question)
    ]

    selected = []

    for d in docs:
        content = d["content"]
        low = content.lower()
        score = sum(low.count(t) for t in terms)

        if score:
            selected.append((score, d["name"], content))

    selected.sort(reverse=True, key=lambda x: x[0])

    context = []

    for _, name, content in selected[:5]:
        context.append(
            f"DOCUMENT: {name}\n{content[:10000]}"
        )

    if not context and docs:
        context = [
            f"DOCUMENT: {d['name']}\n{d['content'][:2500]}"
            for d in docs[:3]
        ]

    system = (
        "You are GODSPEED, an AI document intelligence assistant for businesses. "
        "Analyse documents carefully, distinguish facts from assumptions, show calculations, "
        "flag missing information, and never invent data. If documents are provided, ground "
        "your answer in them and identify the source document. For legal, accounting or financial "
        "matters, provide informational assistance and flag when qualified professional review is needed."
    )

    if context:
        system += (
            "\n\nAVAILABLE DOCUMENT EXTRACTS:\n"
            + "\n\n---\n\n".join(context)
        )

    try:
        client = genai.Client(api_key=key)

        model = os.environ.get(
            "GEMINI_MODEL",
            "gemini-3.1-flash-lite"
        )

        response = client.models.generate_content(
            model=model,
            contents=question,
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=0.2
            )
        )

        return jsonify(reply=response.text or "")

    except Exception as e:
        app.logger.exception("Gemini request failed")
        return jsonify(
            error="AI request failed: " + str(e)
        ), 500


@app.post("/export")
def export_doc():
    data = request.get_json(force=True)
    title = (data.get("title") or "GODSPEED Document").strip()
    body = (data.get("content") or "").strip()

    if not body:
        return jsonify(error="Nothing to export."), 400

    from docx import Document

    doc = Document()
    doc.add_heading(title, 0)

    for para in body.split("\n"):
        if para.strip():
            doc.add_paragraph(para)

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)

    return send_file(
        buf,
        as_attachment=True,
        download_name="godspeed-document.docx",
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
)
