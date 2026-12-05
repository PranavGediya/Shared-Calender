# Shared Calendar API

FastAPI service for Google OAuth, a shared Google Calendar, conflict detection, and event CRUD.
Google credentials and refresh tokens are encrypted before being saved in MongoDB.

## Local setup

1. Copy `.env.example` to `.env` in this directory.
2. Configure Google OAuth credentials in Google Cloud Console:
   - Enable Google Calendar API.
   - Add the exact value of `GOOGLE_REDIRECT_URI` as an authorized redirect URI
     (locally: `http://localhost:8000/auth/callback`). The backend forwards the response
     to the frontend home page, which completes the sign-in flow.
   - Add the Google accounts used for testing as OAuth test users.
   - Share the calendar with those accounts with permission to make changes.
3. Set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `GOOGLE_CALENDAR_ID` in `.env`.
4. Set `MONGODB_URI` to a local MongoDB instance or MongoDB Atlas connection string. The
   configured `MONGODB_DATABASE` (default: `shared_calendar`) and its collections are created
   automatically when data is first saved. A successful Google sign-in creates or updates the
   user's record in the `users` collection; MongoDB assigns its unique `_id`, returned as `id`
   by `GET /auth/me` for new sign-ins. Google credentials are encrypted before storage;
   passwords are not stored because sign-in is handled by Google OAuth.
5. Generate secrets and set them in `.env`:

   ```sh
   ./venv/bin/python -c "import secrets; print(secrets.token_urlsafe(48))"
   ./venv/bin/python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

   Use the first value for `SESSION_SECRET`. `TOKEN_ENCRYPTION_KEY` is optional; when omitted,
   the backend derives a separate encryption key from the session secret using HKDF.
6. Install dependencies and start the API:

   ```sh
   ./venv/bin/python -m pip install -r requirements.txt
   ./venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
   ```

Set `NEXT_PUBLIC_API_URL=http://localhost:8000` in the frontend's local environment and restart
the frontend. For a deployed frontend, use the public HTTPS backend URL instead. Set
`FRONTEND_ORIGINS` to the frontend origin; the backend forwards Google's callback to that origin.

## API routes

- `GET /health`
- `GET /auth/login` returns a Google authorization URL.
- `GET /auth/callback` forwards Google's authorization response to the frontend home page.
- `POST /auth/callback` exchanges `{ "code": "...", "state": "..." }` for a backend bearer token.
- `GET /auth/me` returns the authenticated user.
- `GET /events`
- `POST /events` and `POST /events/check-conflicts`
- `PATCH /events/{event_id}` and `DELETE /events/{event_id}`
- `POST /chat` interprets a calendar request with Gemini and executes the validated action.

Event endpoints require `Authorization: Bearer <token>`. Configure `FRONTEND_ORIGINS` as a
comma-separated allowlist of exact browser origins (`FRONTEND_URL` is accepted as a single-origin
alias). The API does not allow wildcard CORS origins. `JWT_SECRET` and `SHARED_CALENDAR_ID` are
accepted as aliases for `SESSION_SECRET` and `GOOGLE_CALENDAR_ID`.

The in-app chat requires `GEMINI_API_KEY` on the backend (never in frontend variables or source
control); `GEMINI_MODEL` defaults to `gemini-4-neon`. Add the key to the backend deployment
environment and redeploy. The user's chat request (including event details they type) and any
pending clarification details are sent to Gemini to interpret; the existing calendar event list is
not sent to Gemini. The calendar API checks conflicts and provides alternatives before any event is
changed. Deletions require an explicit confirmation, and a conflicting time is only booked after
the user chooses an alternative.

Conflict intervals are half-open: events that meet exactly at a boundary do not overlap.
Alternative slots use `WORKING_HOURS_START`, `WORKING_HOURS_END`, and `SLOT_STEP_MINUTES`
in the requested event timezone.

## MCP server

The backend exposes the MCP tools over Streamable HTTP at `/mcp` for remote clients such as
Gemini Apps, and also supports the local stdio transport for Claude Desktop and Gemini CLI.
Voice input is provided by the AI client; the tools handle the resulting text requests.
Conflicting create/update requests return conflict details and alternative slots without changing
the event. The assistant should offer those alternatives and wait for the user's choice before
retrying. Deletion requires an explicit confirmation argument.

### Remote Streamable HTTP

1. Deploy the backend to a host reachable by Gemini Apps over HTTPS. The MCP URL is
   `https://<your-backend-host>/mcp`; keep the backend's normal API routes available on that host.
2. Set `MCP_API_TOKEN` in the backend deployment environment to a long, random bearer secret.
   Never commit it or put it in the Gemini skill. The backend rejects MCP requests without this
   token, or if the token is not configured. Set `MCP_ALLOWED_HOSTS` to the exact public host
   (for example `calendar.example.com:*`) and `MCP_ALLOWED_ORIGINS` to the exact browser origin
   used by the Gemini connection (for example `https://gemini.google.com`, if applicable). This
   origin is also added to CORS. Do not use wildcard hosts or origins.
3. Sign in to the calendar using the frontend. Copy the `auth_token` value from the browser's
   developer tools under Application/Storage > Local Storage for the frontend origin. Configure
   it as the backend deployment's `CALENDAR_API_TOKEN` environment variable, and set
   `CALENDAR_API_URL` to the backend's internal API URL (for example
   `http://127.0.0.1:8000`). This is the user-scoped bearer token used by MCP tools to call the
   calendar API. Keep both tokens private; renew `CALENDAR_API_TOKEN` after it expires.
4. Add the remote MCP URL and its bearer token to Gemini Apps' custom MCP integration. Install
   the skill at `.agents/skills/shared-calendar/SKILL.md` in the Gemini skill package so the
   assistant follows the event, conflict, and confirmation workflow.
5. To test locally, start the FastAPI backend and send the configured bearer token to `/mcp`.

The remote MCP deployment is scoped to the calendar account represented by
`CALENDAR_API_TOKEN`. Deploy a separate instance and user token for each account; do not share
one user's MCP credentials with other users. HTTPS must terminate at the public deployment or a
trusted reverse proxy in front of it.

### Local stdio server

1. Install the backend requirements into the Python environment used by the MCP clients.
2. Sign in to the calendar in the browser. Copy the `auth_token` value from the browser's
   developer tools under Application/Storage > Local Storage for the frontend origin.
3. Create `backend/.mcp.env` (ignored by Git) with:

   ```dotenv
   CALENDAR_API_URL=http://127.0.0.1:8000
   CALENDAR_API_TOKEN=paste-your-auth_token-here
   ```

   The token is a bearer credential with the same access as the signed-in user. Keep this file
   private. It expires according to `SESSION_TTL_HOURS` (168 hours by default); sign in again and
   replace it when it expires. The API server must be running.
4. Configure the MCP client to launch the server script using the same Python environment used
   above.

Claude Desktop's `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "shared-calendar": {
      "command": "/absolute/path/to/shared-calendar-system/backend/venv/bin/python",
      "args": ["/absolute/path/to/shared-calendar-system/backend/app/mcp_server.py"]
    }
  }
}
```

Gemini CLI's `~/.gemini/settings.json`:

```json
{
  "mcpServers": {
    "shared-calendar": {
      "command": "/absolute/path/to/shared-calendar-system/backend/venv/bin/python",
      "args": ["/absolute/path/to/shared-calendar-system/backend/app/mcp_server.py"]
    }
  }
}
```

Replace both absolute paths with the actual project and Python executable paths. Restart the
client after saving the configuration. The stdio transport is for local clients only; Gemini Apps
and Claude web clients need a publicly reachable HTTPS MCP deployment.

Run the focused tests with:

```sh
./venv/bin/python -m pytest
```
