"""Publish a read-only simulated dispatch receipt after custodian review."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.dispatch import DispatchInput, read_dispatch, seal

router = APIRouter(tags=["Rehearsal envelopes"])


@router.post("/notices/{code}/rehearsal", status_code=201)
def rehearse(code: str, body: DispatchInput, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return seal(conn, code, body, actor["username"])


@router.get("/notices/{code}/rehearsal")
def envelope(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return read_dispatch(conn, code)
