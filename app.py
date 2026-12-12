
import os
import re
import io
import uuid
import sqlite3
from datetime import datetime

from flask import (
    Flask, render_template, request, jsonify, send_file
)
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

MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")


# --------------------------------------------------
# DATABASE
# --------------------------------------------------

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


# --------------------------------------------------
# AI CLIENT
# --------------------------------------------------

def get_ai_client():
    key = os.environ.get("GEMINI_API_KEY")

    if not key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing from Render environment variables."
        )

    return genai.Client(api_key=key)


def ask_ai(prompt, system_instruction=None, temperature=0.2):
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


# --------------------------------------------------
# DOCUMENT EXTRACTION
# --------------------------------------------------

def extract(path, ext):

    if ext in {"txt", "md", "csv"}:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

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
        output = []

        for paragraph in document.paragraphs:
            if paragraph.text.strip():
                output.append(paragraph.text)

        for table in document.tables:
            for row in table.rows:
                output.append(
                    " | ".join(cell.text for cell in row.cells)
                )

        return "\n".join(output)

    if ext == "xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(
            path,
            data_only=True,
            read_only=True
        )

        output = []

        for sheet in workbook.worksheets:
            output.append("SHEET: " + sheet.title)

            for row in sheet.iter_rows(values_only=True):
                values = [
                    str(value)
                    for value in row
                    if value is not None
                ]

                if values:
                    output.append(" | ".join(values))

        workbook.close()
        return "\n".join(output)

    if ext == "pptx":
        from pptx import Presentation

        presentation = Presentation(path)
        output = []

        for number, slide in enumerate(presentation.slides, 1):
            output.append(f"SLIDE {number}")

            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text:
                    output.append(shape.text)

        return "\n".join(output)

    return ""


# --------------------------------------------------
# SMART DOCUMENT RETRIEVAL
# --------------------------------------------------

STOPWORDS = {
    "the", "and", "for", "are", "was", "were", "with",
    "that", "this", "from", "what", "when", "where",
    "which", "who", "how", "does", "did", "can", "could",
    "would", "should", "about", "into", "your", "you",
    "have", "has", "had", "its", "their", "there",
    "then", "than", "also", "please", "tell", "show",
    "give", "find", "explain", "according", "document",
    "documents", "file", "files"
}


def split_into_chunks(text, size=2200, overlap=300):
    text = re.sub(r"\r", "\n", text or "")
    paragraphs = [
        p.strip()
        for p in text.split("\n")
        if p.strip()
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
                chunks.append(paragraph[start:start + size])
                start += size - overlap

            continue

        if len(current) + len(paragraph) + 1 <= size:
            current += ("\n" if current else "") + paragraph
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

    question_lower = question.lower().strip()

    greetings = {
        "hi", "hello", "hey", "good morning",
        "good afternoon", "good evening", "thanks",
        "thank you", "how are you"
    }

    if question_lower in greetings:
        return ""

    terms = [
        word.lower()
        for word in re.findall(r"\w{2,}", question)
        if word.lower() not in STOPWORDS
    ]

    generic_reference = any(phrase in question_lower for phrase in [
        "this document", "this file", "the document",
        "the file", "what does this say", "summarise this",
        "summarize this", "read this", "explain this",
        "what is in this", "uploaded document",
        "uploaded file"
    ])

    candidates = []

    for document in documents:
        name = document["name"]
        content = document["content"] or ""

        document_chunks = split_into_chunks(content)

        for index, chunk in enumerate(document_chunks):
            lower = chunk.lower()
            score = 0

            for term in terms:
                occurrences = lower.count(term)
                if occurrences:
                    score += min(occurrences, 5) * 2

            for term in terms:
                if term in name.lower():
                    score += 4

            if question_lower and question_lower in lower:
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

    # If the question is broad, include the latest uploaded
    # document so questions like "What does this say?" work.
    if not candidates and generic_reference:
        latest = documents[0]

        return (
            f"SOURCE DOCUMENT: {latest['name']}\n"
            + "\n\n".join(
                split_into_chunks(latest["content"])[:4]
            )
        )

    # If no terms match, provide a small amount of context
    # from the newest document instead of pretending there
    # are no uploaded documents.
    if not candidates:
        latest = documents[0]

        return (
            f"SOURCE DOCUMENT: {latest['name']}\n"
            + "\n\n".join(
                split_into_chunks(latest["content"])[:2]
            )
        )

    selected = []
    per_document = {}

    for item in candidates:
        name = item["name"]

        if per_document.get(name, 0) >= 3:
            continue

        selected.append(item)
        per_document[name] = per_document.get(name, 0) + 1

        if len(selected) >= 8:
            break

    context = []

    for item in selected:
        context.append(
            f"SOURCE DOCUMENT: {item['name']}\n"
            f"PASSAGE:\n{item['text']}"
        )

    return "\n\n--------------------\n\n".join(context)


# --------------------------------------------------
# HOME
# --------------------------------------------------

@app.get("/")
def home():
    connection = db()

    documents = connection.execute(
        "SELECT id, name, created FROM docs ORDER BY created DESC"
    ).fetchall()

    connection.close()

    return render_template("index.html", docs=documents)


# --------------------------------------------------
# UPLOAD DOCUMENT
# --------------------------------------------------

@app.post("/upload")
def upload():
    if "file" not in request.files:
        return jsonify(error="Choose a file first."), 400

    file = request.files["file"]

    if not file.filename:
        return jsonify(error="Choose a file first."), 400

    name = secure_filename(file.filename)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""

    if ext not in ALLOWED:
        return jsonify(
            error="Supported formats: PDF, DOCX, XLSX, CSV, TXT, PPTX and MD."
        ), 400

    document_id = str(uuid.uuid4())
    path = os.path.join(UPLOAD_DIR, document_id + "_" + name)

    file.save(path)

    try:
        content = extract(path, ext)

    except Exception as error:
        if os.path.exists(path):
            os.remove(path)

        app.logger.exception("Document extraction failed")

        return jsonify(
            error="Could not read this file: " + str(error)
        ), 400

    if not content or not content.strip():
        if os.path.exists(path):
            os.remove(path)

        return jsonify(
            error="No readable text found. Scanned PDFs may need OCR."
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
        message="Document uploaded and indexed successfully."
    )


# --------------------------------------------------
# LIST DOCUMENTS
# --------------------------------------------------

@app.get("/documents")
def list_documents():
    connection = db()

    documents = connection.execute("""
        SELECT id, name, created
        FROM docs
        ORDER BY created DESC
    """).fetchall()

    connection.close()

    return jsonify([
        dict(document)
        for document in documents
    ])


# --------------------------------------------------
# DELETE DOCUMENT
# --------------------------------------------------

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
            app.logger.exception("Could not remove uploaded file")

        connection.execute(
            "DELETE FROM docs WHERE id=?",
            (docid,)
        )

        connection.commit()

    connection.close()

    return jsonify(ok=True)


# --------------------------------------------------
# AI CHAT AND DOCUMENT ANALYSIS
# --------------------------------------------------

@app.post("/chat")
def chat():
    data = request.get_json(silent=True) or {}

    question = (
        data.get("message")
        or data.get("question")
        or ""
    ).strip()

    if not question:
        return jsonify(error="Write a question first."), 400

    if not os.environ.get("GEMINI_API_KEY"):
        return jsonify(
            error="Gemini API key is not configured in Render."
        ), 500

    connection = db()

    documents = connection.execute("""
        SELECT name, content, created
        FROM docs
        ORDER BY created DESC
    """).fetchall()

    connection.close()

    context = retrieve_document_context(question, documents)

    system = """
You are GODSPEED, a professional AI document intelligence
assistant for businesses and organisations.

Your responsibilities include:
- Understanding and analysing uploaded documents.
- Answering questions using evidence from documents.
- Comparing multiple documents.
- Extracting figures, names, dates and obligations.
- Performing calculations and explaining them.
- Drafting and improving professional documents.
- Helping with legal, accounting and financial information.

IMPORTANT RULES:

1. Answer the user's actual question directly.
2. Do not give a long introduction when a short answer is enough.
3. Do not ask the user to upload a document that is already available.
4. Use the supplied document extracts whenever relevant.
5. Identify the source document by its filename.
6. Never invent figures, dates, names, quotations or facts.
7. If the answer is not present in the supplied extracts, say so clearly.
8. Distinguish facts from assumptions and recommendations.
9. Show calculations when the user asks for totals or financial analysis.
10. Use clear, professional language.
11. For legal, accounting and financial matters, explain that
    important decisions may require qualified professional review.
12. If the user simply greets you, respond naturally and briefly.
13. Do not describe your features unless the user asks.
14. When multiple documents are relevant, compare their evidence
    and identify each source.
"""

    if context:
        prompt = f"""
USER QUESTION:
{question}

UPLOADED DOCUMENT EVIDENCE:
{context}

Answer the user's question using the evidence above.
Mention the source filename in your answer.
If the evidence does not contain the answer, say that clearly.
"""
    else:
        prompt = question

    try:
        answer = ask_ai(
            prompt,
            system_instruction=system,
            temperature=0.2
        )

        return jsonify(
            reply=answer,
            response=answer,
            answer=answer,
            result=answer
        )

    except Exception as error:
        app.logger.exception("Gemini request failed")

        return jsonify(
            error="AI request failed: " + str(error)
        ), 500


# --------------------------------------------------
# EDIT A WORD DOCUMENT
# --------------------------------------------------

@app.post("/edit-document/<docid>")
def edit_document(docid):
    data = request.get_json(silent=True) or {}

    instruction = (
        data.get("instruction")
        or data.get("prompt")
        or data.get("message")
        or ""
    ).strip()

    if not instruction:
        return jsonify(
            error="Please describe the changes you want."
        ), 400

    connection = db()

    source = connection.execute(
        "SELECT * FROM docs WHERE id=?",
        (docid,)
    ).fetchone()

    connection.close()

    if not source:
        return jsonify(error="Document not found."), 404

    extension = source["name"].rsplit(".", 1)[-1].lower()

    if extension != "docx":
        return jsonify(
            error="Editing is currently supported for Word DOCX documents."
        ), 400

    try:
        from docx import Document

        original = Document(source["path"])

        original_paragraphs = [
            paragraph.text
            for paragraph in original.paragraphs
        ]

        original_tables = []

        for table in original.tables:
            for row in table.rows:
                original_tables.append(
                    " | ".join(cell.text for cell in row.cells)
                )

        original_text = "\n".join(
            original_paragraphs + original_tables
        )

        if not original_text.strip():
            return jsonify(
                error="This Word document contains no readable text."
            ), 400

        edit_prompt = f"""
You are GODSPEED, a professional document editor.

The user wants the following changes:

{instruction}

Here is the existing document:

{original_text}

Return the complete revised document, not an explanation
of the changes.

Preserve important facts, names, dates, figures and meaning.
Do not invent information.
Use professional formatting with clear headings where appropriate.
"""

        revised_text = ask_ai(
            edit_prompt,
            system_instruction=(
                "You are an expert professional editor. "
                "Return only the complete revised document text."
            ),
            temperature=0.2
        )

        if not revised_text.strip():
            return jsonify(
                error="The AI did not return an edited document."
            ), 500

        edited = Document()

        for line in revised_text.splitlines():
            cleaned = line.strip()

            if not cleaned:
                continue

            if cleaned.startswith("# "):
                edited.add_heading(cleaned[2:], level=1)

            elif cleaned.startswith("## "):
                edited.add_heading(cleaned[3:], level=2)

            elif cleaned.startswith("### "):
                edited.add_heading(cleaned[4:], level=3)

            elif cleaned.startswith("- ") or cleaned.startswith("* "):
                edited.add_paragraph(
                    cleaned[2:],
                    style="List Bullet"
                )

            else:
                edited.add_paragraph(cleaned)

        edit_id = str(uuid.uuid4())

        filename = (
            "GODSPEED_Edited_" +
            secure_filename(source["name"])
        )

        output_path = os.path.join(
            EDIT_DIR,
            edit_id + "_" + filename
        )

        edited.save(output_path)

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
                filename,
                output_path,
                revised_text[:5000],
                datetime.utcnow().isoformat()
            )
        )

        connection.commit()
        connection.close()

        return jsonify(
            ok=True,
            id=edit_id,
            name=filename,
            preview=revised_text[:5000],
            download_url=f"/download-edited/{edit_id}"
        )

    except Exception as error:
        app.logger.exception("Document editing failed")

        return jsonify(
            error="Could not edit document: " + str(error)
        ), 500


# --------------------------------------------------
# DOWNLOAD EDITED DOCUMENT
# --------------------------------------------------

@app.get("/download-edited/<editid>")
def download_edited(editid):
    connection = db()

    document = connection.execute(
        "SELECT * FROM edited_docs WHERE id=?",
        (editid,)
    ).fetchone()

    connection.close()

    if not document:
        return jsonify(error="Edited document not found."), 404

    if not os.path.exists(document["path"]):
        return jsonify(error="The edited file is no longer available."), 404

    return send_file(
        document["path"],
        as_attachment=True,
   