from __future__ import annotations

import time
from collections import defaultdict

from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn
from rich.rule import Rule

from core.extra import get_extra

console = Console(highlight=False, legacy_windows=False)

def print_banner() -> None:
    console.print("[bold cyan]OSINT Android emails[/bold cyan]")
    console.print("[dim]https://github.com/YannKdev/osint-android-email-client[/dim]")
    console.print()


_STYLE: dict[str, tuple[str, str]] = {
    "found":      ("✔", "bold green"),
    "not_found":  ("·", "dim"),
    "error":      ("✘", "red"),
    "needs_auth": ("✘", "red"),
    "unknown":    ("✘", "dim red"),
}


class OSINTDisplay:
    def __init__(self, total: int, email: str, verbose: bool = False) -> None:
        self._total   = total
        self._email   = email
        self._verbose = verbose
        self._start   = time.monotonic()

        self._found:     list[dict] = []
        self._not_found: list[dict] = []
        self._unavail:   list[dict] = []

        self._progress = Progress(
            SpinnerColumn(),
            BarColumn(bar_width=36),
            MofNCompleteColumn(),
            console=console,
            transient=True,
        )
        self._task_id = None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> None:
        console.print()
        self._progress.start()
        self._task_id = self._progress.add_task("", total=self._total)

    def add_result(
        self,
        name: str,
        genre: str,
        store_url: str,
        verdict: str,
        detail: str,
        body: object = None,
    ) -> None:
        entry = {"name": name, "genre": genre, "store_url": store_url, "detail": detail, "body": body}

        if verdict == "found":
            self._found.append(entry)
        elif verdict == "not_found":
            self._not_found.append(entry)
        else:
            self._unavail.append(entry)

        if self._verbose:
            icon, style = _STYLE.get(verdict, ("?", "dim"))
            console.print(
                f"  [{style}]{icon}[/{style}]  "
                f"[{style}]{name:<36}[/{style}]"
                f"  [dim]{detail}[/dim]"
            )

        self._progress.advance(self._task_id)

    def finish(self) -> None:
        self._progress.stop()
        elapsed = time.monotonic() - self._start
        self._print_recap(elapsed)

    # ── Recap ─────────────────────────────────────────────────────────────────

    def _print_recap(self, elapsed: float) -> None:
        found_c   = len(self._found)
        nfound_c  = len(self._not_found)
        unavail_c = len(self._unavail)

        console.print()
        console.print(
            f"  [cyan]{self._email}[/cyan]"
            f"  ·  [dim]{self._total} checked"
            f"  ·  {elapsed:.1f}s[/dim]"
        )
        console.print()
        console.print(
            f"  [bold green]{found_c} found[/bold green]"
            f"  [dim]·  {nfound_c} not found"
            f"  ·  {unavail_c} errors[/dim]"
        )

        if not self._found:
            console.print()
            console.print(Rule(style="dim"))
            console.print("  [dim]No positive matches.[/dim]")
            console.print(Rule(style="dim"))
            console.print()
            return

        console.print()
        console.print(Rule(style="dim"))

        by_genre: dict[str, list[dict]] = defaultdict(list)
        for e in self._found:
            by_genre[e["genre"] or "Other"].append(e)

        for genre in sorted(by_genre):
            console.print()
            console.print(f"  [bold]{genre}[/bold]")
            for e in sorted(by_genre[genre], key=lambda x: x["name"].lower()):
                if e["store_url"]:
                    console.print(f"    [link={e['store_url']}][green]{e['name']}[/green][/link]")
                else:
                    console.print(f"    [green]{e['name']}[/green]")
                for info in get_extra(e.get("body")):
                    console.print(f"      [dim]{info}[/dim]")

        console.print()
        console.print(Rule(style="dim"))
        console.print()
