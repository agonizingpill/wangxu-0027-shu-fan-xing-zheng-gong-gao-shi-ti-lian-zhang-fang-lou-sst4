"""Expose shift quotas, reservation proposals, scheduling and receipt read-back."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.shifts import (
    ReceiptInput,
    ScheduleInput,
    ShiftInput,
    close_shift,
    create_shift,
    propose_shift,
    receive,
    shift_detail,
    submit_schedule,
)

router = APIRouter(tags=["Stamp shifts"])


@router.post("/shifts", status_code=201)
def open_shift(body: ShiftInput, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return create_shift(conn, body, actor["username"])


@router.get("/shifts/{shift_id}")
def read_shift(shift_id: int, _actor=Depends(allow())):
    with transaction() as conn:
        return shift_detail(conn, shift_id)


@router.post("/shifts/{shift_id}/close")
def end_shift(shift_id: int, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return close_shift(conn, shift_id)


@router.post("/shifts/{shift_id}/proposal")
def proposal(shift_id: int, _actor=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return propose_shift(conn, shift_id)


@router.post("/shifts/{shift_id}/reservations", status_code=201)
def schedule(shift_id: int, body: ScheduleInput, _actor=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return submit_schedule(conn, shift_id, body)


@router.post("/shifts/{shift_id}/reservations/{reservation_id}/receive", status_code=201)
def receive_reservation(
    shift_id: int, reservation_id: int, body: ReceiptInput, actor=Depends(allow("operator", "admin")),
):
    with transaction() as conn:
        reservation, impression = receive(conn, shift_id, reservation_id, body, actor["username"])
        return {"reservation": reservation, "impression": impression}
