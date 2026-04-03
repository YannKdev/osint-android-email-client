from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import warnings

# Force UTF-8 on Windows before any Rich output
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
from datetime import datetime
from pathlib import Path
from typing import Any

warnings.filterwarnings("ignore")

from core.interpreter import interpret_response
from core.loader import Endpoint, load_endpoints
from core.requester import run_all
from ui.display import OSINTDisplay, console, print_banner


def _validate_email(email: str) -> bool:
    return bool(re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", email))


# ── Result collector ──────────────────────────────────────────────────────────

class ResultCollector:
    """Accumulates all results for JSON / file export."""

    def __init__(self, email: str) -> None:
        self.email     = email
        self.found:     list[dict[str, Any]] = []
        self.not_found: list[dict[str, Any]] = []
        self.unavail:   list[dict[str, Any]] = []

    def add(self, endpoint: Endpoint, verdict: str, detail: str, body: object = None) -> None:
        entry = {
            "id":        endpoint.id,
            "name":      endpoint.name,
            "genre":     endpoint.genre,
            "store_url": endpoint.store_url,
            "detail":    detail,
            "body":      body,
        }
        if verdict == "found":
            self.found.append(entry)
        elif verdict == "not_found":
            self.not_found.append(entry)
        else:
            self.unavail.append(entry)

    @staticmethod
    def _clean_entry(e: dict[str, Any]) -> dict[str, Any]:
        """Remove detail/body fields when they carry no useful information."""
        import re as _re
        result = {k: v for k, v in e.items() if k not in ("detail", "body")}
        # Include detail only when it's more than a bare "HTTP NNN"
        if e.get("detail") and not _re.fullmatch(r"HTTP \d+", e["detail"]):
            result["detail"] = e["detail"]
        # Include body only when non-empty
        body = e.get("body")
        if body not in (None, "", [], {}):
            result["body"] = body
        return result

    def to_dict(self) -> dict[str, Any]:
        total = len(self.found) + len(self.not_found) + len(self.unavail)
        return {
            "email":     self.email,
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "summary": {
                "found":       len(self.found),
                "not_found":   len(self.not_found),
                "unavailable": len(self.unavail),
                "total":       total,
            },
            "found":       sorted(
                [self._clean_entry(e) for e in self.found],
                key=lambda x: x["name"].lower()
            ),
            "not_found":   sorted(self.not_found, key=lambda x: x["name"].lower()),
            "unavailable": sorted(self.unavail,   key=lambda x: x["name"].lower()),
        }


# ── Core runner ───────────────────────────────────────────────────────────────

async def _run(email: str, verbose: bool, as_json: bool, output: Path | None) -> None:
    endpoints  = load_endpoints()
    collector  = ResultCollector(email)
    display    = None if as_json else OSINTDisplay(
        total=len(endpoints), email=email, verbose=verbose
    )

    if display:
        display.start()

    def on_result(
        endpoint: Endpoint,
        status: int | None,
        body: object,
        error: str | None,
    ) -> None:
        verdict, detail = interpret_response(
            interpret_cfg=endpoint.interpret,
            http_status=status or 0,
            body=body,
            fetch_error=error,
        )
        collector.add(endpoint, verdict, detail, body=body if verdict == "found" else None)

        if display:
            display.add_result(
                name=endpoint.name,
                genre=endpoint.genre,
                store_url=endpoint.store_url,
                verdict=verdict,
                detail=detail,
                body=body if verdict == "found" else None,
            )

    await run_all(endpoints, email, on_result)

    # ── Finalize display ──────────────────────────────────────────────────────
    if display:
        display.finish()

    # ── JSON stdout ───────────────────────────────────────────────────────────
    if as_json:
        sys.stdout.buffer.write(
            json.dumps(collector.to_dict(), ensure_ascii=False, indent=2).encode("utf-8")
        )
        sys.stdout.buffer.write(b"\n")

    # ── File export (explicit --output flag) ──────────────────────────────────
    if output:
        _export(collector, output)
        if not as_json:
            console.print(f"  [dim]Saved → {output}[/dim]\n")
        return

    # ── Interactive save prompt (only in display mode, not --json) ────────────
    if not as_json:
        _prompt_save(collector)


def _prompt_save(collector: ResultCollector) -> None:
    try:
        answer = input("  Save results? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return

    if answer not in ("y", "yes", "o", "oui"):
        return

    try:
        raw = input("  Filename [results.json]: ").strip()
    except (EOFError, KeyboardInterrupt):
        return

    path = Path(raw) if raw else Path("results.json")
    if path.suffix.lower() != ".json":
        path = path.with_suffix(".json")

    _export(collector, path)
    console.print(f"\n  [dim]Saved → {path}[/dim]\n")


def _export(collector: ResultCollector, path: Path) -> None:
    data = collector.to_dict()

    if path.suffix.lower() == ".json":
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    else:
        # Plain text export
        lines: list[str] = [
            f"osint-android-email — {data['email']}",
            f"Generated: {data['timestamp']}",
            "",
            f"FOUND: {data['summary']['found']}  |  "
            f"NOT FOUND: {data['summary']['not_found']}  |  "
            f"UNAVAILABLE: {data['summary']['unavailable']}  |  "
            f"TOTAL: {data['summary']['total']}",
            "",
        ]

        if data["found"]:
            lines.append("── POSITIVE MATCHES ──────────────────────────────────")
            for e in data["found"]:
                lines.append(f"  ✔  {e['name']:<36} {e['genre']}")
                lines.append(f"       {e['store_url']}")
                lines.append(f"       {e['detail']}")
                lines.append("")

        if data["not_found"]:
            lines.append("── NOT FOUND ──────────────────────────────────────────")
            for e in data["not_found"]:
                lines.append(f"  –  {e['name']:<36} {e['detail']}")
            lines.append("")

        if data["unavailable"]:
            lines.append("── UNAVAILABLE ────────────────────────────────────────")
            for e in data["unavailable"]:
                lines.append(f"  ✘  {e['name']:<36} {e['detail']}")
            lines.append("")

        path.write_text("\n".join(lines), encoding="utf-8")


# ── CLI ───────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        prog="osint-android-email",
        description="Check email registration across 284 Android app APIs.",
    )
    parser.add_argument("email", help="Target email address")
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Show all results live (found + not found + unavailable)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output results as JSON to stdout (no Rich display)",
    )
    parser.add_argument(
        "--output", "-o",
        metavar="FILE",
        type=Path,
        help="Export results to a file (.json or .txt)",
    )

    args = parser.parse_args()

    if not args.as_json:
        print_banner()

    if not _validate_email(args.email):
        parser.error(f"'{args.email}' is not a valid email address.")

    asyncio.run(_run(
        email=args.email,
        verbose=args.verbose,
        as_json=args.as_json,
        output=args.output,
    ))


if __name__ == "__main__":
    main()
