# GODSPEED Mini — Android-friendly deployment package

This is a Python/Flask prototype. You do **not** need Node.js or a laptop to use the deployed app. Use an Android browser to create a GitHub repository/upload these files, then deploy the repository on a Python hosting service such as Render.

## Deploy from Android (cloud)
1. Extract this ZIP on your phone.
2. Create/sign in to GitHub at https://github.com and create a new **private** repository named `godspeed-mini`.
3. Upload the project files and folders from the extracted ZIP to the repository (keep the folder structure).
4. Open https://render.com in Chrome, sign in, choose **New > Web Service**, and connect your GitHub repository.
5. Render should detect `render.yaml`. If asked, use:
   - Runtime: Python
   - Build command: `pip install -r requirements.txt`
   - Start command: `gunicorn app:app --bind 0.0.0.0:$PORT`
6. In the service's Environment settings, add:
   - `OPENAI_API_KEY` = your secret API key
   - `OPENAI_MODEL` = `gpt-4.1-mini` (or another model available to your API account)
7. Deploy. Open the generated `https://...onrender.com` address on your phone.

## Important
- Never paste your API key into chat, source code, GitHub files, or the browser. Add it only as a hosting secret/environment variable.
- OpenAI API billing is separate from a ChatGPT subscription.
- This prototype extracts text from documents and uses basic keyword retrieval. It is not yet a production-grade vector search or a legal/accounting decision system.
- On free hosting, the service may sleep and its local disk/database may be temporary. Uploaded documents may be lost after a restart/redeploy. Use persistent disk/object storage and backups before real customer use.
- Set `FLASK_SECRET` to a long random secret in hosting environment variables before production use.
- Upload limit: 20 MB per file. Supported: PDF, DOCX, XLSX, CSV, TXT, PPTX, MD.
- Export currently returns a DOCX file. More export formats and stronger document formatting can be added.

## Local run (optional)
Python 3.11+: `pip install -r requirements.txt` then set `OPENAI_API_KEY` and run `python app.py`.
