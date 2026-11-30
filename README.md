# VeriSense

VeriSense is a local-first web application for reviewing scientific and financial
claims in social posts. It analyses pasted posts or public Bluesky posts, returns
an evidence-aware explanation, and saves eligible analysis history for the
authenticated user. Pasted posts can also receive a separate, topic-specific
Personalised Learning Moment with an educational illustration.

## Features

- Register, sign in, and save a basic user profile.
- Analyse pasted/sample-feed posts or scan public Bluesky posts.
- Restrict eligible verification to science and finance; other domains are
excluded by the existing analysis pipeline.
- Use Groq as the primary analysis provider when configured, with Gemini as a
fallback. Gemini also generates Learning Moment text and validates generated
images.
- Retrieve scientific references through the public NCBI PubMed E-utilities API.
- Generate Learning Moment illustrations with Cloudflare Workers AI.
- Review saved analyses and Learning Moments in My Activity.

Learning Moments are triggered only for eligible **pasted/sample-feed**
analyses. The Bluesky scanning workflow remains separate. If image generation is
unavailable, the main analysis remains available and Learning Moment failures
are reported without a paid image-provider fallback.

## Technology

- Backend: Python 3.11+, FastAPI, Uvicorn, Pydantic, HTTPX
- Persistence: MongoDB through PyMongo
- AI: Groq API (optional primary analysis provider), Google Gemini API, and
  Cloudflare Workers AI for images
- Frontend: React, Vite, Axios
- Public data sources: Bluesky AppView and NCBI PubMed E-utilities

## Requirements

- Python 3.11 or newer
- Node.js 22.12+ (or 20.19+) and npm; these versions satisfy the locked Vite
  toolchain
- A MongoDB server, either installed locally or hosted by MongoDB Atlas
- At least one analysis API key: Groq or Gemini
- A Gemini API key for Learning Moment content and image validation
- Cloudflare account credentials for Learning Moment illustrations

No separate password-hashing package, JWT secret, MongoDB API key, Redis
instance, or OpenAI key is used by this project. Password hashing uses Python's
built-in `hashlib.scrypt`; sessions are stored in MongoDB.

## Clone

```powershell
git clone https://github.com/sudarshanpadekal/VeriSense.git
Set-Location VeriSense
```

## MongoDB

The backend uses PyMongo's `MongoClient`. If `MONGODB_URI` is unset, it connects
to `mongodb://localhost:27017`. The database name is `verisense`, with:

- `users`: account details and an embedded profile
- `sessions`: hashed opaque session tokens and expiration times
- `analyses`: per-user analysis history and embedded Learning Moment metadata

Indexes are created on first connection. There is no in-memory or file-based
database fallback. Authentication and history require MongoDB; if it is
unavailable, those operations return an error. An analysis response can still
be returned when saving its history fails, with
`X-Analysis-History-Saved: false`. `/health` confirms that the API process is
running; it does **not** check MongoDB.

Generated illustration files are stored on the backend filesystem under
`backend/static/learning-moments/`; their references are stored with the
analysis in MongoDB. For a hosted deployment, use persistent storage for this
directory or old image files can disappear after a redeploy.

Choose either:

1. **Local MongoDB:** [Install MongoDB Community Server](https://www.mongodb.com/docs/manual/installation/)
   and run it. The default URI works without setting `MONGODB_URI`.
2. **MongoDB Atlas:** [Create an Atlas deployment](https://www.mongodb.com/docs/atlas/getting-started/)
   and database user, allow your machine's IP address in Network Access, and
   copy the cluster connection string into `MONGODB_URI`. The connection string
   contains database credentials; keep it only in `backend/.env`. PyMongo and
   dnspython are installed to support Atlas `mongodb+srv://` URIs.

Atlas connection-string shape (replace the placeholders in your private `.env`,
and URL-encode special characters in the password):

```text
mongodb+srv://<database-user>:<password>@<cluster-host>/verisense?retryWrites=true&w=majority
```

An Atlas API key is not used. Atlas free/shared-cluster availability and limits
are controlled by MongoDB; using a local MongoDB installation requires no Atlas
account.

## Backend setup

### Windows PowerShell

```powershell
py -3.11 -m venv backend\venv
.\backend\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
notepad backend\.env
Set-Location backend
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

The copy command preserves an existing `.env`. Fill in the credentials described
below before starting the server. If PowerShell blocks virtual-environment
activation, use `Set-ExecutionPolicy -Scope Process Bypass` in that terminal,
then activate again.

If using a local MongoDB Windows service, check it with
`Get-Service MongoDB`; start it from an elevated PowerShell if it is stopped.
Alternatively, configure an Atlas URI.

### macOS / Linux

```bash
python3.11 -m venv backend/.venv
source backend/.venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r backend/requirements.txt
test -f backend/.env || cp backend/.env.example backend/.env
${EDITOR:-vi} backend/.env
cd backend
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

The backend checks at startup that at least one of `GROQ_API_KEY` or
`GEMINI_API_KEY` is configured. MongoDB connectivity is checked when the first
database-backed operation runs, not at startup.

## API credentials and environment

The backend reads `backend/.env`; start it from `backend/` as shown above. A
template is provided at [backend/.env.example](backend/.env.example). Never put
these credentials in frontend environment variables or commit a real `.env`.

| Variable | Required? | Purpose and where to obtain it |
| --- | --- | --- |
| `GROQ_API_KEY` | Optional if Gemini is configured; at least one analysis key is required | Primary analysis provider when set. Create a key in the [Groq Console](https://console.groq.com/keys); availability and free/paid limits depend on the current organization plan. Check the [organization limits](https://console.groq.com/settings/limits); Groq is not needed if Gemini is configured. |
| `GEMINI_API_KEY` | Required for Learning Moments; also used as analysis fallback | Create a key in [Google AI Studio](https://aistudio.google.com/apikey). The free tier provides limited model access and quotas; availability changes. Google's unpaid-service terms permit submitted content to be used to improve products and may involve human review. Do not send sensitive/private content using an unpaid key. |
| `CLOUDFLARE_ACCOUNT_ID` | Required only for image generation | Copy the Account ID from the Cloudflare dashboard's Workers AI page. |
| `CLOUDFLARE_API_TOKEN` | Required only for image generation | Follow Cloudflare's [Workers AI REST API setup](https://developers.cloudflare.com/workers-ai/get-started/rest-api/) to create a token from the Workers AI dashboard. A custom token needs Workers AI Read and Edit permissions. Workers AI has a finite free daily allocation; the app does not configure a paid fallback. |
| `MONGODB_URI` | Optional for local MongoDB; required to select a non-default server | Omit for local `mongodb://localhost:27017`, or use the connection string from your MongoDB/Atlas deployment. |
| `SESSION_COOKIE_SECURE` | Optional | Set to `true` only when serving over HTTPS. Leave `false` for local HTTP development. |
| `CORS_ORIGINS` | Optional | Comma-separated frontend origins. Defaults to `http://localhost:5173,http://127.0.0.1:5173`. |

Groq is optional: if its key is omitted, analysis uses Gemini. If only Groq is
configured, analysis can run through Groq, but Gemini-powered Learning Moments
and fallback analysis are unavailable. Cloudflare credentials affect only
illustration generation; missing credentials or exhausted free usage do not
switch to a paid image provider.

Cloudflare currently documents 10,000 Workers AI Neurons per day at no charge;
usage limits and model availability can change. On the Free Workers plan,
requests beyond the allocation fail; the Workers Paid plan charges above the
free allocation. Check the [Workers AI pricing page](https://developers.cloudflare.com/workers-ai/platform/pricing/)
and account billing settings before use. The project currently calls
`@cf/black-forest-labs/flux-2-klein-4b`. The code sends a text prompt and does
not upload a reference image: character consistency is prompt-based, not
image-conditioned.

`frontend/.env.example` documents the optional frontend variable. There are no
frontend API credentials:

| Variable | Required? | Purpose |
| --- | --- | --- |
| `VITE_API_BASE_URL` | Optional | Backend URL; defaults to `http://localhost:8000`. |

## Frontend setup

Open a second terminal at the repository root:

```powershell
Set-Location frontend
npm ci
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
npm run dev
```

Open the local URL printed by Vite. `npm ci` installs the exact versions in
`package-lock.json`. The `.env` copy is optional for the default local backend
and will not overwrite an existing file.

For macOS/Linux, run the same commands with `cd frontend`, `npm ci`, and
`cp .env.example .env` (only if `.env` does not already exist), then
`npm run dev`.

## Use the application

1. Start MongoDB, the backend, and the Vite frontend.
2. Register an account and complete the profile.
3. Paste a post into Sample / Pasted Feed to run an analysis. Eligible pasted
   posts can receive a separate Personalised Learning Moment.
4. Open My Activity to revisit saved analyses and completed Learning Moments;
   opening a previous analysis retrieves its stored image reference rather than
   generating a new image.
5. Use Scan Bluesky Account separately to analyse public posts. It does not
   start Learning Moment generation.

Bluesky public posts and PubMed evidence are retrieved from their public APIs;
they do not require API keys. AI requests send the post text and related
analysis context to the configured provider(s).

## Tests and build

From the repository root, with backend dependencies installed:

```powershell
python -m unittest discover -s backend -p "test*.py"
python -m compileall -q backend\*.py
Set-Location frontend
npm run build
```

No live AI/image-generation request is needed to run these checks.

## Troubleshooting

- **Backend says AI analysis is not configured:** Set `GROQ_API_KEY` or
  `GEMINI_API_KEY` in `backend/.env`, then restart the backend.
- **Learning Moment says Gemini is missing:** Set `GEMINI_API_KEY`; Groq alone
  does not generate Learning Moment content or validate images.
- **MongoDB connection error / HTTP 503:** Start local MongoDB or check the
  Atlas URI, database user password, IP allowlist, and network access. The
  `/health` route does not test the database.
- **Analysis appears but is absent from My Activity:** Check MongoDB and the
  `X-Analysis-History-Saved` response header.
- **Image is unavailable while analysis works:** Check the Cloudflare account
  ID, token permissions, Workers AI quota, and backend logs. Retry the Learning
  Moment after fixing configuration or when the free allocation resets.
- **Browser CORS or sign-in issues:** Keep the frontend origin in
  `CORS_ORIGINS`; use `SESSION_COOKIE_SECURE=false` for local HTTP and `true`
  only for HTTPS.
- **Vite reports an unsupported Node version:** Install Node.js 22.12+ (or
  20.19+) and rerun `npm ci`.

## Security and deployment notes

- Never commit `backend/.env`, `frontend/.env`, API tokens, or database
  credentials. The example files contain variable names and safe defaults only.
- Keep all provider credentials in the backend. Vite variables are bundled into
  frontend code and must not contain secrets.
- Use HTTPS and set `SESSION_COOKIE_SECURE=true` in production. Restrict
  `CORS_ORIGINS` to the actual frontend origin.
- Use a dedicated MongoDB database user with only the permissions the app
  needs, and restrict Atlas network access.
- Free-tier provider terms and quotas vary. Review provider privacy, retention,
  rate-limit, and billing terms before sending real user data.
- The repository may contain a previously tracked `backend/venv/`. `.gitignore`
  cannot untrack files already in Git; review and remove that directory from
  version control before publishing rather than sharing a machine-specific
  virtual environment.
