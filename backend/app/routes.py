from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response

from .correlation import CorrelationLimitError, correlate
from .normalizer import InputError, MAX_FILE_SIZE, normalize_records, parse_records
from .schemas import CorrelationRunRequest
from .storage import (get_correlation_group, get_correlation_group_events,
                      get_correlation_group_relationships, get_correlation_groups,
                      get_correlation_run, get_dashboard_summary, get_original,
                      get_records, get_upload, list_uploads, save_upload)

router = APIRouter()
CATEGORIES = {"login", "file_activity", "process", "network"}


@router.get("/uploads")
def uploads():
    return {"uploads": list_uploads()}


@router.get("/dashboard/summary")
def dashboard_summary():
    return get_dashboard_summary()


@router.post("/correlations/run")
def run_correlations(request: CorrelationRunRequest):
    try:
        return correlate(request.window_seconds)
    except CorrelationLimitError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/correlations/groups")
def correlation_groups(run_id: str | None = Query(None)):
    run = get_correlation_run(run_id)
    if run_id is not None and run is None:
        raise HTTPException(404, "Correlation run not found.")
    if run is None:
        return {"run": None, "groups": []}
    summary = {key: run[key] for key in ("id", "window_seconds", "algorithm_version", "created_at", "group_count", "related_event_count")}
    return {"run": summary, "groups": get_correlation_groups(run["id"])}


@router.get("/correlations/groups/{group_id}/events")
def correlation_group_events(group_id: str):
    if not get_correlation_group(group_id):
        raise HTTPException(404, "Correlation group not found.")
    return {"events": get_correlation_group_events(group_id)}


@router.get("/correlations/groups/{group_id}/relationships")
def correlation_group_relationships(group_id: str):
    if not get_correlation_group(group_id):
        raise HTTPException(404, "Correlation group not found.")
    return {"relationships": get_correlation_group_relationships(group_id)}


@router.post("/uploads")
async def create_upload(file: UploadFile = File(...), category: str = Form(...)):
    if category not in CATEGORIES:
        raise HTTPException(422, "category must be one of: login, file_activity, process, network")
    filename = Path(file.filename or "").name
    if not filename or filename.startswith(".") or Path(filename).suffix.casefold() not in {".csv", ".json"}:
        raise HTTPException(415, "Only CSV and JSON files are supported.")
    content = await file.read(MAX_FILE_SIZE + 1)
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(413, "File exceeds the 10 MB upload limit.")
    if not content:
        raise HTTPException(422, "The uploaded file is empty.")
    upload_id = str(uuid4())
    try:
        records = parse_records(filename, content)
    except InputError as exc:
        raise HTTPException(422, str(exc)) from exc
    rows = normalize_records(records, category, filename, upload_id)
    invalid_count = sum(row["issue"] is not None for row in rows)
    summary = {
        "id": upload_id,
        "filename": filename,
        "category": category,
        "record_count": len(records),
        "normalized_count": len(records) - invalid_count,
        "invalid_count": invalid_count,
        "status": "completed_with_errors" if invalid_count else "completed",
        "uploaded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    save_upload(summary, content, file.content_type, rows)
    return {**summary, "records": get_records(upload_id, include_invalid=True)}


@router.get("/uploads/{upload_id}/records")
def records(upload_id: str, include_invalid: bool = Query(False)):
    if not get_upload(upload_id):
        raise HTTPException(404, "Upload not found.")
    return {"records": get_records(upload_id, include_invalid)}


@router.get("/uploads/{upload_id}/original")
def original(upload_id: str):
    item = get_original(upload_id)
    if not item:
        raise HTTPException(404, "Upload not found.")
    metadata, content = item
    safe_name = metadata["filename"].replace('"', "")
    return Response(content, media_type=metadata["content_type"] or "application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{safe_name}"'})
