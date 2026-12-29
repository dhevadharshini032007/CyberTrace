from collections import defaultdict, deque
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import unicodedata

from .storage import get_correlation_events, save_correlation_run

ALGORITHM_VERSION = "1"
DEFAULT_WINDOW_SECONDS = 15 * 60
MAX_DIRECT_RELATIONSHIPS = 250_000
PLACEHOLDERS = {"", "unknown", "null", "none", "n/a", "na", "not available", "-", "<unknown>"}
REASON_LABELS = {
    "same_user_id": "same user ID",
    "same_ip_address": "same IP address (does not establish the same user)",
    "same_device_id": "same device ID",
}


class CorrelationLimitError(ValueError):
    pass


def _text_identifier(value) -> str | None:
    if value is None or isinstance(value, (dict, list, tuple, bool)):
        return None
    text = unicodedata.normalize("NFC", str(value)).strip().casefold()
    if text in PLACEHOLDERS or len(text) > 512 or any(unicodedata.category(ch) == "Cc" for ch in text):
        return None
    return text


def _ip_identifier(value) -> str | None:
    if value is None or isinstance(value, (dict, list, tuple, bool)):
        return None
    text = str(value).strip()
    if not text or "%" in text:
        return None
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        return address.ipv4_mapped.compressed
    return address.compressed


def _event_time(event: dict) -> datetime | None:
    value = event.get("timestamp")
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _tokens(event: dict) -> list[tuple[str, str, str]]:
    result = []
    for field, reason in (("user_id", "same_user_id"), ("device_id", "same_device_id")):
        value = _text_identifier(event.get(field))
        if value:
            result.append((reason, field, value))
    ip = _ip_identifier(event.get("ip_address"))
    if ip:
        result.append(("same_ip_address", "ip_address", ip))
    return result


def _event_ref(event: dict) -> tuple[str, int]:
    return event["upload_id"], event["row_number"]


def _stable_event_key(event: dict) -> tuple[datetime, str, int]:
    return event["_time"], event["upload_id"], event["row_number"]


def correlate(window_seconds: int) -> dict:
    events = get_correlation_events()
    for item in events:
        item["_time"] = _event_time(item["event"])
        item["_tokens"] = _tokens(item["event"])
    events = sorted((event for event in events if event["_time"] is not None), key=_stable_event_key)

    dataset_material = [{"upload_id": e["upload_id"], "row_number": e["row_number"],
                         "filename": e["filename"], "category": e["category"], "event": e["event"]}
                        for e in events]
    dataset_hash = hashlib.sha256(json.dumps(dataset_material, ensure_ascii=False, sort_keys=True,
                                               separators=(",", ":")).encode("utf-8")).hexdigest()
    fingerprint_material = f"cybertrace-correlation-{ALGORITHM_VERSION}:{window_seconds}:{dataset_hash}"
    fingerprint = hashlib.sha256(fingerprint_material.encode("utf-8")).hexdigest()

    postings: dict[tuple[str, str], list[int]] = defaultdict(list)
    for index, item in enumerate(events):
        for reason, _, value in item["_tokens"]:
            postings[(reason, value)].append(index)

    edge_reasons: dict[tuple[int, int], set[str]] = defaultdict(set)
    edge_deltas: dict[tuple[int, int], float] = {}
    for (reason, _), indexes in postings.items():
        for position, left_index in enumerate(indexes):
            left = events[left_index]
            for right_index in indexes[position + 1:]:
                right = events[right_index]
                delta = (right["_time"] - left["_time"]).total_seconds()
                if delta > window_seconds:
                    break
                if left["category"] == right["category"]:
                    continue
                pair = (left_index, right_index)
                if pair not in edge_reasons and len(edge_reasons) >= MAX_DIRECT_RELATIONSHIPS:
                    raise CorrelationLimitError(f"Correlation would exceed the {MAX_DIRECT_RELATIONSHIPS:,} direct-relationship safety limit.")
                edge_reasons[pair].add(reason)
                edge_deltas[pair] = delta

    parent = list(range(len(events)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[max(left_root, right_root)] = min(left_root, right_root)

    adjacency: dict[int, list[tuple[int, tuple[int, int]]]] = defaultdict(list)
    for pair in edge_reasons:
        left, right = pair
        union(left, right)
        adjacency[left].append((right, pair))
        adjacency[right].append((left, pair))

    components: dict[int, list[int]] = defaultdict(list)
    for index in range(len(events)):
        components[find(index)].append(index)

    built_groups = []
    for component in components.values():
        if len(component) < 2:
            continue
        anchor = min(component, key=lambda index: _stable_event_key(events[index]))
        depths = {anchor: 0}
        via: dict[int, tuple[int, tuple[int, int]]] = {}
        queue = deque([anchor])
        while queue:
            current = queue.popleft()
            neighbors = sorted(adjacency[current], key=lambda item: _stable_event_key(events[item[0]]))
            for neighbor, pair in neighbors:
                if neighbor in depths:
                    continue
                depths[neighbor] = depths[current] + 1
                via[neighbor] = (current, pair)
                queue.append(neighbor)

        members = []
        for index in sorted(component, key=lambda item: (depths[item], _stable_event_key(events[item]))):
            event = events[index]
            if index == anchor:
                members.append({"upload_id": event["upload_id"], "row_number": event["row_number"],
                                "connection_type": "anchor", "relationship_depth": 0,
                                "reasons": [], "time_delta_seconds": None})
                continue
            parent_index, pair = via[index]
            parent_event = events[parent_index]
            members.append({"upload_id": event["upload_id"], "row_number": event["row_number"],
                            "connection_type": "direct" if depths[index] == 1 else "indirect",
                            "relationship_depth": depths[index],
                            "via_upload_id": parent_event["upload_id"], "via_row_number": parent_event["row_number"],
                            "reasons": sorted(edge_reasons[pair]), "time_delta_seconds": edge_deltas[pair]})

        relationships = []
        member_set = set(component)
        for pair in sorted(edge_reasons):
            left_index, right_index = pair
            if left_index not in member_set or right_index not in member_set:
                continue
            left, right = events[left_index], events[right_index]
            relationships.append({"left_upload_id": left["upload_id"], "left_row_number": left["row_number"],
                                  "right_upload_id": right["upload_id"], "right_row_number": right["row_number"],
                                  "matched_identifiers": sorted(edge_reasons[pair]),
                                  "time_delta_seconds": edge_deltas[pair]})
        built_groups.append({"anchor_key": _stable_event_key(events[anchor]), "events": members,
                             "relationships": relationships})

    built_groups.sort(key=lambda group: group["anchor_key"])
    for group in built_groups:
        group.pop("anchor_key", None)
    run, reused = save_correlation_run(fingerprint, window_seconds, ALGORITHM_VERSION, built_groups)
    return {"run_id": run["id"], "window_seconds": run["window_seconds"], "algorithm_version": run["algorithm_version"],
            "created_at": run["created_at"], "group_count": run["group_count"],
            "related_event_count": run["related_event_count"], "reused": reused}
