"""Expose drafting and an inspectable current edition without copying old stamps."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.editions import EditionInput, NoticeInput, append, current_edition, exact_edition, file_notice, notice

router = APIRouter(tags=["Notice editions"])


@router.post("/notices", status_code=201)
def create(body: NoticeInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return file_notice(conn, body, actor["username"])


@router.post("/notices/{code}/editions", status_code=201)
def revision(code: str, body: EditionInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return append(conn, code, body, actor["username"])


@router.get("/notices/{code}")
def dossier(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return {**notice(conn, code), "current_edition": current_edition(conn, code)}


@router.get("/notices/{code}/editions/{edition}")
def read_edition(code: str, edition: int, _actor=Depends(allow())):
    with transaction() as conn:
        return exact_edition(conn, code, edition)
