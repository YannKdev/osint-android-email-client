from __future__ import annotations

import base64
import hashlib
from urllib.parse import quote


def substitute_email(template: str, email: str) -> str:
    """
    Replace all {EMAIL*} placeholders in a template string.

    Supported placeholders:
        {EMAIL}          plain email
        {EMAIL_ENCODED}  URL-encoded (RFC 3986)
        {EMAIL_BASE64}   base64
        {EMAIL_MD5}      MD5 hex
        {EMAIL_SHA1}     SHA-1 hex
        {EMAIL_SHA256}   SHA-256 hex
    """
    if "{EMAIL" not in template:
        return template

    def _hash(algo: str) -> str:
        return hashlib.new(algo, email.encode()).hexdigest()

    # Order matters: longest/most-specific placeholders first
    result = template
    result = result.replace("{EMAIL_ENCODED}", quote(email, safe=""))
    result = result.replace("{EMAIL_BASE64}",  base64.b64encode(email.encode()).decode())
    result = result.replace("{EMAIL_SHA256}",  _hash("sha256"))
    result = result.replace("{EMAIL_SHA1}",    _hash("sha1"))
    result = result.replace("{EMAIL_MD5}",     _hash("md5"))
    result = result.replace("{EMAIL}",         email)
    return result
