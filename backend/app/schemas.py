from typing import Any, Literal

from pydantic import BaseModel, Field

Category = Literal["login", "file_activity", "process", "network"]


class NormalizedEvent(BaseModel):
    record_id: str
    event_id: str | None = None
    timestamp: str | None = None
    original_timestamp: Any = None
    user_id: str | None = None
    ip_address: str | None = None
    device_id: str | None = None
    event_type: str | None = None
    source: str
    category: Category
    raw_evidence: dict[str, Any]


class RecordIssue(BaseModel):
    row_number: int
    reason: str
    raw_evidence: dict[str, Any]


class UploadSummary(BaseModel):
    id: str
    filename: str
    category: Category
    record_count: int
    normalized_count: int
    invalid_count: int
    status: str
    uploaded_at: str


class CorrelationRunRequest(BaseModel):
    window_seconds: int = Field(default=900, ge=1, le=86_400)
