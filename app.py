
import os
import re
import io
import uuid
import sqlite3
import logging
from datetime import datetime

from flask import (
    Flask, render_template, request, jsonify,
    send_file, abort
)
from werkzeug.utils import secure_filename
from google import genai
from google.genai import types


# ==================================================
# GODSPEED CONFIGURATION
# ==================================================

app = Flask(__name__)
app.secret_key = os.environ.get(
    "FLASK_SECRET", "change-this-secret"
)

app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024

DB = os.environ.get("GODSPEED_DB", "godspeed.db")
UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "uploads")
EDIT_DIR = os.environ.get("EDIT_DIR", "edited_documents")

MODEL = os.environ.get(
    "GEMINI_MODEL",
    "gemini-3.1-flash-lite"
)

ALLOWED = {
    "pdf", "docx", "xlsx", "csv",
    "txt", "pptx", "md"
}

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(EDIT_DIR, exist_ok=True)

logging.basicConfig(level=logging.INFO)


# ==================================================
# DATABASE
# ==================================================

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


# ==================================================
# GEMINI AI
# ==================================================

def get_ai_client():
    key = os.environ.get("GEMINI_API_KEY")

    if not key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing from Render environment variables."
        )

    return genai.Client(api_key=key)


def ask_ai(prompt, system_instruction, temperature=0.25):
    client = get_ai_client()

    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=temperature
        )
    )

    return response.text or ""


# ==================================================
# DOCUMENT EXTRACTION
# ==================================================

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
        parts = []

        for paragraph in document.paragraphs:
            if paragraph.text.strip():
                parts.append(paragraph.text)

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

        workbook.close()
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


# ==================================================
# SMART DOCUMENT SEARCH
# ==================================================

STOPWORDS = {
    "the", "and", "for", "are", "was", "were",
    "with", "that", "this", "from", "what",
    "when", "where", "which", "who", "how",
    "does", "did", "can", "could", "would",
    "should", "about", "into", "your", "you",
    "have", "has", "had", "their", "there",
    "then", "than", "also", "please", "tell",
    "show", "give", "find", "explain", "according",
    "document", "documents", "file", "files"
}


def split_into_chunks(text, size=2200, overlap=250):
    text = (text or "").replace("\r", "\n")

    paragraphs = [
        item.strip()
        for item in text.split("\n")
        if item.strip()
    ]

    chunks = []
    current = ""

    for paragraph in paragraphs:

        if len(paragraph) > size:
            if current:
                chunks.append(current)
                current = ""

            start = 0

            while start < len(paragraph):
                chunks.append(
                    paragraph[start:start + size]
                )
                start += size - overlap

            continue

        if len(current) + len(paragraph) + 1 <= size:
            current += (
                "\n" if current else ""
            ) + paragraph
        else:
            if current:
                chunks.append(current)

            current = paragraph

    if current:
        chunks.append(current)

    return chunks


def retrieve_document_context(question, documents):

    if not documents:
        return ""

    lowered_question = question.lower().strip()

    greetings = {
        "hi", "hello", "hey",
        "good morning", "good afternoon",
        "good evening", "thanks", "thank you"
    }

    if lowered_question in greetings:
        return ""

    terms = [
        word.lower()
        for word in re.findall(r"\w{2,}", question)
        if word.lower() not in STOPWORDS
    ]

    generic_reference = any(
        phrase in lowered_question
        for phrase in [
            "this document",
            "this file",
            "what does this say",
            "summarise this",
            "summarize this",
            "read this",
            "explain this",
            "what is in this",
            "uploaded document",
            "uploaded file",
            "what does it say"
        ]
    )

    candidates = []

    for document in documents:

        name = document["name"]
        content = document["content"] or ""

        for index, chunk in enumerate(
            split_into_chunks(content)
        ):

            lower_chunk = chunk.lower()
            score = 0

            for term in terms:
                occurrences = lower_chunk.count(term)

                if occurrences:
                    score += min(occurrences, 5) * 2

                if term in name.lower():
                    score += 4

            if (
                len(lowered_question) > 5
                and lowered_question in lower_chunk
            ):
                score += 10

            if score > 0:
                candidates.append({
                    "score": score,
                    "name": name,
                    "index": index,
                    "text": chunk
                })

    candidates.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    if not candidates:
        if not documents:
            return ""

        latest = documents[0]

        chunks = split_into_chunks(
            latest["content"]
        )

        if generic_reference:
            chosen = chunks[:4]
        else:
            chosen = chunks[:2]

        return (
            "SOURCE DOCUMENT: "
            + latest["name"]
            + "\n"
            + "\n\n".join(chosen)
        )

    selected = []
    counts = {}

    for item in candidates:

        name = item["name"]

        if counts.get(name, 0) >= 3:
            continue

        selected.append(item)
        counts[name] = counts.get(name, 0) + 1

        if len(selected) >= 8:
            break

    context = []

    for item in selected:
        context.append(
            "SOURCE DOCUMENT: "
            + item["name"]
            + "\nPASSAGE:\n"
            + item["text"]
        )

    return "\n\n--------------------\n\n".join(context)


# ==================================================
# HOME PAGE
# ==================================================

@app.get("/")
def home():

    connection = db()

    documents = connection.execute("""
        SELECT id, name, created
        FROM docs
        ORDER BY created DESC
    """).fetchall()

    connection.close()

    return render_template(
        "index.html",
        docs=documents
    )


# ==================================================
# UPLOAD DOCUMENT
# ==================================================

@app.post("/upload")
def upload():

    if "file" not in request.files:
        return jsonify(
            error="Choose a file first."
        ), 400

    file = request.files["file"]

    if not file.filename:
        return jsonify(
            error="Choose a file first."
        ), 400

    name = secure_filename(file.filename)

    ext = (
        name.rsplit(".", 1)[-1].lower()
        if "." in name else ""
    )

    if ext not in ALLOWED:
        return jsonify(
            error=(
                "Supported formats: PDF, DOCX, XLSX, "
                "CSV, TXT, PPTX and MD."
            )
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
        app.logger.exception(
            "Document extraction failed"
        )

        try:
            os.remove(path)
        except OSError:
            pass

        return jsonify(
            error="Could not read this file: " + str(error)
        ), 400

    if not content or not content.strip():

        try:
            os.remove(path)
        except OSError:
            pass

        return jsonify(
            error=(
                "No readable text found. "
                "Scanned PDFs may require OCR."
            )
        ), 400

    connection = db()

    connection.execute(
        "INSERT INTO docs VALUES (?, ?, ?, ?, ?)",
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
        id=document_id,
        message="Document uploaded successfully."
    )


# ==================================================
# LIST DOCUMENTS
# ==================================================

@app.get("/documents")
def list_documents():

    connection = db()

    rows = connection.execute("""
        SELECT id, name, created
        FROM docs
        ORDER BY created DESC
    """).fetchall()

    connection.close()

    return jsonify(
        documents=[dict(row) for row in rows]
    )


# ==================================================
# DELETE DOCUMENT
# ==================================================

@app.post("/delete/<docid>")
def delete_doc(docid):

    connection = db()

    row = connection.execute(
        "SELECT path FROM docs WHERE id=?",
        (docid,)
    ).fetchone()

    if row:

        try:
            if os.path.exists(row["path"]):
                os.remove(row["path"])
        except OSError:
            app.logger.exception(
                "Could not delete document file"
            )

        connection.execute(
            "DELETE FROM docs WHERE id=?",
            (docid,)
        )

        connection.commit()

    connection.close()

    return jsonify(ok=True)


# ==================================================
# AI CHAT AND DOCUMENT INTELLIGENCE
# ==================================================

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

    try:

        connection = db()

        documents = connection.execute("""
            SELECT name, content, created
            FROM docs
            ORDER BY created DESC
        """).fetchall()

        connection.close()

        context = retrieve_document_context(
            question,
            documents
        )

        system_instruction = """
You are GODSPEED, a professional AI document
intelligence assistant for businesses and organisations.

Your responsibilities include:

- Understanding uploaded documents.
- Answering questions using document evidence.
- Comparing documents.
- Extracting figures, names, dates and obligations.
- Performing calculations.
- Drafting professional documents.
- Improving and editing business documents.
- Analysing legal, accounting and financial information.

IMPORTANT RULES:

1. Answer the user's actual question directly.
2. Keep greetings and simple questions brief.
3. Do not give unnecessary introductions.
4. Do not ask for documents that are already uploaded.
5. Use the supplied document evidence whenever relevant.
6. Identify the filename used as a source.
7. Never invent figures, dates, names or facts.
8. If evidence is insufficient, say so honestly.
9. Distinguish facts from assumptions.
10. Show calculations when useful.
11. Use clear professional language.
12. For important legal, financial or accounting decisions,
    explain when professional review is appropriate.
13. Never claim to have read information that was not supplied.
14. Do not describe your features unless asked.
"""

        prompt = question

        if context:
            prompt = f"""
USER QUESTION:
{question}

UPLOADED DOCUMENT EVIDENCE:
{context}

Answer the question using the supplied evidence.
Identify the source filename.
If the evidence does not contain the answer,
say so instead of guessing.
"""

        answer = ask_ai(
            prompt,
            system_instruction,
            temperature=0.25
        )

        if not answer.strip():
            answer = "I couldn't produce a response. Please try again."

        return jsonify(
            reply=answer,
            response=answer,
            answer=answer,
            result=answer
        )

    except Exception as error:

        app.logger.exception(
            "Gemini chat request failed"
        )

        return jsonify(
            error="AI request failed: " + str(error)
        ), 500


# ==================================================
# EDIT WORD DOCUMENT
# ==================================================

@app.post("/edit-document/<docid>")
def edit_document(docid):

    data = request.get_json(silent=True) or {}

    instructions = (
        data.get("instructions")
        or data.get("instruction")
        or data.get("prompt")
        or data.get("message")
        or ""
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
            error=(
                "Editing currently supports Word DOCX files. "
                "Other file types can still be analysed."
            )
        ), 400

    try:

        from docx import Document

        original = Document(source["path"])

        parts = [
            paragraph.text
            for paragraph in original.paragraphs
        ]

        for table in original.tables:
            for row in table.rows:
                parts.append(
                    " | ".join(
                        cell.text for cell in row.cells
                    )
                )

        original_text = "\n".join(parts)

        prompt = f"""
You are GODSPEED, an expert professional document editor.

USER INSTRUCTIONS:
{instructions}

ORIGINAL DOCUMENT:
{original_text[:30000]}

Return the complete revised document text.

Preserve important facts, names, dates and figures.
Do not invent information.
Use professional headings and paragraphs.
Return only the revised document.
"""

        revised_text = ask_ai(
            prompt,
            (
                "You are a professional editor. "
                "Return the complete revised document text only. "
                "Do not invent facts."
            ),
            temperature=0.2
        )

        if not revised_text.strip():
            return jsonify(
                error="The AI did not return an edited document."
            ), 500

        revised = Document()

        for line in revised_text.splitlines():

            line = line.rstrip()

            if not line:
                revised.add_paragraph("")

            elif line.startswith("# "):
                revised.add_heading(line[2:], level=1)

            elif line.startswith("## "):
                revised.add_heading(line[3:], level=2)

            elif line.startswith("### "):
                revised.add_heading(line[4:], level=3)

            elif line.startswith("- ") or line.startswith("* "):
                revised.add_paragraph(
                    line[2:],
                    style="List Bullet"
                )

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
            (id, source_id, name, path, preview, created)
            VALUES (?, ?, ?, ?, ?, ?)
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
            id=edit_id,
            name=output_name,
            preview=revised_text[:12000],
            download_url=f"/download-edited/{edit_id}"
        )

    except Exception as error:

        app.logger.exception(
            "Document editing failed"
        )

        return jsonify(
            error="Could not edit this document: " + str(error)
        