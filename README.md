# Shared Calendar

A shared Google Calendar app for coordinating events, spotting scheduling conflicts, and managing bookings through a web interface or an AI assistant.

## Features

- Sign in with Google OAuth.
- View and manage events on a shared Google Calendar.
- Create, edit, and delete events, with conflict checks before changes are made.
- See conflicting bookings and suggested alternative time slots.
- Use the in-app Gemini chat to request calendar changes in natural language.
- Connect MCP clients over Streamable HTTP or local stdio. Gemini and Claude clients can provide voice input and send the transcription to the calendar tools.
- Store user records in MongoDB and encrypt Google OAuth credentials before saving them.

## Project layout

```text
.
├── .agents/skills/shared-calendar/SKILL.md  # MCP assistant workflow
├── backend/                                 # FastAPI API and MCP server
└── frontend/                                # Next.js web app
```

## Requirements

- Python 3.10+
- Node.js and npm
- MongoDB (local or MongoDB Atlas)
- A Google Cloud project with the Google Calendar API enabled and OAuth credentials
- A Google Calendar shared with the accounts that will use the app

Gemini chat additionally requires a Gemini API key. MCP integrations require their own bearer-token configuration.

## Run locally

### 1. Configure and start the backend

```bash
cd backend
cp .env.example .env
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

On Windows, activate the environment with `.venv\Scripts\activate`.

Set the following values in `backend/.env`:

| Variable | Purpose |
| --- | --- |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google OAuth application credentials |
| `GOOGLE_REDIRECT_URI` | OAuth callback URL; locally, `http://localhost:8000/auth/callback` |
| `GOOGLE_CALENDAR_ID` | ID of the calendar shared by app users |
| `MONGODB_URI` | MongoDB connection string |
| `SESSION_SECRET` | Long, random secret used to sign app sessions |
| `FRONTEND_ORIGINS` | Comma-separated, exact frontend origins allowed by CORS |

`MONGODB_DATABASE` defaults to `shared_calendar`. `TOKEN_ENCRYPTION_KEY` can be set to a Fernet key; if omitted, the backend derives a separate encryption key from `SESSION_SECRET`. Keep all secrets in environment variables or ignored local `.env` files—never commit them.

For AI chat, set `GEMINI_API_KEY` on the backend. `GEMINI_MODEL` is optional and defaults to `gemini-4-neon`.

In Google Cloud Console, enable the Google Calendar API, add the callback URL above to the OAuth client's authorized redirect URIs, and share the target calendar with the users who need access.

### 2. Configure and start the frontend

Create `frontend/.env.local`:

```dotenv
NEXT_PUBLIC_API_URL=http://localhost:8000
```

Then run:

```bash
cd frontend
npm ci
npm run dev
```

Open [http://localhost:3000](http://localhost:3000).

## MCP and voice workflow

The backend exposes MCP tools at `/mcp` using Streamable HTTP and also supports local stdio clients. Voice capture and transcription are provided by the connected Gemini or Claude client; the MCP tools process the resulting text request.

The shared-calendar skill describes the required workflow for scheduling, editing, cancellation, conflict handling, and confirmation:

- [`.agents/skills/shared-calendar/SKILL.md`](.agents/skills/shared-calendar/SKILL.md)
- [Backend setup and MCP guide](backend/README.md)

For remote MCP, deploy the backend over HTTPS and configure `MCP_API_TOKEN`, `MCP_ALLOWED_HOSTS`, `MCP_ALLOWED_ORIGINS`, `CALENDAR_API_URL`, and a user-scoped `CALENDAR_API_TOKEN` on the backend. Never put bearer tokens in the skill file or source control. The backend guide contains the full setup steps and local client examples.

## Tests and production build

Run backend tests:

```bash
cd backend
source .venv/bin/activate
python -m pytest
```

Build the frontend:

```bash
cd frontend
npm ci
npm run build
```

## Security notes

- Google sign-in is handled by OAuth; the app does not store Google account passwords.
- Google OAuth credentials are encrypted before persistence.
- Keep `.env`, `.env.local`, MCP bearer tokens, and deployment secrets out of Git.
- Configure exact trusted origins and hosts; do not use wildcard CORS or MCP host rules.
- MCP credentials are user-scoped. Do not share one user's `CALENDAR_API_TOKEN` with another user.
