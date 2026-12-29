import json
from datetime import datetime, timezone
from io import BytesIO, StringIO
from typing import Any
from uuid import uuid4

import pandas as pd

MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_RECORDS = 100_000

ALIASES = {
    "event_id": ["event_id", "eventid", "id", "log_id"],
    "timestamp": ["timestamp", "time", "datetime", "date_time", "event_time", "created_at"],
    "user_id": ["user_id", "userid", "user", "username", "account", "actor"],
    "ip_address": ["ip_address", "ip", "source_ip", "src_ip", "remote_ip", "client_ip", "destination_ip", "dest_ip"],
    "device_id": ["device_id", "deviceid", "host_id", "hostname", "host", "computer"],
    "event_type": ["event_type", "type", "action", "activity", "operation", "event", "process_name", "process"],
}
CATEGORY_REQUIREMENTS = {
    "login": ("timestamp", "user_id"),
    "file_activity": ("timestamp", "event_type"),
    "process": ("timestamp", "event_type"),
    "network": ("timestamp", "ip_address"),
}


class InputError(ValueError):
    pass


def _clean(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, (dict, list)):
        return value
    if pd.isna(value):
        return None
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.isoformat()
    return value


def _key(value: str) -> str:
    return "".join(ch for ch in value.casefold() if ch.isalnum())


def _lookup(record: dict, aliases: list[str]) -> Any:
    normalized = {_key(str(key)): value for key, value in record.items()}
    for alias in aliases:
        found = normalized.get(_key(alias))
        if found is not None and str(found).strip() != "":
            return found
    return None


def parse_records(filename: str, content: bytes) -> list[dict]:
    suffix = filename.rsplit(".", 1)[-1].casefold() if "." in filename else ""
    try:
        if suffix == "csv":
            frame = pd.read_csv(BytesIO(content), dtype=object, keep_default_na=True, encoding="utf-8-sig")
            if len(frame.columns) == 0:
                raise InputError("CSV must include a header row.")
            records = frame.to_dict(orient="records")
        elif suffix == "json":
            payload = json.loads(content.decode("utf-8-sig"))
            if isinstance(payload, list):
                records = payload
            elif isinstance(payload, dict):
                records = next((payload[key] for key in ("records", "events", "logs", "data") if isinstance(payload.get(key), list)), [payload])
            else:
                raise InputError("JSON must contain an object or an array of objects.")
            if not all(isinstance(item, dict) for item in records):
                raise InputError("Every JSON record must be an object.")
        else:
            raise InputError("Only .csv and .json files are supported.")
    except InputError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError, ValueError) as exc:
        raise InputError(f"Could not parse file: {exc}") from exc
    if not records:
        raise InputError("The file contains no records.")
    if len(records) > MAX_RECORDS:
        raise InputError(f"File has more than {MAX_RECORDS:,} records.")
    return [{str(k): _clean(v) for k, v in row.items()} for row in records]


def normalize_records(records: list[dict], category: str, source: str, upload_id: str) -> list[dict]:
    result = []
    required = CATEGORY_REQUIREMENTS[category]
    for index, raw in enumerate(records, start=1):
        fields = {name: _clean(_lookup(raw, aliases)) for name, aliases in ALIASES.items()}
        original_timestamp = fields["timestamp"]
        missing = [field for field in required if fields[field] is None]
        timestamp = None
        if original_timestamp is not None:
            try:
                if isinstance(original_timestamp, (dict, list, tuple)):
                    raise ValueError("timestamp must be a scalar value")
                parsed = pd.to_datetime(original_timestamp, errors="coerce", utc=True)
            except (TypeError, ValueError):
                parsed = pd.NaT
            if pd.isna(parsed):
                missing.append("valid timestamp")
            else:
                timestamp = parsed.isoformat().replace("+00:00", "Z")
        issue = None
        if missing:
            issue = "Missing or invalid required field(s): " + ", ".join(dict.fromkeys(missing))
        event = {
            "record_id": f"{upload_id}:{index}",
            "event_id": str(fields["event_id"]) if fields["event_id"] is not None else None,
            "timestamp": timestamp,
            "original_timestamp": original_timestamp,
            "user_id": str(fields["user_id"]) if fields["user_id"] is not None else None,
            "ip_address": str(fields["ip_address"]) if fields["ip_address"] is not None else None,
            "device_id": str(fields["device_id"]) if fields["device_id"] is not None else None,
            "event_type": str(fields["event_type"]) if fields["event_type"] is not None else None,
            "source": source,
            "category": category,
            "raw_evidence": raw,
        }
        result.append({"row_number": index, "normalized": event if issue is None else None, "raw": raw, "issue": issue})
    return result
