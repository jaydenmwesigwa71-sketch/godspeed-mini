import os
import re
import io
import json
import uuid
import sqlite3
import logging
from datetime import datetime, timezone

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
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS docs (
            id TEXT PRIMARY KEY,
            name TEXT,
            path TEXT,
            content TEXT,
            created TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS edited_docs (
            id TEXT PRIMARY KEY,
            original_id TEXT NOT NULL,
            name TEXT NOT NULL,
            path TEXT NOT NULL,
            created TEXT NOT NULL
        )
    """)
    conn.commit()
    return conn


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
                values = [str(value) for value in row if value is not None]
                if values:
                    parts.append(" | ".join(values))
        return "\n".join(parts)

    if ext == "pptx":
        from pptx import Presentation
        prs = Presentation(path)
        parts = []
        for number, slide in enumerate(prs.slides, 1):
            parts.append(f"SLIDE {number}")
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False) and shape.text.strip():
                    parts.append(shape.text)
                if getattr(shape, "has_table", False):
                    for row in shape.table.rows:
                        parts.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(parts)

    return ""


def get_gemini():
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError(
            "Gemini API key not configured. Add GEMINI_API_KEY in Render Environment Variables."
        )
    return genai.Client(api_key=key)


def get_model():
    return os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")


def document_context(question, limit=5, total_chars=30000):
    terms = [word.lower() for word in re.findall(r"\w{3,}", question)]
    conn = db()
    docs = conn.execute(
        "SELECT name, content FROM docs ORDER BY created DESC"
    ).fetchall()
    conn.close()

    ranked = []
    for doc in docs:
        content = doc["content"] or ""
        lower = content.lower()
        score = sum(lower.count(term) for term in terms)
        if score:
            ranked.append((score, doc["name"], content))
    ranked.sort(key=lambda item: item[0], reverse=True)

    selected = ranked[:limit]
    if not selected:
        selected = [(0, doc["name"], doc["content"] or "") for doc in docs[:2]]

    pieces = []
    remaining = total_chars
    for _, name, content in selected:
        if remaining <= 0:
            break
        excerpt = content[:min(10000, remaining)]
        pieces.append(f"DOCUMENT: {name}\n{excerpt}")
        remaining -= len(excerpt)
    return "\n\n---\n\n".join(pieces)


@app.get("/")
def home():
    conn = db()
    docs = conn.execute(
        "SELECT id, name, created FROM docs ORDER BY created DESC"
    ).fetchall()
    conn.close()
    return render_template("index.html", docs=docs)


@app.get("/documents")
def list_documents():
    conn = db()
    rows = conn.execute(
        "SELECT id, name, created FROM docs ORDER BY created DESC"
    ).fetchall()
    conn.close()
    return jsonify(documents=[dict(row) for row in rows])


@app.post("/upload")
def upload():
    if "file" not in request.files:
        return jsonify(error="Choose a file first."), 400

    uploaded = request.files["file"]
    if not uploaded.filename:
        return jsonify(error="Choose a file first."), 400

    name = secure_filename(uploaded.filename)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED:
        return jsonify(
            error="Supported: PDF, DOCX, XLSX, CSV, TXT, PPTX and MD."
        ), 400

    doc_id = str(uuid.uuid4())
    path = os.path.join(UPLOAD_DIR, doc_id + "_" + name)
    uploaded.save(path)

    try:
        content = extract(path, ext)
    except Exception:
        app.logger.exception("Document extraction failed")
        try:
            os.remove(path)
        except OSError:
            pass
        return jsonify(error="Could not read this file. Check its format and try again."), 400

    if not content.strip():
        try:
            os.remove(path)
        except OSError:
            pass
        return jsonify(error="No readable text found in this file."), 400

    conn = db()
    conn.execute(
        "INSERT INTO docs VALUES(?,?,?,?,?)",
        (doc_id, name, path, content, datetime.now(timezone.utc).isoformat())
    )
    conn.commit()
    conn.close()
    return jsonify(ok=True, id=doc_id, name=name)


@app.post("/delete/<docid>")
def delete_doc(docid):
    conn = db()
    row = conn.execute(
        "SELECT path FROM docs WHERE id=?", (docid,)
    ).fetchone()
    if row:
        try:
            os.remove(row["path"])
        except OSError:
            pass
        conn.execute("DELETE FROM docs WHERE id=?", (docid,))
        conn.commit()
    conn.close()
    return jsonify(ok=True)


@app.post("/chat")
def chat():
    data = request.get_json(silent=True) or {}
    question = (data.get("message") or data.get("question") or "").strip()
    if not question:
        return jsonify(error="Write a question first."), 400

    document_intent = re.search(
        r"\b(document|documents|file|files|upload|uploaded|report|reports|"
        r"spreadsheet|contract|invoice|analyse|analyze|analysis|summari[sz]e|"
        r"review|extract|compare|calculate|financial|accounting|legal|"
        r"business plan|research|according to|based on|my document|my file)\b",
        question,
        re.IGNORECASE
    )

    system = """
You are GODSPEED, a capable and natural AI assistant for individuals and businesses.
Speak naturally. Answer the exact question. Keep simple answers concise and give detail
when the task needs it. Do not give unsolicited introductions, capability lists or marketing.
Be accurate; distinguish facts from assumptions and never invent information.

When document extracts are provided, ground document-specific answers in them and identify
the source document. Explain calculations and flag missing information. For legal, accounting
or financial matters, provide informational assistance and recommend qualified review where
appropriate. When asked to draft, rewrite or improve a document, provide the finished content.
"""
    if document_intent:
        try:
            context = document_context(question)
            if context:
                system += "\n\nUPLOADED DOCUMENT EXTRACTS:\n" + context
        except Exception:
            app.logger.exception("Document retrieval failed")

    try:
        client = get_gemini()
        response = client.models.generate_content(
            model=get_model(),
            contents=question,
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=0.4
            )
        )
        answer = (response.text or "").strip()
        if not answer:
            return jsonify(error="GODSPEED could not generate a response. Please try again."), 500
        return jsonify(reply=answer)
    except RuntimeError as error:
        return jsonify(error=str(error)), 400
    except Exception:
        app.logger.exception("Gemini request failed")
        return jsonify(error="GODSPEED encountered a problem. Please try again."), 500


@app.post("/edit-document/<docid>")
def edit_document(docid):
    """Create a separate edited DOCX copy. The uploaded original is never overwritten."""
    data = request.get_json(silent=True) or {}
    instructions = (data.get("instructions") or "").strip()
    if not instructions:
        return jsonify(error="Describe the changes you want GODSPEED to make."), 400

    conn = db()
    source = conn.execute(
        "SELECT id, name, path FROM docs WHERE id=?", (docid,)
    ).fetchone()
    conn.close()

    if not source:
        return jsonify(error="That uploaded document could not be found."), 404
    if not source["name"].lower().endswith(".docx"):
        return jsonify(error="The first editing release supports Word DOCX files. Other formats need separate editing support."), 400
    if not os.path.isfile(source["path"]):
        return jsonify(error="The original file is no longer available on the server."), 404

    try:
        from docx import Document

        original = Document(source["path"])

        # Keep paragraph and table-cell text in a stable ordered list.
        targets = []
        for p_index, paragraph in enumerate(original.paragraphs):
            targets.append({
                "kind": "paragraph",
                "index": p_index,
                "text": paragraph.text
            })

        table_targets = []
        for table_index, table in enumerate(original.tables):
            for row_index, row in enumerate(table.rows):
                for cell_index, cell in enumerate(row.cells):
                    for paragraph_index, paragraph in enumerate(cell.paragraphs):
                        table_targets.append({
                            "kind": "table",
                            "table": table_index,
                            "row": row_index,
                            "cell": cell_index,
                            "paragraph": paragraph_index,
                            "text": paragraph.text
                        })

        all_targets = targets + table_targets
        if not all_targets:
            return jsonify(error="This Word file contains no editable text."), 400

        prompt = f"""
You are carefully editing an existing Word document.

USER'S EDITING INSTRUCTIONS:
{instructions}

DOCUMENT TEXT BLOCKS:
{json.dumps(all_targets, ensure_ascii=False)}

Return ONLY valid JSON in this exact format:
{{
  "blocks": [
    {{"kind":"paragraph","index":0,"text":"Revised text"}},
    {{"kind":"table","table":0,"row":0,"cell":0,"paragraph":0,"text":"Revised cell text"}}
  ]
}}

Rules:
- Return every supplied block exactly once, preserving its location identifiers.
- Apply the requested edits while preserving meaning and factual accuracy.
- Do not invent names, dates, figures, sources or legal clauses.
- Leave a block unchanged if it does not need editing.
- Return JSON only. Do not use Markdown fences.
"""
        client = get_gemini()
        response = client.models.generate_content(
            model=get_model(),
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2
            )
        )

        result = json.loads(response.text or "{}")
        revised_blocks = result.get("blocks")
        if not isinstance(revised_blocks, list) or len(revised_blocks) != len(all_targets):
            raise ValueError("The AI did not return every document text block.")

        revised_map = {}
        for block in revised_blocks:
            if not isinstance(block, dict) or not isinstance(block.get("text"), str):
                raise ValueError("The AI returned an invalid text block.")
            key = (
                block.get("kind"),
                block.get("index"),
                block.get("table"),
                block.get("row"),
                block.get("cell"),
                block.get("paragraph")
            )
            revised_map[key] = block["text"]

        if len(revised_map) != len(all_targets):
            raise ValueError("The AI returned duplicate or missing document locations.")

        def replace_paragraph_text(paragraph, new_text):
            if paragraph.runs:
                paragraph.runs[0].text = new_text
                for run in paragraph.runs[1:]:
                    run.text = ""
            else:
                paragraph.add_run(new_text)

        for item in targets:
            key = ("paragraph", item["index"], None, None, None, None)
            replace_paragraph_text(
                original.paragraphs[item["index"]],
                revised_map[key]
            )

        for item in table_targets:
            key = (
                "table", None, item["table"], item["row"],
                item["cell"], item["paragraph"]
            )
            paragraph = original.tables[item["table"]].rows[item["row"]].cells[
                item["cell"]
            ].paragraphs[item["paragraph"]]
            replace_paragraph_text(paragraph, revised_map[key])

        edit_id = str(uuid.uuid4())
        base = os.path.splitext(source["name"])[0]
        edited_name = secure_filename(base + "_edited.docx")
        edited_path = os.path.join(EDIT_DIR, edit_id + "_" + edited_name)
        original.save(edited_path)

        conn = db()
        conn.execute(
            "INSERT INTO edited_docs VALUES(?,?,?,?,?)",
            (
                edit_id,
                docid,
                edited_name,
                edited_path,
                datetime.now(timezone.utc).isoformat()
            )
        )
        conn.commit()
        conn.close()

        preview = extract(edited_path, "docx")
        return jsonify(
            ok=True,
            edit_id=edit_id,
            name=edited_name,
            preview=preview[:12000],
            download_url=f"/download-edited/{edit_id}"
        )

    except RuntimeError as error:
        return jsonify(error=str(error)), 400
    except Exception:
        app.logger.exception("Document editing failed")
        return jsonify(error="GODSPEED could not complete the edit. The original document has not been changed."), 500


@app.get("/download-edited/<editid>")
def download_edited(editid):
    conn = db()
    row = conn.execute(
        "SELECT name, path FROM edited_docs WHERE id=?", (editid,)
    ).fetchone()
    conn.close()

    if not row or not os.path.isfile(row["path"]):
        abort(404)

    return send_file(
        row["path"],
        as_attachment=True,
        download_name=row["name"],
        mimetype=DOCX_MIME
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
    for paragraph in body.split("\n"):
        if paragraph.strip():
            doc.add_paragraph(paragraph)

    output = io.BytesIO()
    doc.save(output)
    output.seek(0)
    return send_file(
        output,
        as_attachment=True,
        download_name="godspeed-document.docx",
        mimetype=DOCX_MIME
    )


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
