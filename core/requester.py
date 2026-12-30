from __future__ import annotations

import asyncio
from typing import Any, Callable

import httpx

from .loader import Endpoint
from .substitutor import substitute_email

TIMEOUT     = 12.0   # seconds per request
CONCURRENCY = 20     # max simultaneous requests


async def _fetch(
    client: httpx.AsyncClient,
    endpoint: Endpoint,
    email: str,
) -> tuple[int | None, Any, str | None]:
    """
    Send the request for one endpoint.
    Returns (http_status, parsed_body, error_message).
    On success, error_message is None. On failure, status and body are None.
    """
    try:
        url     = substitute_email(endpoint.url, email)
        headers = {k: substitute_email(v, email) for k, v in endpoint.headers.items()}

        content: bytes | None = None
        if endpoint.body:
            content = substitute_email(endpoint.body, email).encode("utf-8")

        resp = await client.request(
            method=endpoint.method,
            url=url,
            headers=headers,
            content=content,
        )

        # Parse body: try JSON first, fall back to raw text
        body: Any
        try:
            body = resp.json()
        except Exception:
            body = resp.text

        return resp.status_code, body, None

    except httpx.TimeoutException:
        return None, None, "Timeout"
    except httpx.ConnectError as e:
        if "CERTIFICATE_VERIFY_FAILED" in str(e):
            return None, None, "Invalid certificate"
        return None, None, "Connection error"
    except httpx.TooManyRedirects:
        return None, None, "Too many redirects"
    except Exception as e:
        return None, None, str(e)


async def run_all(
    endpoints: list[Endpoint],
    email: str,
    on_result: Callable[[Endpoint, int | None, Any, str | None], None],
) -> None:
    """
    Fire all endpoint requests concurrently (bounded by CONCURRENCY).
    Calls on_result(endpoint, status, body, error) as each completes.
    """
    semaphore = asyncio.Semaphore(CONCURRENCY)

    async with httpx.AsyncClient(
        timeout=TIMEOUT,
        follow_redirects=True,
    ) as client:

        async def bounded(ep: Endpoint) -> None:
            async with semaphore:
                status, body, error = await _fetch(client, ep, email)
            on_result(ep, status, body, error)

        await asyncio.gather(*[bounded(ep) for ep in endpoints])
