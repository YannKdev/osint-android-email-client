from __future__ import annotations

import json
import re
from typing import Any

# Faithful Python port of lib/interpreter.ts

Verdict = str  # "found" | "not_found" | "error" | "needs_auth" | "unknown"


def _get_path(obj: Any, path: str) -> Any:
    """
    Resolve a dot/bracket-notation path in a nested object.
    Supports: "a.b.c", "errors[0].message", "a[key].b"
    """
    parts: list[str] = []
    remaining = path

    while remaining:
        if remaining[0] == "[":
            end = remaining.find("]")
            if end == -1:
                break
            parts.append(remaining[1:end])
            remaining = remaining[end + 1:]
            if remaining and remaining[0] == ".":
                remaining = remaining[1:]
        else:
            dot     = remaining.find(".")
            bracket = remaining.find("[")

            if dot == -1 and bracket == -1:
                next_idx = len(remaining)
            elif dot == -1:
                next_idx = bracket
            elif bracket == -1:
                next_idx = dot
            else:
                next_idx = min(dot, bracket)

            parts.append(remaining[:next_idx])
            remaining = remaining[next_idx:]
            if remaining and remaining[0] == ".":
                remaining = remaining[1:]

    current: Any = obj
    for part in parts:
        if current is None:
            return None
        if isinstance(current, list):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(current, dict):
            current = current.get(part)
        else:
            return None

    return current


def _auto_interpret(http_status: int, body: Any) -> tuple[Verdict, str]:
    """Heuristic fallback when no explicit interpret config matches."""
    body_str = json.dumps(body) if body is not None else ""

    if http_status == 404:
        return "not_found", "HTTP 404"
    if http_status == 401:
        return "needs_auth", "HTTP 401 Unauthorized"
    if http_status == 403:
        return "needs_auth", "HTTP 403 Forbidden"
    if http_status >= 500:
        return "error", f"HTTP {http_status} Server Error"

    if http_status in (200, 201):
        patterns: list[tuple[str, Verdict, str]] = [
            (r'"available"\s*:\s*true',      "not_found", "available: true"),
            (r'"available"\s*:\s*false',     "found",     "available: false"),
            (r'"isAvailable"\s*:\s*true',    "not_found", "isAvailable: true"),
            (r'"isAvailable"\s*:\s*false',   "found",     "isAvailable: false"),
            (r'"exists"\s*:\s*true',         "found",     "exists: true"),
            (r'"exists"\s*:\s*false',        "not_found", "exists: false"),
            (r'"user_exists"\s*:\s*true',    "found",     "user_exists: true"),
            (r'"user_exists"\s*:\s*false',   "not_found", "user_exists: false"),
            (r'"registered"\s*:\s*true',     "found",     "registered: true"),
            (r'"registered"\s*:\s*false',    "not_found", "registered: false"),
            (r'"unique"\s*:\s*true',         "not_found", "unique: true"),
            (r'"unique"\s*:\s*false',        "found",     "unique: false"),
            (r'"found"\s*:\s*true',          "found",     "found: true"),
            (r'"found"\s*:\s*false',         "not_found", "found: false"),
        ]
        for pattern, verdict, detail in patterns:
            if re.search(pattern, body_str, re.IGNORECASE):
                return verdict, detail

        if isinstance(body, list) and len(body) == 0:
            return "not_found", "Empty array response"
        if body is None or body == "":
            return "not_found", "Empty response"

        return "found", f"HTTP {http_status}"

    return "unknown", f"HTTP {http_status}"


def interpret_response(
    interpret_cfg: dict[str, Any],
    http_status: int,
    body: Any,
    fetch_error: str | None = None,
) -> tuple[Verdict, str]:
    """
    Determine the verdict for an endpoint response.
    Returns (verdict, detail_string).
    """
    if fetch_error:
        return "error", fetch_error

    cfg = interpret_cfg

    # ── Unknown overrides ────────────────────────────────────────────────────
    if "unknown_if_body_contains" in cfg:
        if isinstance(body, str) and cfg["unknown_if_body_contains"] in body:
            return "unknown", f"body contains: {cfg['unknown_if_body_contains']}"

    if "unknown_if_field_value" in cfg and cfg.get("field_path") and isinstance(body, dict):
        val = _get_path(body, cfg["field_path"])
        if val == cfg["unknown_if_field_value"]:
            return "unknown", f"{cfg['field_path']}: {val}"

    # ── Service-error field ──────────────────────────────────────────────────
    if "error_if_field" in cfg and isinstance(body, dict):
        val = _get_path(body, cfg["error_if_field"])
        if val == cfg.get("error_if_field_value"):
            return "error", f"{cfg['error_if_field']}: {val}"

    # ── Error-code strategy ──────────────────────────────────────────────────
    if "error_field" in cfg and isinstance(body, dict):
        raw = _get_path(body, cfg["error_field"])
        if raw is not None:
            val = str(raw)
            not_found_val = cfg.get("not_found_error_value")
            found_val     = cfg.get("found_error_value")
            if not_found_val is not None and str(not_found_val) in val:
                return "not_found", f"{cfg['error_field']}: {val}"
            if found_val is not None and str(found_val) in val:
                return "found", f"{cfg['error_field']}: {val}"
            if cfg.get("not_found_error_exclusive"):
                return "found", f"{cfg['error_field']}: {val}"

    # ── Raw body matching ────────────────────────────────────────────────────
    if "not_found_if_body_equals" in cfg and body == cfg["not_found_if_body_equals"]:
        return "not_found", f"body: {body}"

    if "not_found_if_body_contains" in cfg:
        if isinstance(body, str) and cfg["not_found_if_body_contains"] in body:
            return "not_found", cfg["not_found_if_body_contains"]

    if "found_if_body_contains" in cfg:
        if isinstance(body, str) and cfg["found_if_body_contains"] in body:
            return "found", cfg["found_if_body_contains"]

    # ── Secondary field override ─────────────────────────────────────────────
    if "not_found_override_field_path" in cfg and isinstance(body, dict):
        override_val = _get_path(body, cfg["not_found_override_field_path"])
        if override_val == cfg.get("not_found_override_field_value"):
            return "not_found", f"{cfg['not_found_override_field_path']}: {override_val}"

    # ── HTTP-status overrides ────────────────────────────────────────────────
    if cfg.get("found_if_http") and http_status in cfg["found_if_http"]:
        return "found", f"HTTP {http_status}"
    if cfg.get("not_found_if_http") and http_status in cfg["not_found_if_http"]:
        return "not_found", f"HTTP {http_status}"

    # ── Field-path strategy ──────────────────────────────────────────────────
    if "field_path" in cfg and body:
        val = _get_path(body, cfg["field_path"])

        if val is None and cfg.get("not_found_if_field_absent"):
            return "not_found", f"{cfg['field_path']}: absent"

        if val is not None:
            if cfg.get("found_if_nonempty") and isinstance(val, list):
                if val:
                    return "found",     f"{cfg['field_path']}: [{', '.join(str(v) for v in val)}]"
                else:
                    return "not_found", f"{cfg['field_path']}: []"

            if cfg.get("available_means_not_found"):
                return ("not_found" if val is True else "found"), f"{cfg['field_path']}: {val}"

            found_value = cfg.get("found_value")
            is_found = (val == found_value) if found_value is not None else bool(val)
            return ("found" if is_found else "not_found"), f"{cfg['field_path']}: {val}"

    # ── Semantic helpers ─────────────────────────────────────────────────────
    if cfg.get("empty_array_is_not_found") and isinstance(body, list) and len(body) == 0:
        return "not_found", "Empty array — no auth methods"

    # ── Auto heuristics ──────────────────────────────────────────────────────
    return _auto_interpret(http_status, body)
