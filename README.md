# PrepAI · Groq Edition

A Streamlit study assistant powered by Groq, with a built-in MiniLM search index and Google Cloud Run deployment. Upload a PDF, ask questions about it, and review the pages used to answer. You can also generate practice questions, prepare for interviews, and export presentations and résumés.

[Deploy](#deploy-to-google-cloud-run) · [Model selection](#2-select-a-groq-model) · [Project files](#project-files) · [Run locally](#local-development-on-windows) · [Troubleshooting](#troubleshooting)

## Upgrading an existing deployment

1. Download and extract this release into a new directory. For a GitHub repository, copy the contents of `PrepAI_Groq/` into the existing project root, including the hidden configuration files. Keep your existing Git history and private database separate from the archive.
2. Create a [Groq API key](https://console.groq.com/keys). Use the same Google Cloud project, region and service name as before. The deployment script targets `prepai` in `asia-south2` by default. If your region differs, set `REGION` in Cloud Shell before running the script.
3. Deploy the **new source** using the commands below. The script replaces the service’s environment variables and secret bindings with those in this package. Preserve any custom settings before redeploying. It creates a separate `prepai-groq-key` secret and prompts for a signup invite code. Reuse your previous invite code if you want it to stay the same.
4. If you already have a source build pipeline, deploy the updated source through it and bind `GROQ_API_KEY` to your new Secret Manager secret instead. Keep `SIGNUP_CODE`, Firestore access and the same project settings. Remove obsolete model credentials from the new revision. Once verified, retire unused credentials when they are no longer needed for rollback.

Existing accounts and chats in the same Firestore database remain accessible. No embedding conversion is required. On a new session, upload your PDF and rebuild its search index.

## How it works

PrepAI extracts text from each PDF page, splits it into overlapping passages, and uses the bundled MiniLM model to index them. Both the document and query use the same 384-dimensional vectors generated on the app CPU. Indexing requires no Groq requests, external vector database or separate embedding key. For each question, it retrieves up to five passages and sends them with the question to Groq. The dashboard shows recent activity, and History stores past conversations.

| Workspace | What you can do |
| --- | --- |
| Summary | Turn a text-based PDF into revision notes |
| Q&A Assistant | Ask questions with page references or generate MCQs, short answers and long answers |
| Interview Prep | Generate role-specific questions and sample answers from a résumé or job description |
| Aptitude | Practise a topic with worked solutions |
| PPT and Resume | Download editable PowerPoint and Word files |
| History | Reopen saved conversations after signing in |

## Deploy to Google Cloud Run

**Before you start**, choose a dedicated, billing-enabled [Google Cloud project](https://console.cloud.google.com/). Copy its project ID. Your account needs permission to enable APIs, configure IAM, create service accounts and secrets, and deploy Firestore and Cloud Run.

Have your [Groq API key](https://console.groq.com/keys) ready. Enter it only at the hidden prompt.

### 1. Open the project

Upload the archive to your home directory in [Google Cloud Shell](https://shell.cloud.google.com/) and run these commands in Bash.

```bash
cd ~
unzip PrepAI_Groq.zip
cd PrepAI_Groq
```

If you cloned the repository from GitHub, open the directory containing `app.py` and `deploy.sh` and continue below.

### 2. Select a Groq model

The default model is `openai/gpt-oss-20b` on Groq. Its model ID contains the publisher name. This application sends every generation request to `https://api.groq.com/openai/v1/chat/completions` and uses only a Groq key.

Replace `YOUR_PROJECT_ID` with the Google Cloud project ID and run the following command.

```bash
bash deploy.sh YOUR_PROJECT_ID
```

**Optional Llama configuration.** Groq lists Llama 3.3 70B under Enterprise. Only use the alternative command below if your Groq project has access to this model. Check [available models](https://console.groq.com/docs/models) and [your account limits](https://console.groq.com/settings/limits) first.

```bash
GROQ_MODEL='llama-3.3-70b-versatile' bash deploy.sh YOUR_PROJECT_ID
```

### 3. Confirm and verify

1. Review the project ID, region and Groq model. Type `DEPLOY` to proceed.
2. Paste your Groq API key. Choose a separate signup invite code of at least 12 characters. Both prompts hide your input.
3. Open the **PrepAI URL** printed by the script. If migrating existing accounts, complete the import below before registering the same email addresses.
4. Select **Sign Up**, enter the invite code, and create an account. Log in and select **Dashboard → Test AI connection**. This sends a small request to your provider.
5. Open **Summary**, upload a PDF, and select **Build knowledge base**. Ask a question in **Q&A Assistant** and verify its page reference.

> The deployment creates a public login page with invite-only registration. Keep the invite code private. The setup is intended for a small, trusted group. For wider access, add email verification, rate limits and per-user quotas.

## Configuration

| Setting | Default | Purpose |
| --- | --- | --- |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Groq chat model used by all generation tools |
| `GROQ_API_KEY` | Secret Manager | Groq key for server-side requests |
| `AI_TIMEOUT_SECONDS` | `180` | Response timeout between 10 and 600 seconds |
| `SIGNUP_CODE` | Secret Manager | Private registration code for Cloud Run |
| `REGION` | `asia-south2` | Deployment region, Delhi |

To change models, edit `GROQ_MODEL` in **Cloud Run → prepai → Edit & deploy new revision → Variables & Secrets**. Select a model supporting chat completions and JSON object mode for question generation.

The script creates separate build and runtime identities. It grants the runtime identity Firestore access across the project. Each deployment creates new secret versions. Keep versions used by active revisions.

The service starts with 1 CPU, 1 GiB of memory, concurrency 8, session affinity, a 3,600-second request timeout and a configured range of 0–1 instances. Choose a region before creating the default Firestore database. An existing Native database retains its location. Builds, images, open sessions, database operations, secrets and model calls can incur charges. Configure [billing alerts](https://console.cloud.google.com/billing).

## Data and privacy

| Data | Storage and handling |
| --- | --- |
| Accounts, password hashes, activity, filenames and Q&A history | Firestore on Cloud Run, SQLite during local development |
| Uploaded PDFs, search indexes and generated drafts | Current Streamlit session. Download drafts before leaving and re-upload PDFs after a session reset |
| Questions, document excerpts, summary text and résumé details | Sent to Groq when needed. Remove sensitive information before submitting |
| API key and invitation code | Stored as versioned secrets in Google Cloud |

PDF limits are **20 MB, 300 pages and 400,000 extracted characters** per file. Run OCR on scanned pages first. Large summaries or question sets may use multiple Groq requests. If a rate limit pauses a summary, wait as instructed and select **Generate summary** again in the same session. Completed sections are reused until the document or model changes. The client retries a rate-limited request once when Groq asks it to wait 12 seconds or less. When reopening a conversation, check the active PDF before asking another question.

## Project files

| Path | Responsibility |
| --- | --- |
| `run_local.py` | Starts Streamlit locally with a hidden Groq key prompt |
| `app.py` | Authentication, navigation, dashboard and study workflows |
| `assets/style.css`, `.streamlit/config.toml` | Styling, theme and upload settings |
| `utils/ai_client.py` | Provider configuration, authentication, requests and error messages |
| `utils/pdf_loader.py`, `utils/chunker.py` | PDF extraction and page-aware text splitting |
| `utils/embeddings.py`, `utils/vector_store.py`, `utils/rag_pipeline.py` | Semantic search and document-based answers |
| `utils/cloud_db.py`, `utils/local_db.py`, `utils/passwords.py` | Account storage, chat history and password verification |
| `utils/prep_tools.py`, `utils/summarizer.py`, `utils/question_generator.py` | Study tools, document exports and question generation |
| `model/` | MiniLM model, tokenizer, attribution and license |
| `Dockerfile`, `start.sh`, `deploy.sh` | Container build, server startup and Cloud Run deployment |
| `migrate.py`, `tests/` | Optional data import and automated checks |

## Local development on Windows

Open PowerShell in the project directory. Install Python 3.12, then create the environment.

```powershell
py -3.12 -m venv .venv
.\\.venv\\Scripts\\python.exe -m pip install -r requirements.txt
```

Start the app and paste your Groq API key when prompted. The launcher passes it to the Streamlit process without saving it to a file. If `GROQ_API_KEY` is already set, the prompt is skipped.

```powershell
.\.venv\Scripts\python.exe run_local.py
```

Local development uses SQLite unless Firestore is explicitly configured. Local testing requires internet access for generation. To run only the PDF indexing and account workflows without a Groq key, use `.\.venv\Scripts\python.exe -m streamlit run app.py`.

## Import existing accounts

Back up your original `users.db` and close the old application. Use the environment above with the Google Cloud CLI installed. Replace the example path and project ID. The first migration command previews record counts without writing data.

```powershell
gcloud auth application-default login
.\\.venv\\Scripts\\python.exe migrate.py "D:\\PrepAI\\users.db"
```

After checking the counts, run the import once.

```powershell
.\\.venv\\Scripts\\python.exe migrate.py "D:\\PrepAI\\users.db" --project YOUR_PROJECT_ID --apply
```

The importer reads the source database in read-only mode, skips existing email addresses and supports up to 450 records per account. Sign in with the original credentials and confirm that history appears. Keep the database out of Git and deployment archives.

## Testing

```powershell
.\\.venv\\Scripts\\python.exe -m unittest discover -s tests -v
```

The Firestore integration test requires a local emulator and skips automatically when one is unavailable. Automated API checks simulate Groq responses. Verify live credentials after deployment using **Dashboard → Test AI connection**.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Cloud deployment fails | Verify billing, project ID, IAM permissions and organization policy for public access |
| Login fails with a database error | Check the default Firestore Native database and the runtime account’s `roles/datastore.user` role |
| HTTP 401 or 403 | Check the Groq secret version and project access to the selected model |
| HTTP 400 or 404 | Check the Groq model ID and input length |
| HTTP 413 | Use a shorter prompt or smaller PDF section to stay within your Groq token budget |
| HTTP 429 or timeout | Review Groq quota and try a shorter prompt or a smaller document |
| Website opens but AI fails | Run **Test AI connection**. The health endpoint checks the web server only |
| The PDF disappears after reconnecting | Upload it again and rebuild the index. Saved conversations remain in History |

## License

The application uses the MIT license. See `LICENSE` for terms and `model/NOTICE` and `model/LICENSE` for the bundled model.

[Groq models](https://console.groq.com/docs/models) · [Groq rate limits](https://console.groq.com/docs/rate-limits) · [Cloud Run deployments](https://cloud.google.com/run/docs/deploying-source-code) · [Secret Manager](https://cloud.google.com/run/docs/configuring/services/secrets)
