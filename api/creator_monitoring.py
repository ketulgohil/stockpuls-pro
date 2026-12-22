"""Authenticated, offline creator profile and monitoring routes."""

import json
from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException, Request

from core.auth import verify_api_key
from core.strategy_lab import LabError, Store
from core.strategy_lab import creator

router = APIRouter(
    prefix="/api/creator-monitoring",
    tags=["Creator Monitoring"],
    dependencies=[Depends(verify_api_key)],
)

_ERROR_STATUS = {
    "invalid_username": 422,
    "invalid_status": 422,
    "invalid_interval": 422,
    "invalid_input": 422,
    "invalid_response": 422,
    "not_found": 404,
    "not_empty": 409,
    "not_retryable": 409,
    "unsafe_storage": 503,
    "storage_error": 503,
    "unsupported_schema": 503,
}


def _call(operation, *args, **kwargs):
    try:
        return operation(Store(), *args, **kwargs)
    except LabError as exc:
        code = exc.code if exc.code in _ERROR_STATUS else "storage_error"
        raise HTTPException(_ERROR_STATUS[code], detail=code) from None


async def _json_body(request: Request, limit: int = 16 * 1024) -> dict:
    body = BytesIO()
    async for chunk in request.stream():
        if body.tell() + len(chunk) > limit:
            raise HTTPException(413, detail="too_large")
        body.write(chunk)
    try:
        payload = json.loads(body.getvalue().decode("utf-8"))
    except (ValueError, RecursionError):
        raise HTTPException(422, detail="invalid_input") from None
    if not isinstance(payload, dict):
        raise HTTPException(422, detail="invalid_input")
    return payload


@router.post("/creators", name="create_creator")
def create_creator(payload: dict = Depends(_json_body)):
    username = payload.get("username")
    check_interval = payload.get("check_interval", creator.DEFAULT_CHECK_INTERVAL)
    if not isinstance(username, str):
        raise HTTPException(422, detail="invalid_username")
    return _call(creator.create_profile, username, check_interval=check_interval)


@router.get("/creators", name="list_creators")
def list_creators():
    return _call(creator.list_profiles)


@router.get("/creators/{username}", name="get_creator")
def get_creator(username: str):
    return _call(creator.get_profile, username)


@router.patch("/creators/{username}", name="update_creator")
def update_creator(username: str, payload: dict = Depends(_json_body)):
    allowed = {"status", "check_interval", "restricted_media"}
    if not payload or not set(payload).issubset(allowed):
        raise HTTPException(422, detail="invalid_input")
    return _call(creator.update_profile, username, **payload)


@router.post("/creators/{username}/status", name="creator_status")
def creator_status(username: str):
    return _call(creator.profile_status, username)


@router.post("/creators/{username}/check", name="check_creator")
def check_creator(username: str):
    return _call(creator.check_profile, username)


@router.post("/creators/{username}/retry", name="retry_creator")
def retry_creator(username: str):
    return _call(creator.retry_profile, username)


@router.post("/creators/cleanup", name="cleanup_creators")
def cleanup_creators():
    return {"count": _call(creator.cleanup_profiles)}
