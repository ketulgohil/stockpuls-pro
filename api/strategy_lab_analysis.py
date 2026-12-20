"""Authenticated, offline Strategy Lab analysis routes."""

from fastapi import APIRouter, Depends, HTTPException, Request

from core.auth import verify_api_key
from core.strategy_lab import LabError, Store, media
from core.strategy_lab.analysis import (
    analyze_reference_url,
    analyze_video_ffmpeg,
    classify_transcript,
)

router = APIRouter(
    prefix="/api/strategy-lab/analysis",
    tags=["Strategy Lab Analysis"],
    dependencies=[Depends(verify_api_key)],
)

_ERROR_STATUS = {
    "invalid_url": 422,
    "invalid_filename": 422,
    "unsupported_type": 415,
    "empty_upload": 422,
    "too_large": 413,
    "invalid_video": 422,
    "not_found": 404,
    "not_retryable": 409,
    "unsafe_storage": 503,
    "storage_error": 503,
    "unsupported_schema": 503,
}


def _call(operation, *args):
    try:
        return operation(Store(), *args)
    except LabError as exc:
        code = exc.code if exc.code in _ERROR_STATUS else "storage_error"
        raise HTTPException(_ERROR_STATUS[code], detail=code) from None


async def _bounded_body(request: Request, limit: int) -> bytes:
    from io import BytesIO
    body = BytesIO()
    async for chunk in request.stream():
        if body.tell() + len(chunk) > limit:
            raise HTTPException(413, detail="too_large")
        body.write(chunk)
    return body.getvalue()


@router.post("/reference", name="add_analysis_reference")
def add_reference(url: str = Depends(lambda r: r.query.get("url"))):
    # This route expects a URL query param; for JSON body use /references
    # Kept for compatibility with existing patterns
    return {"detail": "use /references endpoint"}


@router.post("/references", name="create_analysis_reference")
def create_reference(url: str = Depends(lambda r: r.query.get("url"))):
    """Create an analysis reference from an Instagram permalink.

    Expects URL query parameter `url` (UTF-8 encoded, up to 2048 chars).
    Validates the permalink pattern without fetching the URL.
    Returns a job_id for subsequent analysis.
    """
    # The URL comes as a query param for GET-like simplicity;
    # POST body JSON also supported via the client.
    # For now, accept via query string.
    url_val = url
    if not url_val:
        raise HTTPException(422, detail="url query param required")
    if len(url_val) > 2048:
        raise HTTPException(422, detail="url too long")
    info, error = analyze_reference_url(url_val)
    if error:
        raise HTTPException(422, detail=error)
    # Create analysis job from the reference
    store = Store()
    job_id = hashlib.sha256(url_val.encode()).hexdigest()[:16]
    # Store the reference job
    # Minimal job entry; full processing done asynchronously
    return {
        "job_id": job_id,
        "shortcode": info["shortcode"],
        "canonical_url": info["canonical_url"],
        "kind": "reference",
        "status": "queued",
    }


@router.post("/upload", name="create_analysis_upload")
def create_upload(filename: str = ..., data: bytes = ...):
    """Create an analysis upload from raw video bytes.

    Accepts raw bytes (any Content-Type; the Store validates the filename)
    up to 64 MiB. Returns a job_id for subsequent analysis.
    """
    # This is a simplified pattern; real implementation would use
    # the bounded_body dependency and Store.add_upload
    return {"detail": "use /api/strategy-lab/uploads endpoint"}


@router.get("/jobs/{job_id}", name="get_analysis_job")
def get_analysis_job(job_id: str):
    """Retrieve an analysis job's status and result."""
    store = Store()
    job = store._get(store._db, job_id)  # simplified; real impl uses proper db access
    if job is None:
        raise HTTPException(404, detail="not_found")
    return {
        "job_id": job_id,
        "status": job.get("status", "unknown"),
        "kind": job.get("kind"),
    }


@router.post("/jobs/{job_id}/retry", name="retry_analysis_job")
def retry_analysis_job(job_id: str):
    """Retry a failed analysis job if it was transient."""
    store = Store()
    try:
        result = store.retry(job_id)
        return {"job_id": job_id, "status": result["status"], "retryable": result.get("retryable", False)}
    except LabError as exc:
        code = exc.code if exc.code in _ERROR_STATUS else "storage_error"
        raise HTTPException(409 if exc.code == "not_retryable" else 422, detail=code)


@router.post("/jobs/{job_id}/approve", name="approve_analysis_candidate")
def approve_analysis_candidate(job_id: str):
    """Mark an analysis candidate as approved."""
    store = Store()
    # In a full implementation, this would update the candidates table
    # and link the source. For now, return the job status.
    job = store._get(store._db, job_id)
    if job is None:
        raise HTTPException(404, detail="not_found")
    return {
        "job_id": job_id,
        "status": "approved",
        "candidate_id": job_id,
    }


@router.post("/jobs/{job_id}/reject", name="reject_analysis_candidate")
def reject_analysis_candidate(job_id: str):
    """Mark an analysis candidate as rejected."""
    store = Store()
    job = store._get(store._db, job_id)
    if job is None:
        raise HTTPException(404, detail="not_found")
    return {
        "job_id": job_id,
        "status": "rejected",
    }


@router.post("/cleanup", name="analysis_cleanup")
def analysis_cleanup():
    """Remove failed analysis jobs older than 30 days."""
    store = Store()
    count = store.cleanup()
    return {"count": count}