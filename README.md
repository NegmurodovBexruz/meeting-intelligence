# Meeting Intelligence

Meeting Intelligence is a Telegram-first meeting assistant for business teams. Users can send a voice note, upload an audio file, or paste a transcript in Telegram. The system transcribes and analyzes the meeting with AI, saves structured notes, and syncs everything to a web dashboard where the team can search meetings, edit notes, and track action items.

## What It Does

- Accepts Telegram voice messages, audio files, audio documents, and pasted transcripts.
- Sends processing status updates so users know the meeting is queued and being analyzed.
- Produces structured meeting notes:
  - Short summary
  - Participants
  - Key decisions
  - Topics
  - Action items with assignee, priority, and deadline notes
- Saves every processed meeting to the dashboard automatically.
- Supports reply-based refinements from Telegram, for example: `make it shorter`, `more formal`, or `focus on action items only`.
- Provides a multi-page dashboard:
  - Home overview
  - Searchable meetings list
  - Editable meeting detail page
  - Action items board with status tracking
- Supports Uzbek meeting notes when the source audio/transcript is Uzbek.

## Tech Stack

- **API and dashboard:** FastAPI, Jinja templates, plain JavaScript, CSS
- **Telegram bot:** aiogram
- **Background processing:** Celery
- **Broker:** Redis
- **Database:** PostgreSQL
- **AI:** Google Gemini via `google-genai`
- **Runtime:** Docker Compose

## Architecture

```text
Telegram user
  -> aiogram bot
  -> FastAPI internal bot API
  -> PostgreSQL meeting + processing job
  -> Celery worker
  -> Telegram file download if audio
  -> Gemini transcription and analysis
  -> PostgreSQL structured notes
  -> Telegram result message + dashboard sync
```

The bot never performs AI work directly. It only receives Telegram messages and creates jobs through the API. Long-running transcription and analysis are handled by the worker so Telegram interactions remain responsive.

## Project Structure

```text
apps/
  api/
    core/                 Application settings
    db/                   SQLAlchemy base, session, and models
    routers/              Dashboard pages and JSON/internal APIs
    schemas/              Request/response models
    services/             AI, dashboard queries, Telegram formatting
    static/               CSS and browser JavaScript
    templates/            Jinja dashboard pages
    main.py               FastAPI app bootstrap
  bot/
    handlers/             Telegram audio/transcript handlers
    main.py               aiogram bot entrypoint
  worker/
    tasks/                Celery meeting processing task
    celery_app.py         Celery configuration
infra/
  docker/                 API, bot, and worker Dockerfiles
  docker-compose.yml      Local stack: api, bot, worker, db, redis
requirements.txt
.env.example
README.md
```

## Environment Variables

Create `.env` from the example file:

```powershell
Copy-Item .env.example .env
```

Then fill in these values:

| Variable | Purpose |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | Token from BotFather. Required for the Telegram bot. |
| `GEMINI_API_KEY` | Google Gemini API key. Required for AI audio/transcript analysis. |
| `GEMINI_MODEL` | Primary model. Defaults to `gemini-2.5-flash`. |
| `INTERNAL_API_KEY` | Shared secret used by the bot when calling internal API endpoints. |
| `DATABASE_URL` | Async PostgreSQL URL used by the API and worker. |
| `REDIS_URL` | Redis broker URL used by Celery. |
| `BOT_API_BASE_URL` | API base URL from the bot container. In Docker, use `http://api:8000`. |
| `DASHBOARD_BASE_URL` | Public dashboard URL shown in Telegram result messages. |

Do not commit a real `.env` file. Keep real Telegram and Gemini keys local.

## Running Locally

Start the full stack:

```powershell
docker compose -f infra\docker-compose.yml up -d --build
```

Open the dashboard:

```text
http://localhost:8000
```

Check API health:

```powershell
curl.exe http://localhost:8000/api/v1/health
```

Expected response:

```json
{"ok": true}
```

View running services:

```powershell
docker compose -f infra\docker-compose.yml ps
```

View logs:

```powershell
docker compose -f infra\docker-compose.yml logs -f api worker bot
```

Stop the stack:

```powershell
docker compose -f infra\docker-compose.yml down
```

## How To Use

### Telegram Bot

1. Open your Telegram bot.
2. Send `/start`.
3. Send one of the supported inputs:
   - Voice note
   - Audio file
   - Audio document
   - Text transcript with at least 50 characters
4. Wait for status updates.
5. The bot edits the status message with the final meeting notes and a dashboard link.

To refine an existing meeting, reply to the bot's processed result message with an instruction such as:

```text
make it shorter
focus only on action items
rewrite this in a more formal tone
```

### Dashboard

Use `http://localhost:8000` for:

- **Home:** recent meetings, open action items, and owner workload.
- **Meetings:** searchable and date-filterable meeting archive.
- **Meeting detail:** editable summary, participants, decisions, topics, transcript, and AI refinement.
- **Action items:** all extracted tasks with owner, status, priority, and notes.

The Meetings page search supports:

- Participant names
- Action item text
- Action item owners
- Meeting title
- Summary
- Transcript
- Decisions
- Topics
- Structured AI JSON fields

Date filters are labeled as a search interval: from X time to Y time.

## Processing Pipeline

1. **Receive input**
   - The Telegram bot receives audio, voice, document, or text.
   - It sends the payload to `POST /api/v1/bot/meetings`.

2. **Create meeting and job**
   - The API creates a `meetings` record and a `processing_jobs` record.
   - The database commit happens before the Celery task is queued so the worker can always load the meeting.

3. **Process in worker**
   - The worker updates job status and Telegram progress.
   - For audio, it downloads the Telegram file.
   - Small audio is sent inline to Gemini.
   - Larger audio is uploaded through Gemini Files before analysis.

4. **AI analysis**
   - Gemini is instructed to return JSON only.
   - Uzbek source content is kept in Uzbek Latin text.
   - The expected output includes title, summary, participants, decisions, topics, action items, transcript, and language.

5. **Persist structured notes**
   - The worker saves summary, transcript, participants, decisions, topics, and action items.
   - Action item fields are normalized from both old and new AI shapes, including `task`, `assignee`, `priority`, and `deadline`.

6. **Return results**
   - The Telegram status message is replaced with formatted notes.
   - The dashboard immediately shows the processed meeting.

## AI Behavior

The current AI prompt is designed for business meeting notes and Uzbek language support. For Uzbek audio/transcripts, the model is instructed to keep the output in natural Uzbek Latin text instead of translating it to English.

The worker uses a model fallback strategy:

1. `GEMINI_MODEL` from `.env`, usually `gemini-2.5-flash`
2. `gemini-2.5-flash-lite`
3. `gemini-2.0-flash`
4. `gemini-2.0-flash-lite`

Transient AI failures such as `503 high demand` are retried. If AI still fails, the meeting is marked as failed instead of saving low-quality fallback notes as completed.

## Useful Development Commands

Compile-check Python files:

```powershell
python -m compileall apps
```

Rebuild only API and worker after backend changes:

```powershell
docker compose -f infra\docker-compose.yml up -d --build api worker
```

Rebuild only API after dashboard/query changes:

```powershell
docker compose -f infra\docker-compose.yml up -d --build api
```

Check recent API and worker logs:

```powershell
docker compose -f infra\docker-compose.yml logs --tail=120 api worker
```

Run a quick meetings search smoke test:

```powershell
curl.exe "http://localhost:8000/meetings?q=Anvar"
curl.exe "http://localhost:8000/api/v1/meetings?q=logotip"
```

## Resolved Issues And Notes

### Celery task was not registered

**Symptom:** meetings were created but the worker did not process them.

**Cause:** the worker app did not explicitly include the task module.

**Fix:** `apps/worker/celery_app.py` includes `apps.worker.tasks.process_meeting`, so Celery registers `process_meeting_task`.

### Worker event-loop/database errors

**Symptom:** async PostgreSQL connection errors appeared during worker runs.

**Cause:** async connections were reused across separate `asyncio.run(...)` event loops in Celery.

**Fix:** the async SQLAlchemy engine uses `NullPool`, avoiding cross-loop asyncpg connection reuse.

### Worker failed on Windows-like multiprocessing behavior

**Symptom:** Celery process pool behavior was unreliable for this async workload.

**Fix:** the worker container runs Celery with `--pool=solo --concurrency=1`, which is simpler and stable for this local stack.

### Worker could not load newly created meetings

**Symptom:** a Celery job could start before the meeting row was committed.

**Cause:** the API queued the task before committing the database transaction.

**Fix:** the API commits the meeting and job before enqueueing the worker task.

### Gemini rejected the response schema

**Symptom:** Gemini returned schema-related errors around unsupported JSON Schema fields.

**Cause:** the generated schema included fields that Gemini's response schema mode rejected.

**Fix:** the implementation uses `response_mime_type="application/json"` and validates/parses JSON in application code.

### Gemini returned `503 high demand`

**Symptom:** audio or transcript processing failed when Gemini was temporarily overloaded.

**Fix:** AI calls now retry transient failures and fall back to other Gemini Flash models. If all models fail, the meeting is marked failed instead of saving poor heuristic output as completed.

### Poor fallback notes were saved as completed

**Symptom:** meeting title, participants, decisions, and topics were low quality because a heuristic fallback was saved after AI failure.

**Fix:** real bot/API processing now does not silently save heuristic output when Gemini is configured but unavailable. The system either gets a valid AI result or marks the job failed.

### Uzbek audio produced English notes

**Symptom:** Uzbek audio was transcribed or summarized in English.

**Fix:** the AI prompt explicitly instructs the model to preserve the source language and return Uzbek meetings in Uzbek Latin text.

### Meeting edit save gave no clear feedback

**Symptom:** saving a meeting did not clearly return the user to the detail page or show confirmation.

**Fix:** meeting save redirects to the detail page with `?saved=1`, and the frontend shows a toast notification.

### Meetings filter crashed or missed content

**Symptom:** filtering by participants, action items, decisions, or topics either missed results or caused a server error.

**Cause:** search originally only covered meeting columns. Later, subqueries needed aliases to avoid SQLAlchemy auto-correlation issues.

**Fix:** search now uses aliased `EXISTS` subqueries for decisions, topics, and action items, plus JSON/text fields for participants and structured AI data.

## Current Limitations

- The dashboard uses server-rendered pages with lightweight JavaScript, not a separate frontend framework.
- There is no authentication layer yet; add one before exposing the dashboard publicly.
- Database tables are created with SQLAlchemy metadata on startup. For production, replace this with Alembic migrations.
- The worker runs with single concurrency in the local Docker setup. Increase carefully only after validating AI rate limits and database behavior.
- Telegram bot commands are still minimal; the main workflow is message-driven.

## Production Considerations

Before deploying this outside local development:

- Add authentication and organization/team scoping.
- Store Telegram files or transcripts according to company data retention rules.
- Move secrets to a managed secret store.
- Add migrations instead of automatic `create_all`.
- Add observability for worker failures, Gemini latency, and queue depth.
- Add rate limiting for bot and API endpoints.
- Add backup and retention policy for PostgreSQL.
- Consider background reprocessing for failed AI jobs.

## API Surfaces

Common endpoints:

```text
GET  /api/v1/health
GET  /api/v1/meetings
GET  /api/v1/meetings/{meeting_id}
PATCH /api/v1/meetings/{meeting_id}
POST /api/v1/meetings/{meeting_id}/refine
GET  /api/v1/action-items
PATCH /api/v1/action-items/{action_item_id}
POST /api/v1/bot/meetings
GET  /api/v1/bot/meetings/by-message
```

Dashboard pages:

```text
GET /
GET /meetings
GET /meetings/{meeting_id}
GET /action-items
```
