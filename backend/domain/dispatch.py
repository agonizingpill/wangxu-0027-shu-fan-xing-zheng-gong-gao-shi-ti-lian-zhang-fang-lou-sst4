"""Seal a rehearsal envelope only after verifying every chapter impression."""
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.chapter_plans import plan
from domain.editions import working_edition
from domain.terms import Reference


class DispatchInput(BaseModel):
    edition: int = Field(gt=0)
    plan_id: int = Field(gt=0)
    envelope_ref: Reference


def read_dispatch(conn, code):
    row = conn.execute("SELECT * FROM rehearsal_dispatches WHERE notice_code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Rehearsal envelope has not been attested")
    return {**row, "simulation": True}


def seal(conn, code, body, actor):
    edition = working_edition(conn, code, body.edition)
    if edition["filed_by"] == actor:
        raise DomainError(409, "Edition drafter and dispatch attestor must be separate")
    selected = plan(conn, code, body.edition, body.plan_id)
    current_plan = conn.execute(
        "SELECT max(id) AS id FROM chapter_plans WHERE notice_code=%s AND edition=%s", (code, body.edition),
    ).fetchone()
    if current_plan["id"] != selected["id"]:
        raise DomainError(409, "A newer chapter plan exists for this edition")
    impressions = conn.execute(
        "SELECT chapter,serial,slip_ref,impressed_by FROM stamp_impressions WHERE notice_code=%s AND edition=%s ORDER BY chapter",
        (code, body.edition),
    ).fetchall()
    found = {item["chapter"] for item in impressions}
    missing = sorted(set(selected["required"]) - found)
    if missing:
        raise DomainError(409, "Required chapter impressions missing: " + ", ".join(missing))
    conn.execute(
        "INSERT INTO rehearsal_dispatches (notice_code,edition,plan_id,envelope_ref,stamp_manifest,attested_by) "
        "VALUES (%s,%s,%s,%s,%s,%s)",
        (code, body.edition, body.plan_id, body.envelope_ref, Jsonb(impressions), actor),
    )
    return read_dispatch(conn, code)
