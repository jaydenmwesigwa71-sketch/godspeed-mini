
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


# DATABASE
def db():
    connection = sqlite3.connect(DB)
    connection.row_factory = sqlite3.Row

    connection.execute("""
        CREATE TABLE IF NOT EXISTS docs (
            id TEXT PRIMARY KEY,
            name TEXT,
            path TEXT,
            content TEXT,
            created TEXT
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS edited_docs (
            id TEXT PRIMARY KEY,
            source_id TEXT,
            name TEXT,
            path TEXT,
            preview TEXT,
            created TEXT
        )
    """)

    connection.commit()
    return connection


# GEMINI CONNECTION
def get_ai_client():
    key = os.environ.get("GEMINI_API_KEY")

    if not key:
        raise RuntimeError(
            "Gemini API key is not configured in Render."
        )

    return genai.Client(api_key=key)


def ai_model():
    return os.environ.get(
        "GEMINI_MODEL",
        "gemini-3.1-flash-lite"
    )


# DOCUMENT TEXT EXTRACTION
def extract(path, ext):

    if ext in {"txt", "md", "csv"}:
        with open(
            path,
            "r",
            encoding="utf-8",
            errors="ignore"
        ) as file:
            return file.read()

    if ext == "pdf":
        import pypdf

        reader = pypdf.PdfReader(path)

        return "\n".join(
            page.extract_text() or ""
            for page in reader.pages
        )

    if ext == "docx":
        from docx import Document

        document = Document(path)

        parts = [
            paragraph.text
            for paragraph in document.paragraphs
        ]

        for table in document.tables:
            for row in table.rows:
                parts.append(
                    " | ".join(
                        cell.text for cell in row.cells
                    )
                )

        return "\n".join(parts)

    if ext == "xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(
            path,
            data_only=True,
            read_only=True
        )

        parts = []

        for sheet in workbook.worksheets:
            parts.append("SHEET: " + sheet.title)

            for row in sheet.iter_rows(values_only=True):
                values = [
                    str(value)
                    for value in row
                    if value is not None
                ]

                if values:
                    parts.append(" | ".join(values))

        return "\n".join(parts)

    if ext == "pptx":
        from pptx import Presentation

        presentation = Presentation(path)
        parts = []

        for number, slide in enumerate(
            presentation.slides, 1
        ):
            parts.append(f"SLIDE {number}")

            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text:
                    parts.append(shape.text)

        return "\n".join(parts)

    return ""


# HOME
@app.get("/")
def home():

    connection = db()

    documents = connection.execute(
        """
        SELECT id, name, created
        FROM docs
        ORDER BY created DESC
        """
    ).fetchall()

    connection.close()

    return render_template(
        "index.html",
        docs=documents
    )


# UPLOAD DOCUMENT
@app.post("/upload")
def upload():

    if "file" not in request.files:
        return jsonify(error="Choose a file first."), 400

    file = request.files["file"]

    if not file.filename:
        return jsonify(error="Choose a file first."), 400

    name = secure_filename(file.filename)

    ext = (
        name.rsplit(".", 1)[-1].lower()
        if "." in name else ""
    )

    if ext not in ALLOWED:
        return jsonify(
            error="Supported: PDF, DOCX, XLSX, CSV, TXT, PPTX and MD."
        ), 400

    document_id = str(uuid.uuid4())

    path = os.path.join(
        UPLOAD_DIR,
        document_id + "_" + name
    )

    file.save(path)

    try:
        content = extract(path, ext)

    except Exception as error:
        try:
            os.remove(path)
        except OSError:
            pass

        return jsonify(
            error="Could not read this file: " + str(error)
        ), 400

    if not content.strip():
        try:
            os.remove(path)
        except OSError:
            pass

        return jsonify(
            error="No readable text found in this file."
        ), 400

    connection = db()

    connection.execute(
        "INSERT INTO docs VALUES(?,?,?,?,?)",
        (
            document_id,
            name,
            path,
            content,
            datetime.utcnow().isoformat()
        )
    )

    connection.commit()
    connection.close()

    return jsonify(
        ok=True,
        name=name,
        id=document_id
    )


# LIST DOCUMENTS
@app.get("/documents")
def list_documents():

    connection = db()

    rows = connection.execute(
        """
        SELECT id, name, created
        FROM docs
        ORDER BY created DESC
        """
    ).fetchall()

    connection.close()

    return jsonify(
        documents=[dict(row) for row in rows]
    )


# DELETE DOCUMENT
@app.post("/delete/<docid>")
def delete_doc(docid):

    connection = db()

    row = connection.execute(
        "SELECT path FROM docs WHERE id=?",
        (docid,)
    ).fetchone()

    if row:

        try:
            os.remove(row["path"])
        except OSError:
            pass

        connection.execute(
            "DELETE FROM docs WHERE id=?",
            (docid,)
        )

        connection.commit()

    connection.close()

    return jsonify(ok=True)


# NORMAL AI CHAT
@app.post("/chat")
def chat():

    data = request.get_json(silent=True) or {}

    question = (
        data.get("message")
        or data.get("question")
        or ""
    ).strip()

    if not question:
        return jsonify(
            error="Write a question first."
        ), 400

    connection = db()

    documents = connection.execute(
        "SELECT name, content FROM docs"
    ).fetchall()

    connection.close()

    terms = [
        word.lower()
        for word in re.findall(r"\w{3,}", question)
    ]

    document_intent = any(
        word in question.lower()
        for word in (
            "document",
            "file",
            "report",
            "contract",
            "invoice",
            "analyse",
            "analyze",
            "summarise",
            "summarize",
            "compare",
            "extract",
            "calculate",
            "according to",
            "in the uploaded",
            "from the file"
        )
    )

    selected = []

    if document_intent and terms:

        for document in documents:

            content = document["content"].lower()

            score = sum(
                content.count(term)
                for term in terms
            )

            if score:
                selected.append(
                    (
                        score,
                        document["name"],
                        document["content"]
                    )
                )

    selected.sort(
        reverse=True,
        key=lambda item: item[0]
    )

    context = [
        f"DOCUMENT: {name}\n{content[:10000]}"
        for _, name, content in selected[:5]
    ]

    system_instruction = (
        "You are GODSPEED, a capable and natural AI assistant "
        "and document intelligence partner for businesses. "
        "Respond conversationally and directly. "
        "For greetings, greet briefly. Do not give a long "
        "introduction or unnecessarily ask for an upload. "
        "Answer the actual request. "
        "When analysing documents, distinguish facts from "
        "assumptions, show calculations when useful, flag "
        "missing information, never invent data, and identify "
        "the source document. For legal, accounting or financial "
        "matters, provide informational assistance and flag "
        "when qualified professional review is needed."
    )

    if context:
        system_instruction += (
            "\n\nRELEVANT DOCUMENT EXTRACTS:\n"
            + "\n\n---\n\n".join(context)
        )

    client = None

    try:
        # Keep a reference to the client during the request.
        client = get_ai_client()

        response = client.models.generate_content(
            model=ai_model(),
            contents=question,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.35
            )
        )

        return jsonify(
            reply=response.text
            or "I couldn't produce a response."
        )

    except Exception as error:

        app.logger.exception(
            "Gemini chat request failed"
        )

        return jsonify(
            error="AI request failed: " + str(error)
        ), 500

    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


# EDIT WORD DOCUMENT
@app.post("/edit-document/<docid>")
def edit_document(docid):

    data = request.get_json(silent=True) or {}

    instructions = (
        data.get("instructions") or ""
    ).strip()

    if not instructions:
        return jsonify(
            error="Describe the changes you want."
        ), 400

    connection = db()

    source = connection.execute(
        """
        SELECT id, name, path, content
        FROM docs
        WHERE id=?
        """,
        (docid,)
    ).fetchone()

    connection.close()

    if not source:
        return jsonify(
            error="That document could not be found."
        ), 404

    if not source["name"].lower().endswith(".docx"):
        return jsonify(
            error="Editing currently supports Word DOCX files. Other file types can still be analysed."
        ), 400

    client = None

    try:
        from docx import Document

        original = Document(source["path"])

        original_text = "\n".join(
            [p.text for p in original.paragraphs]
            +
            [
                cell.text
                for table in original.tables
                for row in table.rows
                for cell in row.cells
            ]
        )

        prompt = (
            "Edit the supplied Word document according to "
            "the user's instructions. Return ONLY the complete "
            "revised document text. Preserve its meaning, "
            "important facts, names, figures and dates. "
            "Do not invent information. Use clear professional "
            "formatting with headings and paragraphs where "
            "appropriate.\n\n"
            "USER INSTRUCTIONS:\n"
            + instructions
            + "\n\nDOCUMENT TEXT:\n"
            + original_text[:25000]
        )

        # Keep a reference to the client during the request.
        client = get_ai_client()

        response = client.models.generate_content(
            model=ai_model(),
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.2
            )
        )

        revised_text = (
            response.text or ""
        ).strip()

        if not revised_text:
            return jsonify(
                error="The AI did not return an edited document."
            ), 500

        revised = Document()

        for line in revised_text.splitlines():

            line = line.rstrip()

            if not line:
                revised.add_paragraph("")

            elif len(line) < 100 and (
                line.isupper() or line.endswith(":")
            ):
                revised.add_heading(
                    line.rstrip(":"),
                    level=2
                )

            else:
                revised.add_paragraph(line)

        edit_id = str(uuid.uuid4())

        base = os.path.splitext(
            source["name"]
        )[0]

        output_name = secure_filename(
            base + "_GODSPEED_edited.docx"
        )

        output_path = os.path.join(
            EDIT_DIR,
            edit_id + "_" + output_name
        )

        revised.save(output_path)

        connection = db()

        connection.execute(
            """
            INSERT INTO edited_docs
            VALUES(?,?,?,?,?,?)
            """,
            (
                edit_id,
                docid,
                output_name,
                output_path,
                revised_text[:12000],
                datetime.utcnow().isoformat()
            )
        )

        connection.commit()
        connection.close()

        return jsonify(
            ok=True,
            edit_id=edit_id,
            name=output_name,
            preview=revised_text[:12000],
            download_url=f"/download-edited/{edit_id}"
        )

    except Exception as error:

        app.logger.exception(
            "Document editing failed"
        )

        return jsonify(
            error="Could not edit this document: "
            + str(error)
        ), 500

    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


# DOWNLOAD EDITED DOCUMENT
@app.get("/download-edited/<editid>")
def download_edited(editid):

    connection = db()

    row = connection.execute(
        """
        SELECT name, path
        FROM edited_docs
        WHERE id=?
        """,
        (editid,)
    ).fetchone()

    connection.close()

    if not row or not os.path.isfile(row["path"]):
        abort(404)

    return send_file(
        row["path"],
        as_attachment=True,
        download_name=row["name"],
        mimetype=(
            "application/vnd.openxmlformats-officedocument."
            "wordprocessingml.document"
        )
    )


# EXPORT AI-GENERATED DOCUMENT
@app.post("/export")
def export_doc():

    data = request.get_json(silent=True) or {}

    title = (
        data.get("title")
        or "GODSPEED Document"
    ).strip()

    body = (
        data.get("content") or ""
    ).strip()

    if not body:
        return jsonify(
            error="Nothing to export."
        ), 400

    from docx import Document

    document = Document()

    document.add_heading(title, 0)

    for paragraph in body.split("\n"):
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


if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
