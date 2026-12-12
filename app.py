
import os
import sqlite3
import uuid
import re
import io
from datetime import datetime
from flask import Flask, render_template, request, jsonify, send_file, abort
from werkzeug.utils import secure_filename
from google import genai
from google.genai import types

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET", "change-this-secret")
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024

DB = os.environ.get("GODSPEED_DB", "godspeed.db")
UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "uploads")
EDIT_DIR = os.environ.get("EDIT_DIR", "edited_documents")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(EDIT_DIR, exist_ok=True)

ALLOWED = {"pdf", "docx", "xlsx", "csv", "txt", "pptx", "md"}


def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("""
        CREATE TABLE IF NOT EXISTS docs (
            id TEXT PRIMARY KEY, name TEXT, path TEXT, content TEXT, created TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS edited_docs (
            id TEXT PRIMARY KEY, source_id TEXT, name TEXT, path TEXT,
            preview TEXT, created TEXT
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
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if ext == "docx":
        from docx import Document
        doc = Document(path)
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(parts)
    if ext == "xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(path, data_only=True, read_only=True)
        parts = []
        for ws in wb.worksheets:
            parts.append("SHEET: " + ws.title)
            for row in ws.iter_rows(values_only=True):
                values = [str(v) for v in row if v is not None]
                if values:
                    parts.append(" | ".join(values))
        return "\n".join(parts)
    if ext == "pptx":
        from pptx import Presentation
        prs = Presentation(path)
        parts = []
        for i, slide in enumerate(prs.slides, 1):
            parts.append(f"SLIDE {i}")
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text:
                    parts.append(shape.text)
        return "\n".join(parts)
    return ""


def get_ai_client():
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("Gemini API key is not configured in Render.")
    return genai.Client(api_key=key)


def ai_model():
    return os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")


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
        return jsonify(error="Supported: PDF, DOCX, XLSX, CSV, TXT, PPTX and MD."), 400

    docid = str(uuid.uuid4())
    path = os.path.join(UPLOAD_DIR, docid + "_" + name)
    f.save(path)
    try:
        content = extract(path, ext)
    except Exception as e:
        try:
            os.remove(path)
        except OSError:
            pass
        return jsonify(error="Could not read this file: " + str(e)), 400
    if not content.strip():
        try:
            os.remove(path)
        except OSError:
            pass
        return jsonify(error="No readable text found in this file."), 400

    c = db()
    c.execute("INSERT INTO docs VALUES(?,?,?,?,?)",
              (docid, name, path, content, datetime.utcnow().isoformat()))
    c.commit()
    c.close()
    return jsonify(ok=True, name=name, id=docid)


@app.get("/documents")
def list_documents():
    c = db()
    rows = c.execute(
        "SELECT id, name, created FROM docs ORDER BY created DESC"
    ).fetchall()
    c.close()
    return jsonify(documents=[dict(row) for row in rows])


@app.post("/delete/<docid>")
def delete_doc(docid):
    c = db()
    row = c.execute("SELECT path FROM docs WHERE id=?", (docid,)).fetchone()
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
    data = request.get_json(silent=True) or {}
    question = (data.get("message") or data.get("question") or "").strip()
    if not question:
        return jsonify(error="Write a question first."), 400

    c = db()
    docs = c.execute("SELECT name, content FROM docs").fetchall()
    c.close()

    terms = [w.lower() for w in re.findall(r"\w{3,}", question)]
    document_intent = any(word in question.lower() for word in (
        "document", "file", "report", "contract", "invoice", "analyse",
        "analyze", "summarise", "summarize", "compare", "extract",
        "calculate", "according to", "in the uploaded", "from the file"
    ))
    selected = []
    if document_intent and terms:
        for doc in docs:
            low = doc["content"].lower()
            score = sum(low.count(term) for term in terms)
            if score:
                selected.append((score, doc["name"], doc["content"]))
    selected.sort(reverse=True, key=lambda item: item[0])

    context = [
        f"DOCUMENT: {name}\n{content[:10000]}"
        for _, name, content in selected[:5]
    ]
    system = (
        "You are GODSPEED, a capable and natural AI assistant and document "
        "intelligence partner for businesses. Respond conversationally and "
        "directly. For greetings, greet briefly and do not give a long introduction "
        "or ask for an upload. Answer the actual request without unnecessary "
        "onboarding language. When analysing documents, distinguish facts from "
        "assumptions, show calculations when useful, flag missing information, "
        "never invent data, and identify the source document. For legal, accounting "
        "or financial matters, provide informational assistance and flag when "
        "qualified professional review is needed."
    )
    if context:
        system += "\n\nRELEVANT DOCUMENT EXTRACTS:\n" + "\n\n---\n\n".join(context)

    try:
        response = get_ai_client().models.generate_content(
            model=ai_model(),
            contents=question,
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=0.35
            )
        )
        return jsonify(reply=response.text or "I couldn't produce a response.")
    except Exception as e:
        app.logger.exception("Gemini request failed")
        return jsonify(error="AI request failed: " + str(e)), 500


@app.post("/edit-document/<docid>")
def edit_document(docid):
    data = request.get_json(silent=True) or {}
    instructions = (data.get("instructions") or "").strip()
    if not instructions:
        return jsonify(error="Describe the changes you want."), 400

    c = db()
    source = c.execute(
        "SELECT id, name, path, content FROM docs WHERE id=?", (docid,)
    ).fetchone()
    c.close()
    if not source:
        return jsonify(error="That document could not be found."), 404
    if not source["name"].lower().endswith(".docx"):
        return jsonify(error="Editing currently supports Word DOCX files. Other file types can still be analysed."), 400

    try:
        from docx import Document
        original = Document(source["path"])
        original_text = "\n".join(
            [p.text for p in original.paragraphs] +
            [cell.text for table in original.tables for row in table.rows for cell in row.cells]
        )
        prompt = (
            "Edit the supplied Word document according to the user's instructions. "
            "Return ONLY the complete revised document text. Preserve its meaning, "
            "important facts, names, figures and dates. Do not invent information. "
            "Use clear professional formatting with headings and paragraphs where "
            "appropriate. User instructions:\n" + instructions +
            "\n\nDOCUMENT TEXT:\n" + original_text[:25000]
        )
        response = get_ai_client().models.generate_content(
            model=ai_model(),
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.2)
        )
        revised_text = (response.text or "").strip()
        if not revised_text:
            return jsonify(error="The AI did not return an edited document."), 500

        revised = Document()
        for line in revised_text.splitlines():
            line = line.rstrip()
            if not line:
                revised.add_paragraph("")
            elif len(line) < 100 and (line.isupper() or line.endswith(":")):
                revised.add_heading(line.rstrip(":"), level=2)
            else:
                revised.add_paragraph(line)

        edit_id = str(uuid.uuid4())
        base = os.path.splitext(source["name"])[0]
        output_name = secure_filename(base + "_GODSPEED_edited.docx")
        output_path = os.path.join(EDIT_DIR, edit_id + "_" + output_name)
        revised.save(output_path)

        c = db()
        c.execute(
            "INSERT INTO edited_docs VALUES(?,?,?,?,?,?)",
            (edit_id, docid, output_name, output_path,
             revised_text[:12000], datetime.utcnow().isoformat())
        )
        c.commit()
        c.close()
        return jsonify(
            ok=True, edit_id=edit_id, name=output_name,
            preview=revised_text[:12000],
            download_url=f"/download-edited/{edit_id}"
        )
    except Exception as e:
        app.logger.exception("Document editing failed")
        return jsonify(error="Could not edit this document: " + str(e)), 500


@app.get("/download-edited/<editid>")
def download_edited(editid):
    c = db()
    row = c.execute(
        "SELECT name, path FROM edited_docs WHERE id=?", (editid,)
    ).fetchone()
    c.close()
    if not row or not os.path.isfile(row["path"]):
        abort(404)
    return send_file(
        row["path"], as_attachment=True, download_name=row["name"],
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )


@app.post("/export")
def export_doc():
    data = request.get_json(silent=True) or {}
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
        buf, as_attachment=True, download_name="godspeed-document.docx",
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
