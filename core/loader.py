from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).parent / "data"


@dataclass
class Endpoint:
    id: str
    name: str
    icon: str | None
    store_url: str
    genre: str
    url: str
    method: str
    headers: dict[str, str]
    body: str | None
    body_type: str | None  # "json" | "form" | None
    interpret: dict[str, Any]


def load_endpoints() -> list[Endpoint]:
    """
    Merge db-requests.json + db-interprets.json + app-meta.json
    into a flat list of Endpoint objects.

    Endpoints missing an interpret config are silently skipped.
    """
    requests_raw  = json.loads((DATA_DIR / "db-requests.json").read_text(encoding="utf-8"))
    interprets_raw = json.loads((DATA_DIR / "db-interprets.json").read_text(encoding="utf-8"))
    meta_raw       = json.loads((DATA_DIR / "app-meta.json").read_text(encoding="utf-8"))

    interpret_index: dict[str, dict] = {
        e["package_id"]: e["interpret"] for e in interprets_raw
    }

    endpoints: list[Endpoint] = []

    for package_id, req in requests_raw.items():
        interpret = interpret_index.get(package_id)
        if not interpret:
            continue

        meta = meta_raw.get(package_id, {})

        endpoints.append(Endpoint(
            id=package_id,
            name=meta.get("title", package_id),
            icon=meta.get("icon"),
            store_url=meta.get("storeUrl", f"https://play.google.com/store/apps/details?id={package_id}"),
            genre=meta.get("genre", ""),
            url=req["url"],
            method=req["method"],
            headers=req.get("headers") or {},
            body=req.get("body"),
            body_type=req.get("bodyType"),
            interpret=interpret,
        ))

    return endpoints
