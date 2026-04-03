from __future__ import annotations

import re
from typing import Any

# ── Fields that may hold useful string values ─────────────────────────────────
_NAME_FIELDS = (
    "name", "fullName", "full_name", "displayName", "display_name",
    "firstName", "first_name", "lastName", "last_name",
    "username", "user_name", "Username",   # Username → Houzz
    "nickname", "login",
    "NomeCliente",                          # Next Fit
)
_EMAIL_FIELDS = (
    "email", "emailAddress", "email_address",
    "mail",
    "principal_username",                   # SafetyCulture returns the actual email
)
_ACCOUNT_FIELDS = (
    "account", "accountType", "account_type",
    "subscription", "plan", "tier",
    "userSubscription",                     # iHeartRadio
    "user_state", "account_state",          # Mango
    "authenticationMethod",                 # ClassApp → "oauthCode" / "password"
)

# ── Fields that may hold lists / regions / groups ─────────────────────────────
_LIST_FIELDS = (
    "userRegions", "regions", "region",
    "groups", "gyms", "studios",
    "authenticationMethods", "providers",
    "signinMethods", "allProviders",        # Ivuu → ["password", "google", ...]
    "strategies",                           # Basecamp
    "connections",                          # SafetyCulture
    "roles", "courses",                     # Duolingo
)

# ── Scalar extra fields (interesting but don't fit above categories) ───────────
_SCALAR_EXTRA: tuple[tuple[str, str], ...] = (
    ("streak",      "Streak"),              # Duolingo
    ("countryCode", "Country"),             # iHeartRadio
)

# ── Avatar / profile picture fields ───────────────────────────────────────────
_AVATAR_FIELDS = (
    "avatar", "avatarUrl", "avatar_url",
    "picture", "pictureUrl", "picture_url",
    "photoUrl", "photo_url", "profileImage", "profile_image",
    "profilePicture", "profile_picture", "imageUrl", "image_url",
)
# Adobe returns {"images": {"50": url, "100": url, ..., "276": url}}
_ADOBE_IMAGE_SIZES = ("276", "230", "138", "115", "100", "50")

# ── Patterns that are just "wrong password" noise — not real extra data ───────
_NOISE = re.compile(
    r"invalid.?password|wrong.?password|incorrect.?password|password.?incorrect|"
    r"authentication.?failed|login.?failed|account.?locked|INVALID_PASSWORD|"
    r"incorrect.?credentials|bad.?password",
    re.IGNORECASE,
)


def _collect(obj: Any, depth: int = 0) -> dict[str, Any]:
    """Recursively harvest interesting field values from a nested body."""
    found: dict[str, Any] = {}
    if depth > 6:
        return found
    if isinstance(obj, dict):
        for key, val in obj.items():
            scalar_keys = tuple(k for k, _ in _SCALAR_EXTRA)
            all_interesting = _NAME_FIELDS + _EMAIL_FIELDS + _ACCOUNT_FIELDS + _LIST_FIELDS + _AVATAR_FIELDS + scalar_keys
            if key in all_interesting:
                found[key] = val
            # Adobe-style: {"images": {"276": url, ...}}
            if key == "images" and isinstance(val, dict):
                found["__adobe_images"] = val
            if isinstance(val, (dict, list)):
                found.update(_collect(val, depth + 1))
    elif isinstance(obj, list):
        for item in obj[:3]:
            found.update(_collect(item, depth + 1))
    return found


def get_extra(body: Any) -> list[str]:
    """
    Extract human-readable extra info from a found-response body.
    Returns at most 3 formatted strings.
    Skips values that are just error-confirmation noise.
    """
    if not isinstance(body, (dict, list)):
        return []

    c = _collect(body)
    out: list[str] = []

    def _is_valid_str(v: Any) -> bool:
        return (
            isinstance(v, str)
            and v.strip()
            and v.lower() not in ("null", "none", "", "false", "true")
            and not _NOISE.search(v)
        )

    # 1. Real name / username
    for field in _NAME_FIELDS:
        val = c.get(field)
        if _is_valid_str(val):
            out.append(f"Name: {val.strip()}")  # type: ignore[union-attr]
            break

    # 2. Email confirmed back by the API
    for field in _EMAIL_FIELDS:
        val = c.get(field)
        if isinstance(val, str) and "@" in val:
            out.append(f"Email: {val.strip()}")
            break

    # 3. Account type / plan
    for field in _ACCOUNT_FIELDS:
        val = c.get(field)
        if _is_valid_str(val):
            out.append(f"Account: {val.strip()}")  # type: ignore[union-attr]
            break

    # 4. Avatar / profile picture URL
    # Standard fields
    for field in _AVATAR_FIELDS:
        val = c.get(field)
        if isinstance(val, str) and val.startswith("http"):
            out.append(f"Avatar: {val.strip()}")
            break
    else:
        # Adobe-style images dict — pick the largest size
        adobe_imgs = c.get("__adobe_images")
        if isinstance(adobe_imgs, dict):
            for size in _ADOBE_IMAGE_SIZES:
                url = adobe_imgs.get(size)
                if isinstance(url, str) and url.startswith("http"):
                    out.append(f"Avatar: {url.strip()}")
                    break

    # 5. Regions / groups / providers (lists)
    for field in _LIST_FIELDS:
        val = c.get(field)
        if not val:
            continue
        if isinstance(val, list) and val:
            names: list[str] = []
            for item in val[:5]:
                if isinstance(item, str):
                    names.append(item)
                elif isinstance(item, dict):
                    n = (item.get("name") or item.get("NomeFantasia")
                         or item.get("title") or item.get("url"))
                    if n:
                        names.append(str(n))
            if names:
                label = field.replace("user", "").replace("authentication", "auth").capitalize()
                out.append(f"{label}: {', '.join(names[:3])}")
                break
        elif _is_valid_str(val):
            label = field.capitalize()
            out.append(f"{label}: {val}")
            break

    # 6. Scalar extras (streak, country, ...)
    for field, label in _SCALAR_EXTRA:
        val = c.get(field)
        if val is not None and val not in (0, "", None, False, "false", "null"):
            out.append(f"{label}: {val}")

    return out[:4]
