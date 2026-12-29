# CyberTrace

CyberTrace is a defensive digital forensics workspace for evidence ingestion, log normalization, and explainable event correlation. It supports CSV and JSON evidence in four categories: login, file activity, process, and network.

Uploaded content is parsed strictly as data. It is never executed. The original bytes are stored unchanged in SQLite alongside normalized records and row-level validation issues. The app does not perform threat detection or generate AI reports.

## Requirements

- Python 3.10 or newer
- Node.js 18 or newer and npm

## Start the backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The API health endpoint is `http://localhost:8000/health`; interactive API docs are at `http://localhost:8000/docs`. By default, data is stored in `backend/data/cybertrace.sqlite3`. Set `CYBERTRACE_DB` to change the database path and `CORS_ORIGINS` to a comma-separated list of allowed frontend origins.

SQLite schema migrations are tracked with `PRAGMA user_version` and run transactionally at backend startup. SQLite foreign-key enforcement is enabled on each connection.

Schema version 2 adds persisted correlation runs, groups, group-event membership, and direct relationship tables. Correlation reads normalized records and associated upload metadata from the existing database. A run is reused when its normalized input set, algorithm version, and time window are unchanged.

## Start the frontend

In a second terminal:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open the Vite URL printed in the terminal (normally `http://localhost:5173`). Set `VITE_API_URL` in `frontend/.env` if the API is hosted elsewhere; restart Vite after changing environment variables.

## Evidence format and validation

CSV files must have a header row. JSON may be an object, an array of objects, or an object with a `records`, `events`, `logs`, or `data` array. Files are limited to 10 MB and 100,000 records. Required values are:

| Category | Required fields (common aliases accepted) |
| --- | --- |
| Login | timestamp, user ID |
| File activity | timestamp, event type/action |
| Process | timestamp, event type/process name |
| Network | timestamp, IP address |

Each source row is retained in the database. Rows missing required values or containing an invalid timestamp are shown as review issues with their source fields, rather than silently dropped. Available normalized fields are event ID, UTC timestamp, original timestamp, user ID, IP address, device ID, event type, source filename, category, and raw evidence. Fields absent from the source remain empty; event IDs are not fabricated.

Synthetic examples for all four categories are in `sample_data/`. The `invalid-*.csv` and `invalid-*.json` files are separate validation fixtures. The invalid-structure JSON fixture is rejected at file-structure validation; the other invalid fixtures upload and report row-level issues.

The category-specific minimums above are applied after matching the aliases in `backend/app/normalizer.py`. Matching ignores case and punctuation. Additional columns are retained as source evidence, even if they do not map to the normalized event fields.

## Event correlation

The correlation engine links normalized events from different categories only when both timestamps are valid and inside the selected time window, and at least one valid user ID, IP address, or device ID matches. User/device identifiers use Unicode NFC, trimming, and case folding. IPs are parsed and compared in canonical form. Missing, placeholder, and invalid values do not match. Shared IP links are labeled as IP-only and do not imply shared user identity. Connected groups expose direct relationship reasons and shortest-path direct or indirect membership from a stable anchor.

The run endpoint accepts `window_seconds` from 1 to 86,400; it defaults to 900 seconds. The engine caps stored direct relationships at 250,000 per run and returns a validation error if a run would exceed that bound.

## API

- `GET /health`
- `GET /api/dashboard/summary` (database aggregate totals for the dashboard)
- `GET /api/uploads`
- `POST /api/uploads` (multipart fields: `file`, `category`)
- `GET /api/uploads/{id}/records?include_invalid=true`
- `GET /api/uploads/{id}/original` (downloads unchanged original bytes)
- `POST /api/correlations/run` (JSON body: `{"window_seconds": 900}`)
- `GET /api/correlations/groups?run_id={id}` (omitting `run_id` selects the latest run)
- `GET /api/correlations/groups/{group_id}/events`
- `GET /api/correlations/groups/{group_id}/relationships`

Accepted categories are `login`, `file_activity`, `process`, and `network`.

## Backend tests

```powershell
cd backend
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```
