"""Canva Connect API integration with full OAuth 2.0 + PKCE flow.

Behaviour:

* If ``CANVA_CLIENT_ID`` and ``CANVA_CLIENT_SECRET`` are configured, the
  ``Connect Canva`` button is shown in the UI and the team can link the
  app to their Canva workspace via the OAuth authorize → callback flow.
* Once connected, an access + refresh token pair is stored in SQLite
  (``canva_tokens`` table). Access tokens are auto-refreshed when within
  60 seconds of expiry.
* As a fallback for power users, ``CANVA_API_TOKEN`` is still honoured —
  if set, the OAuth flow can be skipped entirely.

Per the PRD this is "nice-to-have for V1; PDF download is the primary
output." The integration is fully optional and absence of credentials
hides the UI gracefully.

References:
  - Connect API docs:    https://www.canva.dev/docs/connect/
  - OAuth flow:          https://www.canva.dev/docs/connect/authentication/
  - Asset upload:        https://www.canva.dev/docs/connect/api-reference/asset-uploads/
  - Designs:             https://www.canva.dev/docs/connect/api-reference/designs/
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
from typing import Optional, Tuple
from urllib.parse import urlencode

import requests

import database as db


_AUTHORIZE_URL = "https://www.canva.com/api/oauth/authorize"
_TOKEN_URL = "https://api.canva.com/rest/v1/oauth/token"
_API_BASE_DEFAULT = "https://api.canva.com/rest"
_DEFAULT_SCOPES = "asset:write design:content:write design:meta:read"
_UPLOAD_POLL_TIMEOUT_S = 30
_UPLOAD_POLL_INTERVAL_S = 1.0
_REFRESH_BUFFER_S = 60  # refresh access token if it expires within this window


class CanvaError(RuntimeError):
    """Raised when the Canva Connect API returns a non-success response."""


# ---------------------------------------------------------------------------
# Configuration helpers
# ---------------------------------------------------------------------------

def _client_id() -> Optional[str]:
    return os.environ.get("CANVA_CLIENT_ID") or None


def _client_secret() -> Optional[str]:
    return os.environ.get("CANVA_CLIENT_SECRET") or None


def _redirect_uri() -> str:
    """Where Canva will send the user back after authorizing.
    Defaults to a local URL; override in production via env."""
    return os.environ.get("CANVA_REDIRECT_URI", "http://localhost:5050/canva/callback")


def _scopes() -> str:
    return os.environ.get("CANVA_SCOPES", _DEFAULT_SCOPES)


def _api_base() -> str:
    return os.environ.get("CANVA_API_BASE", _API_BASE_DEFAULT).rstrip("/")


def _static_token() -> Optional[str]:
    """Optional fallback — a manually-issued long-lived access token."""
    return os.environ.get("CANVA_API_TOKEN") or None


def is_configured() -> bool:
    """True if OAuth credentials are configured OR a static token is set.
    This drives whether the ``Connect Canva`` UI is shown."""
    return bool((_client_id() and _client_secret()) or _static_token())


def is_connected() -> bool:
    """True when we have a usable access token (either OAuth-stored
    or a static fallback). Drives the per-report ``Send to Canva`` UI."""
    if _static_token():
        return True
    return db.get_canva_token() is not None


def status() -> dict:
    """Lightweight status payload for templates."""
    info = {
        "configured": is_configured(),
        "connected": is_connected(),
        "mode": None,
        "expires_at": None,
        "scope": None,
    }
    if _static_token():
        info["mode"] = "static_token"
        return info
    if _client_id():
        info["mode"] = "oauth"
        tok = db.get_canva_token()
        if tok:
            info["expires_at"] = tok.get("expires_at")
            info["scope"] = tok.get("scope")
    return info


# ---------------------------------------------------------------------------
# OAuth (PKCE) helpers
# ---------------------------------------------------------------------------

def build_authorize_url(state: str, code_verifier: str) -> str:
    """Return the Canva authorize URL the browser should redirect to.

    Caller MUST persist ``state`` and ``code_verifier`` in the session so
    they can be verified on the callback.
    """
    if not _client_id():
        raise CanvaError("CANVA_CLIENT_ID is not configured")
    challenge = _pkce_challenge(code_verifier)
    params = {
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "scope": _scopes(),
        "response_type": "code",
        "client_id": _client_id(),
        "state": state,
        "redirect_uri": _redirect_uri(),
    }
    return f"{_AUTHORIZE_URL}?{urlencode(params)}"


def new_pkce_pair() -> Tuple[str, str]:
    """Generate a (state, code_verifier) pair to start the OAuth flow."""
    state = secrets.token_urlsafe(24)
    code_verifier = secrets.token_urlsafe(64)
    return state, code_verifier


def _pkce_challenge(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _basic_auth_header() -> dict:
    raw = f"{_client_id()}:{_client_secret()}".encode("ascii")
    return {"Authorization": "Basic " + base64.b64encode(raw).decode("ascii")}


def exchange_code(code: str, code_verifier: str) -> dict:
    """Exchange an auth code for tokens. Persists the result and returns
    the parsed token dict (with ``expires_at`` added)."""
    if not (_client_id() and _client_secret()):
        raise CanvaError("Canva OAuth client credentials are not configured")
    body = {
        "grant_type": "authorization_code",
        "code_verifier": code_verifier,
        "code": code,
        "redirect_uri": _redirect_uri(),
    }
    resp = requests.post(
        _TOKEN_URL,
        headers={**_basic_auth_header(), "Content-Type": "application/x-www-form-urlencoded"},
        data=body,
        timeout=20,
    )
    if resp.status_code >= 400:
        raise CanvaError(f"Canva token exchange failed: {resp.status_code} {resp.text[:300]}")
    tok = resp.json()
    return _persist_token(tok)


def _refresh_access_token(refresh_token: str) -> dict:
    body = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }
    resp = requests.post(
        _TOKEN_URL,
        headers={**_basic_auth_header(), "Content-Type": "application/x-www-form-urlencoded"},
        data=body,
        timeout=20,
    )
    if resp.status_code >= 400:
        raise CanvaError(f"Canva token refresh failed: {resp.status_code} {resp.text[:300]}")
    tok = resp.json()
    # Canva omits refresh_token in some refresh responses; reuse the prior one.
    if not tok.get("refresh_token"):
        tok["refresh_token"] = refresh_token
    return _persist_token(tok)


def _persist_token(tok: dict) -> dict:
    expires_in = int(tok.get("expires_in") or 3600)
    expires_at = int(time.time()) + expires_in
    record = {
        "access_token": tok["access_token"],
        "refresh_token": tok.get("refresh_token"),
        "token_type": tok.get("token_type", "Bearer"),
        "scope": tok.get("scope"),
        "expires_at": expires_at,
    }
    db.save_canva_token(record)
    return record


def disconnect() -> None:
    db.clear_canva_token()


# ---------------------------------------------------------------------------
# Token retrieval (refresh-aware)
# ---------------------------------------------------------------------------

def _get_valid_access_token() -> str:
    if _static_token():
        return _static_token()
    tok = db.get_canva_token()
    if not tok:
        raise CanvaError("Canva is not connected. Please run the Connect Canva flow first.")
    if int(tok["expires_at"]) - int(time.time()) <= _REFRESH_BUFFER_S:
        if not tok.get("refresh_token"):
            raise CanvaError("Canva access token expired and no refresh token is available; please reconnect.")
        tok = _refresh_access_token(tok["refresh_token"])
    return tok["access_token"]


def _auth_headers(extra: Optional[dict] = None) -> dict:
    token = _get_valid_access_token()
    h = {"Authorization": f"Bearer {token}"}
    if extra:
        h.update(extra)
    return h


# ---------------------------------------------------------------------------
# Design Import (PDF → Canva design)
# ---------------------------------------------------------------------------
#
# Canva's `/v1/asset-uploads` is for raster/vector images only and rejects
# PDFs ("Received an unsupported file format PDF"). For PDF -> design we
# use the Design Import API (`/v1/imports`) which accepts PDF/PPTX/DOCX
# binaries and produces ready-to-edit Canva designs.

def _import_design(pdf_bytes: bytes, title: str) -> dict:
    """Upload a PDF via the Design Import API and return the imported
    design's URLs (after the async job completes)."""
    metadata = {"title_base64": base64.b64encode(title[:120].encode("utf-8")).decode("ascii")}
    headers = _auth_headers({
        "Content-Type": "application/octet-stream",
        "Import-Metadata": json.dumps(metadata, separators=(",", ":")),
    })
    resp = requests.post(
        f"{_api_base()}/v1/imports",
        headers=headers,
        data=pdf_bytes,
        timeout=60,
    )
    if resp.status_code >= 400:
        raise CanvaError(f"Canva import failed: {resp.status_code} {resp.text[:300]}")
    job = resp.json().get("job") or {}
    if job.get("status") == "success":
        return _job_result(job)
    job_id = job.get("id")
    if not job_id:
        raise CanvaError("Canva import did not return a job id")
    return _wait_for_import(job_id)


def _wait_for_import(job_id: str) -> dict:
    deadline = time.time() + _UPLOAD_POLL_TIMEOUT_S
    last_status = "in_progress"
    while time.time() < deadline:
        resp = requests.get(
            f"{_api_base()}/v1/imports/{job_id}",
            headers=_auth_headers(),
            timeout=15,
        )
        if resp.status_code >= 400:
            raise CanvaError(f"Canva poll failed: {resp.status_code} {resp.text[:300]}")
        job = resp.json().get("job") or {}
        last_status = job.get("status") or last_status
        if last_status == "success":
            return _job_result(job)
        if last_status == "failed":
            raise CanvaError(f"Canva import job failed: {job}")
        time.sleep(_UPLOAD_POLL_INTERVAL_S)
    raise CanvaError(f"Canva import timed out (last status: {last_status})")


def _job_result(job: dict) -> dict:
    """Pull the first imported design's URLs out of an import job result."""
    designs = job.get("result", {}).get("designs") or job.get("designs") or []
    if not designs:
        raise CanvaError(f"Canva import succeeded without a design payload: {job}")
    design = designs[0]
    urls = design.get("urls") or {}
    return {
        "design_id": design.get("id"),
        "edit_url": urls.get("edit_url"),
        "view_url": urls.get("view_url"),
    }


def export_pdf_to_canva(pdf_bytes: bytes, filename: str, title: str) -> dict:
    """High-level: import the PDF as a Canva design, return URLs."""
    return _import_design(pdf_bytes, title)


# Backwards-compatible alias for older callers.
def is_enabled() -> bool:  # pragma: no cover
    return is_connected()
