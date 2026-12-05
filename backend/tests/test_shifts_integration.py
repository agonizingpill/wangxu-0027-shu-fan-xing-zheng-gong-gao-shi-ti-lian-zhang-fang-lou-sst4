"""End-to-end behavior of shift quotas, reservations, receipts and revisions."""
import pytest
from psycopg.types.json import Jsonb

from core.db import transaction
from core.errors import DomainError
from domain.editions import append
from domain.shifts import (
    ReceiptInput,
    ReservationInput,
    ScheduleInput,
    ShiftInput,
    close_shift,
    create_shift,
    propose_shift,
    receive,
    shift_detail,
    submit_schedule,
)
from domain.terms import Chapter, Topic

pytestmark = pytest.mark.usefixtures("clean_db")


def file_notice(code, summary, *, mandatory=(), expected_previous=0, actor="operator"):
    with transaction() as conn:
        conn.execute(
            "INSERT INTO notice_files (code,caption,created_by) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            (code, "caption", actor),
        )
        return append(conn, code, _Edition(
            expected_previous=expected_previous,
            summary=summary,
            topics={Topic.PREMISES, Topic.PEDESTRIAN},
            mandatory_chapters=set(mandatory),
        ), actor)


class _Edition:
    def __init__(self, expected_previous, summary, topics, mandatory_chapters):
        self.expected_previous = expected_previous
        self.summary = summary
        self.topics = topics
        self.mandatory_chapters = mandatory_chapters


def add_plan(conn, code, edition, required):
    return conn.execute(
        "INSERT INTO chapter_plans (notice_code,edition,required,neighbors,training_digest,scores) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (code, edition, required, Jsonb([]), "a" * 64, Jsonb({})),
    ).fetchone()


def open_shift(quotas, label="morning shift"):
    with transaction() as conn:
        return create_shift(conn, ShiftInput(label=label, quotas=quotas), "admin")["id"]


def test_proposal_only_targets_missing_chapters_of_current_editions():
    file_notice("SW-NOTICE-01", "x" * 20, mandatory={Chapter.ARCHIVE})
    with transaction() as conn:
        add_plan(conn, "SW-NOTICE-01", 1, ["registry", "operations", "archive"])
        # registry already impressed on this edition: it must not get a slot
        conn.execute(
            "INSERT INTO stamp_impressions (notice_code,edition,chapter,serial,slip_ref,impressed_by) "
            "VALUES ('SW-NOTICE-01',1,'registry','DIE-SW-R','SLIP-R-1','operator')"
        )
    shift_id = open_shift({Chapter.REGISTRY: 5, Chapter.OPERATIONS: 5, Chapter.ARCHIVE: 5})
    with transaction() as conn:
        result = propose_shift(conn, shift_id)
    chapters = sorted(item["chapter"] for item in result["reservations"])
    assert chapters == ["archive", "operations"]
    assert "registry" not in chapters


def test_held_and_received_share_the_same_shift_quota():
    file_notice("SW-NOTICE-01", "x" * 20)
    file_notice("SW-NOTICE-02", "y" * 20)
    with transaction() as conn:
        add_plan(conn, "SW-NOTICE-01", 1, ["registry"])
        add_plan(conn, "SW-NOTICE-02", 1, ["registry"])
    shift_id = open_shift({Chapter.REGISTRY: 1})
    with transaction() as conn:
        result = submit_schedule(conn, shift_id, ScheduleInput(reservations=[
            ReservationInput(notice_code="SW-NOTICE-01", edition=1, chapter=Chapter.REGISTRY),
        ]))
    assert len(result["reserved"]) == 1
    with transaction() as conn:
        result = submit_schedule(conn, shift_id, ScheduleInput(reservations=[
            ReservationInput(notice_code="SW-NOTICE-02", edition=1, chapter=Chapter.REGISTRY),
        ]))
    assert result["reserved"] == []
    assert len(result["rejected"]) == 1
    assert result["rejected"][0]["reason"] == "chapter_quota_exhausted"
    assert result["remaining_quotas"]["registry"] == 0


def test_concurrent_schedule_only_receives_remaining_capacity_with_reasons():
    file_notice("SW-NOTICE-01", "x" * 20)
    with transaction() as conn:
        add_plan(conn, "SW-NOTICE-01", 1, ["registry", "finance"])
    shift_id = open_shift({Chapter.REGISTRY: 1, Chapter.FINANCE: 0})
    with transaction() as conn:
        result = submit_schedule(conn, shift_id, ScheduleInput(reservations=[
            ReservationInput(notice_code="SW-NOTICE-01", edition=1, chapter=Chapter.REGISTRY),
            ReservationInput(notice_code="SW-NOTICE-01", edition=1, chapter=Chapter.FINANCE),
            ReservationInput(notice_code="SW-NOTICE-01", edition=1, chapter=Chapter.REGISTRY),
        ]))
    assert [item["chapter"] for item in result["reserved"]] == ["registry"]
    reasons = {(item["chapter"], item["reason"]) for item in result["rejected"]}
    assert ("finance", "chapter_quota_exhausted") in reasons
    assert ("registry", "slot_already_held") in reasons


def test_revision_releases_unreceived_slots_but_received_keeps_quota():
    file_notice("SW-NOTICE-01", "x" * 20)
    with transaction() as conn:
        add_plan(conn, "SW-NOTICE-01", 1, ["registry", "operations"])
    shift_id = open_shift({Chapter.REGISTRY: 1, Chapter.OPERATIONS: 1})
    with transaction() as conn:
        scheduled = submit_schedule(conn, shift_id, ScheduleInput(reservations=[
            ReservationInput(notice_code="SW-NOTICE-01", edition=1, chapter=Chapter.REGISTRY),
            ReservationInput(notice_code="SW-NOTICE-01", edition=1, chapter=Chapter.OPERATIONS),
        ]))
    registry_reservation = next(
        item for item in scheduled["reserved"] if item["chapter"] == "registry"
    )["id"]
    with transaction() as conn:
        receive(conn, shift_id, registry_reservation,
                ReceiptInput(slip_ref="SLIP-REV-1", serial="DIE-SW-R"), "operator")
    # Revise the draft: the operations hold is released, the registry receipt stays.
    file_notice("SW-NOTICE-01", "z" * 20, expected_previous=1)
    with transaction() as conn:
        detail = shift_detail(conn, shift_id)
        statuses = {item["chapter"]: item["status"] for item in detail["reservations"]}
        assert statuses == {"registry": "received", "operations": "released"}
        # Received slot still consumes the registry quota: no new registry slot possible.
        assert detail["remaining_quotas"] == {"registry": 0, "operations": 1}


def test_receive_requires_current_edition_held_slot_and_custodian():
    file_notice("SW-NOTICE-01", "x" * 20)
    with transaction() as conn:
        add_plan(conn, "SW-NOTICE-01", 1, ["registry"])
    shift_id = open_shift({Chapter.REGISTRY: 1})
    with transaction() as conn:
        scheduled = submit_schedule(conn, shift_id, ScheduleInput(reservations=[
            ReservationInput(notice_code="SW-NOTICE-01", edition=1, chapter=Chapter.REGISTRY),
        ]))
        reservation_id = scheduled["reserved"][0]["id"]
    # Wrong custodian (admin does not hold the registry die).
    with transaction() as conn, pytest.raises(DomainError) as exc:
        receive(conn, shift_id, reservation_id,
                ReceiptInput(slip_ref="SLIP-X-1", serial="DIE-SW-R"), "admin")
    assert exc.value.status == 403
    # Correct custodian receives against the held reservation.
    with transaction() as conn:
        reservation, impression = receive(
            conn, shift_id, reservation_id,
            ReceiptInput(slip_ref="SLIP-OK-1", serial="DIE-SW-R"), "operator",
        )
    assert reservation["status"] == "received"
    assert impression["slip_ref"] == "SLIP-OK-1"
    # A second receive on the same reservation is refused.
    with transaction() as conn, pytest.raises(DomainError) as exc:
        receive(conn, shift_id, reservation_id,
                ReceiptInput(slip_ref="SLIP-OK-2", serial="DIE-SW-R"), "operator")
    assert exc.value.status == 409


def test_receive_after_revision_is_refused_until_new_slot_is_held():
    file_notice("SW-NOTICE-01", "x" * 20)
    with transaction() as conn:
        add_plan(conn, "SW-NOTICE-01", 1, ["operations"])
    shift_id = open_shift({Chapter.OPERATIONS: 1})
    with transaction() as conn:
        scheduled = submit_schedule(conn, shift_id, ScheduleInput(reservations=[
            ReservationInput(notice_code="SW-NOTICE-01", edition=1, chapter=Chapter.OPERATIONS),
        ]))
        reservation_id = scheduled["reserved"][0]["id"]
    file_notice("SW-NOTICE-01", "q" * 20, expected_previous=1)
    with transaction() as conn:
        add_plan(conn, "SW-NOTICE-01", 2, ["operations"])
        with pytest.raises(DomainError) as exc:
            receive(conn, shift_id, reservation_id,
                    ReceiptInput(slip_ref="SLIP-OLD", serial="DIE-SW-O"), "operator")
    assert "released" in exc.value.detail
    with transaction() as conn:
        rescheduled = submit_schedule(conn, shift_id, ScheduleInput(reservations=[
            ReservationInput(notice_code="SW-NOTICE-01", edition=2, chapter=Chapter.OPERATIONS),
        ]))
        new_id = rescheduled["reserved"][0]["id"]
        reservation, _ = receive(
            conn, shift_id, new_id,
            ReceiptInput(slip_ref="SLIP-NEW", serial="DIE-SW-O"), "operator",
        )
    assert reservation["status"] == "received"


def test_closed_shift_rejects_new_schedules_and_receipts():
    file_notice("SW-NOTICE-01", "x" * 20)
    with transaction() as conn:
        add_plan(conn, "SW-NOTICE-01", 1, ["registry"])
    shift_id = open_shift({Chapter.REGISTRY: 1})
    with transaction() as conn:
        close_shift(conn, shift_id)
        with pytest.raises(DomainError) as exc:
            submit_schedule(conn, shift_id, ScheduleInput(reservations=[
                ReservationInput(notice_code="SW-NOTICE-01", edition=1, chapter=Chapter.REGISTRY),
            ]))
    assert exc.value.status == 409


def test_schedule_validates_current_edition_and_required_chapter():
    file_notice("SW-NOTICE-01", "x" * 20)
    with transaction() as conn:
        add_plan(conn, "SW-NOTICE-01", 1, ["registry"])
    shift_id = open_shift({Chapter.REGISTRY: 1, Chapter.FINANCE: 1})
    # An edition that never existed cannot be recorded as a rejection row.
    with transaction() as conn, pytest.raises(DomainError) as exc:
        submit_schedule(conn, shift_id, ScheduleInput(reservations=[
            ReservationInput(notice_code="SW-NOTICE-01", edition=2, chapter=Chapter.REGISTRY),
        ]))
    assert exc.value.status == 404
    with transaction() as conn:
        result = submit_schedule(conn, shift_id, ScheduleInput(reservations=[
            ReservationInput(notice_code="SW-NOTICE-01", edition=1, chapter=Chapter.FINANCE),
        ]))
    reasons = {(item["chapter"], item["reason"]) for item in result["rejected"]}
    assert ("finance", "chapter_not_required") in reasons
    assert result["reserved"] == []


def test_stale_edition_request_is_recorded_with_shortfall_reason():
    file_notice("SW-NOTICE-01", "x" * 20)
    file_notice("SW-NOTICE-01", "w" * 20, expected_previous=1)
    with transaction() as conn:
        add_plan(conn, "SW-NOTICE-01", 1, ["registry"])
        add_plan(conn, "SW-NOTICE-01", 2, ["registry"])
    shift_id = open_shift({Chapter.REGISTRY: 1})
    with transaction() as conn:
        result = submit_schedule(conn, shift_id, ScheduleInput(reservations=[
            ReservationInput(notice_code="SW-NOTICE-01", edition=1, chapter=Chapter.REGISTRY),
        ]))
    assert result["reserved"] == []
    assert result["rejected"][0]["reason"] == "edition_no_longer_current"


def test_shift_detail_lists_every_reservation_and_shortfall_reason():
    file_notice("SW-NOTICE-01", "x" * 20)
    with transaction() as conn:
        add_plan(conn, "SW-NOTICE-01", 1, ["registry", "finance"])
    shift_id = open_shift({Chapter.REGISTRY: 1, Chapter.FINANCE: 0})
    with transaction() as conn:
        submit_schedule(conn, shift_id, ScheduleInput(reservations=[
            ReservationInput(notice_code="SW-NOTICE-01", edition=1, chapter=Chapter.REGISTRY),
            ReservationInput(notice_code="SW-NOTICE-01", edition=1, chapter=Chapter.FINANCE),
        ]))
        detail = shift_detail(conn, shift_id)
    assert {item["chapter"]: item["status"] for item in detail["held"]} == {"registry": "held"}
    rejected = detail["rejected"][0]
    assert rejected["chapter"] == "finance"
    assert rejected["reason"] == "chapter_quota_exhausted"
    assert detail["remaining_quotas"] == {"registry": 0, "finance": 0}
