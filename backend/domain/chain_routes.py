"""Expose precedent ingestion and version-bound chapter planning."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.chapter_plans import plan, request_plan
from domain.precedents import PrecedentInput, add_precedent

router = APIRouter(tags=["Chapter routing"])


@router.post("/precedents", status_code=201)
def precedent(body: PrecedentInput, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return add_precedent(conn, body)


@router.post("/notices/{code}/editions/{edition}/plans", status_code=202)
def start(code: str, edition: int, _actor=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return {"job": request_plan(conn, code, edition)}


@router.get("/notices/{code}/editions/{edition}/plans/{plan_id}")
def details(code: str, edition: int, plan_id: int, _actor=Depends(allow())):
    with transaction() as conn:
        return plan(conn, code, edition, plan_id)
