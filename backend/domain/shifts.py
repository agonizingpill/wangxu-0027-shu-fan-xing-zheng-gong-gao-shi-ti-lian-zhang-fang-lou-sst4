"""Shift quota management, chapter reservations and reservation-bound receipts.

A shift owns one quota per chapter. Held reservations and received impressions
draw from the same quota, so a received chapter keeps consuming shift capacity
even after the draft is revised. Reservations only ever cover chapters that the
notice's current edition is still missing; revising an edition releases the
draft's un-received reservations while received ones remain on the shift.
"""
from typing import Annotated

from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StringConstraints

from core.errors import DomainError
from domain import shift_planning
from domain.shift_planning import (
    ALREADY_HELD,
    ALREADY_RECEIVED,
    NOT_CURRENT,
    NOT_REQUIRED,
    QUOTA_EXHAUSTED,
)
from domain.terms import Chapter, Reference


class ShiftInput(BaseModel):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=60)]
    quotas: dict[Chapter, int] = Field(min_length=1)


class ReservationInput(BaseModel):
    notice_code: Reference
    edition: int = Field(gt=0)
    chapter: Chapter


class ScheduleInput(BaseModel):
    reservations: list[ReservationInput] = Field(min_length=1)


class ReceiptInput(BaseModel):
    slip_ref: Reference
    serial: Reference


def validate_quotas(raw) -> dict[str, int]:
    quotas = {chapter.value: count for chapter, count in raw.items()}
    if any(not isinstance(count, int) or count < 0 for count in quotas.values()):
        raise DomainError(422, "Shift chapter quotas must be non-negative integers")
    if not any(count > 0 for count in quotas.values()):
        raise DomainError(422, "A shift needs at least one positive chapter quota")
    return quotas


def create_shift(conn, body, actor):
    return conn.execute(
        "INSERT INTO stamp_shifts (label,quotas,created_by) VALUES (%s,%s,%s) RETURNING *",
        (body.label, Jsonb(validate_quotas(body.quotas)), actor),
    ).fetchone()


def shift(conn, shift_id, *, lock=False):
    sql = "SELECT * FROM stamp_shifts WHERE id=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (shift_id,)).fetchone()
    if row is None:
        raise DomainError(404, "Stamp shift not found")
    return row


def ensure_open(row):
    if row["status"] != "open":
        raise DomainError(409, "This shift is closed and no longer accepts reservations")


def usage(conn, shift_id):
    """Quotas consumed by open reservations and by receipts booked on the shift."""
    rows = conn.execute(
        "SELECT chapter, count(*) AS taken FROM shift_reservations "
        "WHERE shift_id=%s AND status IN ('held','received') GROUP BY chapter",
        (shift_id,),
    ).fetchall()
    return {row["chapter"]: row["taken"] for row in rows}


def close_shift(conn, shift_id):
    row = shift(conn, shift_id, lock=True)
    ensure_open(row)
    return conn.execute(
        "UPDATE stamp_shifts SET status='closed', closed_at=now() WHERE id=%s RETURNING *",
        (shift_id,),
    ).fetchone()


def _latest_plan(conn, code, edition):
    return conn.execute(
        "SELECT required FROM chapter_plans WHERE notice_code=%s AND edition=%s ORDER BY id DESC LIMIT 1",
        (code, edition),
    ).fetchone()


def _held_chapters(conn, code, edition):
    rows = conn.execute(
        "SELECT chapter FROM shift_reservations "
        "WHERE notice_code=%s AND edition=%s AND status='held'",
        (code, edition),
    ).fetchall()
    return {row["chapter"] for row in rows}


def _impressed_chapters(conn, code, edition):
    rows = conn.execute(
        "SELECT chapter FROM stamp_impressions WHERE notice_code=%s AND edition=%s",
        (code, edition),
    ).fetchall()
    return {row["chapter"] for row in rows}


def build_demands(conn):
    """One demand per notice whose current edition has a plan and open gaps."""
    rows = conn.execute(
        "SELECT f.code, e.edition, e.created_at, p.required "
        "FROM notice_files f "
        "JOIN notice_editions e ON e.notice_code=f.code "
        "JOIN LATERAL ( "
        "  SELECT required FROM chapter_plans cp "
        "  WHERE cp.notice_code=f.code AND cp.edition=e.edition "
        "  ORDER BY cp.id DESC LIMIT 1 "
        ") p ON true "
        "WHERE e.edition = (SELECT max(edition) FROM notice_editions WHERE notice_code=f.code) "
        "ORDER BY e.created_at, f.code",
    ).fetchall()
    demands = []
    for row in rows:
        covered = _held_chapters(conn, row["code"], row["edition"]) | _impressed_chapters(
            conn, row["code"], row["edition"],
        )
        missing = sorted(set(row["required"]) - covered)
        if missing:
            demands.append(shift_planning.NoticeDemand(
                notice_code=row["code"],
                edition=row["edition"],
                missing=missing,
                created_at=row["created_at"],
            ))
    return demands


def propose_shift(conn, shift_id):
    row = shift(conn, shift_id, lock=True)
    ensure_open(row)
    return shift_planning.propose(row["quotas"], build_demands(conn))


def _validate_request(conn, item):
    code, edition, chapter = item.notice_code, item.edition, item.chapter.value
    edition_row = conn.execute(
        "SELECT max(edition) AS latest FROM notice_editions WHERE notice_code=%s",
        (code,),
    ).fetchone()
    if edition_row["latest"] is None:
        raise DomainError(404, "Notice dossier has no editions")
    if edition > edition_row["latest"]:
        raise DomainError(404, "Notice edition not found")
    if edition != edition_row["latest"]:
        return code, edition, chapter, NOT_CURRENT
    plan = _latest_plan(conn, code, edition)
    if plan is None or chapter not in plan["required"]:
        return code, edition, chapter, NOT_REQUIRED
    if chapter in _impressed_chapters(conn, code, edition):
        return code, edition, chapter, ALREADY_RECEIVED
    if chapter in _held_chapters(conn, code, edition):
        return code, edition, chapter, ALREADY_HELD
    return code, edition, chapter, None


def _record_rejected(conn, shift_id, code, edition, chapter, reason):
    return conn.execute(
        "INSERT INTO shift_reservations (shift_id,notice_code,edition,chapter,status,reason) "
        "VALUES (%s,%s,%s,%s,'rejected',%s) RETURNING *",
        (shift_id, code, edition, chapter, reason),
    ).fetchone()


def submit_schedule(conn, shift_id, body):
    """Book requests against remaining per-chapter capacity; record every miss."""
    row = shift(conn, shift_id, lock=True)
    ensure_open(row)
    quotas = dict(row["quotas"])
    taken = usage(conn, shift_id)
    held, rejected = [], []
    for item in body.reservations:
        code, edition, chapter, reason = _validate_request(conn, item)
        if reason is None and taken.get(chapter, 0) >= quotas.get(chapter, 0):
            reason = QUOTA_EXHAUSTED
        if reason is not None:
            rejected.append(_record_rejected(conn, shift_id, code, edition, chapter, reason))
            continue
        taken[chapter] = taken.get(chapter, 0) + 1
        held.append(conn.execute(
            "INSERT INTO shift_reservations (shift_id,notice_code,edition,chapter,status) "
            "VALUES (%s,%s,%s,%s,'held') RETURNING *",
            (shift_id, code, edition, chapter),
        ).fetchone())
    return {"shift_id": shift_id, "reserved": held, "rejected": rejected,
            "remaining_quotas": {c: quotas.get(c, 0) - taken.get(c, 0) for c in quotas}}


def release_for_new_edition(conn, code):
    """Release held slots of a draft that gets revised; receipts keep quota."""
    return conn.execute(
        "UPDATE shift_reservations SET status='released' "
        "WHERE notice_code=%s AND status='held' RETURNING *",
        (code,),
    ).fetchall()


def _held_reservation(conn, reservation_id, shift_id):
    row = conn.execute(
        "SELECT * FROM shift_reservations WHERE id=%s AND shift_id=%s FOR UPDATE",
        (reservation_id, shift_id),
    ).fetchone()
    if row is None:
        raise DomainError(404, "Shift reservation not found")
    if row["status"] == "rejected":
        raise DomainError(409, f"Reservation did not hold a slot: {row['reason']}")
    if row["status"] == "released":
        raise DomainError(409, "Reservation was released when the draft was revised")
    if row["status"] == "received":
        raise DomainError(409, "Reservation has already been received")
    return row


def receive(conn, shift_id, reservation_id, body, actor):
    """Confirm the physical impression behind a held reservation."""
    shift_row = shift(conn, shift_id, lock=True)
    ensure_open(shift_row)
    reservation = _held_reservation(conn, reservation_id, shift_id)
    code, edition, chapter = reservation["notice_code"], reservation["edition"], reservation["chapter"]
    current = conn.execute(
        "SELECT edition FROM notice_editions WHERE notice_code=%s ORDER BY edition DESC LIMIT 1",
        (code,),
    ).fetchone()
    if current is None or current["edition"] != edition:
        raise DomainError(409, "A newer edition exists; revise reservations against the current draft")
    die_row = conn.execute("SELECT * FROM stamp_dies WHERE serial=%s FOR UPDATE", (body.serial,)).fetchone()
    if die_row is None:
        raise DomainError(404, "Physical stamp die not registered")
    if die_row["retired_at"] or die_row["chapter"] != chapter:
        raise DomainError(409, "The physical stamp serial is retired or belongs to another chapter")
    if die_row["custodian"] != actor:
        raise DomainError(403, "Only the assigned physical stamp custodian may confirm this impression")
    impression = conn.execute(
        "INSERT INTO stamp_impressions (notice_code,edition,chapter,serial,slip_ref,impressed_by) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (code, edition, chapter, body.serial, body.slip_ref, actor),
    ).fetchone()
    return conn.execute(
        "UPDATE shift_reservations SET status='received', slip_ref=%s, serial=%s, "
        "received_by=%s, received_at=now() WHERE id=%s RETURNING *",
        (body.slip_ref, body.serial, actor, reservation_id),
    ).fetchone(), impression


def shift_detail(conn, shift_id):
    row = shift(conn, shift_id)
    reservations = conn.execute(
        "SELECT * FROM shift_reservations WHERE shift_id=%s ORDER BY id",
        (shift_id,),
    ).fetchall()
    taken = usage(conn, shift_id)
    quotas = dict(row["quotas"])
    return {
        **row,
        "remaining_quotas": {chapter: quotas.get(chapter, 0) - taken.get(chapter, 0) for chapter in quotas},
        "reservations": reservations,
        "held": [item for item in reservations if item["status"] == "held"],
        "received": [item for item in reservations if item["status"] == "received"],
        "rejected": [item for item in reservations if item["status"] == "rejected"],
        "released": [item for item in reservations if item["status"] == "released"],
    }
