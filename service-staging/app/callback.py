"""
Delivers a finished /compose result to the caller's callback endpoint for the
async path — a plain, bounded-retry HTTP POST. No persistent queue/DLQ: this
service holds no durable state, so a delivery that exhausts retries is just
logged; the host application is expected to run its own timeout guard for an
orphaned job.
"""
import logging
import time

import httpx

logger = logging.getLogger(__name__)

_CALLBACK_TIMEOUT_SECONDS = 30
_MAX_ATTEMPTS = 3


def deliver(
    callback_url: str,
    callback_token: str | None,
    job_id: str,
    pdf_bytes: bytes,
    result_hash: str | None,
    skipped_elements: list[str] | None = None,
) -> None:
    # No scheme/host check here — callback_url has already
    # passed manifest.py's ComposeManifest._urls_are_allowlisted validator
    # against ALLOWED_CALLBACK_HOSTS, at request-parse time, well before
    # this ever runs.
    headers = {}
    if callback_token:
        headers["X-Callback-Token"] = callback_token
    if result_hash:
        headers["X-Result-Sha256"] = result_hash
    if skipped_elements:
        headers["X-Compose-Warnings"] = "; ".join(
            f"element_skipped:{s}" for s in skipped_elements
        )

    files = {"file": ("document.pdf", pdf_bytes, "application/pdf")}
    data = {"job_id": job_id}

    for attempt in range(1, _MAX_ATTEMPTS + 1):
        try:
            with httpx.Client(timeout=_CALLBACK_TIMEOUT_SECONDS) as client:
                response = client.post(callback_url, headers=headers, files=files, data=data)
                response.raise_for_status()
            return
        except httpx.HTTPError as exc:
            logger.warning(
                "compose callback delivery failed (attempt %s/%s), job_id=%s: %s",
                attempt, _MAX_ATTEMPTS, job_id, exc,
            )
            # Back off between retries instead of firing all 3
            # attempts back-to-back, which lands them all inside the same
            # brief outage. No sleep after the last attempt — there's
            # nothing left to wait for. The composed PDF is already done at
            # this point, so waiting a few seconds here is far cheaper than
            # losing it and recomposing.
            if attempt < _MAX_ATTEMPTS:
                time.sleep(2 ** attempt)
    logger.error("compose callback delivery exhausted retries, job_id=%s", job_id)


def deliver_failure(callback_url: str, callback_token: str | None, job_id: str, error: str) -> None:
    headers = {}
    if callback_token:
        headers["X-Callback-Token"] = callback_token

    try:
        with httpx.Client(timeout=_CALLBACK_TIMEOUT_SECONDS) as client:
            client.post(callback_url, headers=headers, data={"job_id": job_id, "error": error})
    except httpx.HTTPError as exc:
        logger.warning("compose failure-callback delivery failed, job_id=%s: %s", job_id, exc)
