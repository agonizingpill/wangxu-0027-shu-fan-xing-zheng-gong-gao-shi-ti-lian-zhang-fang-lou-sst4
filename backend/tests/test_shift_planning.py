"""Unit tests for the quota-aware greedy shift proposal."""
from datetime import datetime, timedelta, timezone

from domain.shift_planning import QUOTA_EXHAUSTED, NoticeDemand, propose

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def demand(code, missing, age_minutes=0):
    return NoticeDemand(
        notice_code=code,
        edition=1,
        missing=list(missing),
        created_at=NOW - timedelta(minutes=age_minutes),
    )


def test_all_drafts_complete_when_quota_covers_every_gap():
    result = propose(
        {"registry": 2, "operations": 2},
        [demand("SW-NOTICE-01", ["registry", "operations"]),
         demand("SW-NOTICE-02", ["registry", "operations"], age_minutes=30)],
    )
    assert result["shortfalls"] == []
    assert len(result["reservations"]) == 4
    assert result["remaining_quotas"] == {"registry": 0, "operations": 0}


def test_longest_waiting_draft_gets_the_last_chapter_slot():
    result = propose(
        {"registry": 1},
        [demand("SW-NOTICE-NEW", ["registry"]),
         demand("SW-NOTICE-OLD", ["registry"], age_minutes=90)],
    )
    reserved = result["reservations"]
    assert len(reserved) == 1
    assert reserved[0]["notice_code"] == "SW-NOTICE-OLD"
    assert result["shortfalls"] == [{
        "notice_code": "SW-NOTICE-NEW", "edition": 1,
        "chapter": "registry", "reason": QUOTA_EXHAUSTED,
    }]


def test_draft_missing_fewer_chapters_ranks_first_at_same_age():
    result = propose(
        {"registry": 1, "operations": 1},
        [demand("SW-NOTICE-MANY", ["registry", "operations"]),
         demand("SW-NOTICE-ONE", ["registry"])],
    )
    assert [item["notice_code"] for item in result["reservations"]] == [
        "SW-NOTICE-ONE", "SW-NOTICE-MANY",
    ]


def test_completable_flag_only_set_when_whole_gap_fits():
    demands = [
        demand("SW-NOTICE-01", ["registry", "operations"]),
        demand("SW-NOTICE-02", ["registry"], age_minutes=20),
    ]
    result = propose({"registry": 2, "operations": 0}, demands)
    by_code = {item.notice_code: item for item in demands}
    assert by_code["SW-NOTICE-02"].completable is True
    assert by_code["SW-NOTICE-01"].completable is False
    assert by_code["SW-NOTICE-01"].waiting == ["operations"]
    assert result["remaining_quotas"]["operations"] == 0


def test_partial_draft_still_collects_chapters_that_have_capacity():
    result = propose(
        {"registry": 1, "operations": 0, "archive": 1},
        [demand("SW-NOTICE-01", ["registry", "operations", "archive"])],
    )
    chapters = sorted(item["chapter"] for item in result["reservations"])
    assert chapters == ["archive", "registry"]
    assert result["shortfalls"] == [{
        "notice_code": "SW-NOTICE-01", "edition": 1,
        "chapter": "operations", "reason": QUOTA_EXHAUSTED,
    }]


def test_chapter_absent_from_quotas_is_treated_as_zero():
    result = propose({"registry": 1}, [demand("SW-NOTICE-01", ["finance"])])
    assert result["reservations"] == []
    assert result["shortfalls"][0]["reason"] == QUOTA_EXHAUSTED
    assert result["remaining_quotas"] == {"registry": 1}
