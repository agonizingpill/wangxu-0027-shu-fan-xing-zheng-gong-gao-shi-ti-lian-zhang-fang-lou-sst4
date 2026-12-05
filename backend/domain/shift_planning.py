"""Greedy shift planning: fill current-edition gaps with the shift's free quota.

A proposal never reserves a chapter that a notice edition already holds (an open
reservation or a received impression). Notices are served oldest first so
long-waiting drafts reclaim chapters early; among drafts created together the
one missing fewer chapters goes first because it is closer to being collected.
Within that fairness order a draft whose whole gap still fits the remaining
quota is marked ``completable`` and served completely; otherwise only the
chapters that still have capacity are reserved and every other gap is returned
with an explicit shortfall reason.
"""
from dataclasses import dataclass, field

# Rejection reasons stored on shift_reservations.reason and echoed by the API.
QUOTA_EXHAUSTED = "chapter_quota_exhausted"
ALREADY_HELD = "slot_already_held"
ALREADY_RECEIVED = "chapter_already_received"
NOT_CURRENT = "edition_no_longer_current"
NOT_REQUIRED = "chapter_not_required"


@dataclass
class NoticeDemand:
    """The chapters a notice's current edition still needs during a shift."""

    notice_code: str
    edition: int
    missing: list[str]
    created_at: object  # timezone-aware datetime of the current edition
    completable: bool = False
    reserved: list = field(default_factory=list)
    waiting: list = field(default_factory=list)


def rank_demands(demands):
    """Oldest drafts first, then drafts missing fewer chapters."""

    def key(demand):
        return (
            demand.created_at,
            len(demand.missing),
            demand.notice_code,
        )

    return sorted(demands, key=key)


def propose(quotas, demands):
    """Return reserved slots and per-notice shortfalls for one shift.

    ``quotas`` maps chapter -> total slots for the shift. ``demands`` is a list
    of :class:`NoticeDemand` built by the caller from current editions, existing
    reservations and recorded impressions.
    """
    remaining = dict(quotas)
    reservations = []
    shortfalls = []
    for demand in rank_demands(demands):
        needed = {}
        for chapter in demand.missing:
            needed[chapter] = needed.get(chapter, 0) + 1
        demand.completable = all(
            remaining.get(chapter, 0) >= count for chapter, count in needed.items()
        )
        for chapter in demand.missing:
            if remaining.get(chapter, 0) > 0:
                remaining[chapter] -= 1
                demand.reserved.append(chapter)
                reservations.append({
                    "notice_code": demand.notice_code,
                    "edition": demand.edition,
                    "chapter": chapter,
                })
            else:
                demand.waiting.append(chapter)
                shortfalls.append({
                    "notice_code": demand.notice_code,
                    "edition": demand.edition,
                    "chapter": chapter,
                    "reason": QUOTA_EXHAUSTED,
                })
    return {
        "reservations": reservations,
        "shortfalls": shortfalls,
        "remaining_quotas": remaining,
    }
