"""HTTP-level checks for the shift API surface, including role enforcement."""
import pytest
from fastapi.testclient import TestClient

from main import app

pytestmark = pytest.mark.usefixtures("clean_db")
client = TestClient(app)


def token(username, password):
    response = client.post("/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth(username, password):
    return {"Authorization": f"Bearer {token(username, password)}"}


def make_edition(code, summary, headers):
    response = client.post("/notices", json={"code": code, "caption": "caption text"}, headers=headers)
    assert response.status_code == 201, response.text
    response = client.post(
        f"/notices/{code}/editions",
        json={"expected_previous": 0, "summary": summary, "topics": ["premises", "pedestrian"],
              "mandatory_chapters": ["archive"]},
        headers=headers,
    )
    assert response.status_code == 201, response.text


def make_plan(code, edition, required):
    response = client.post(f"/notices/{code}/editions/{edition}/plans", headers=auth("admin", "admin-pw"))
    # The inference job may fail on the small seeded neighbor set; plans for the
    # shift tests are inserted directly through the database instead.
    assert response.status_code == 202
    from core.db import transaction
    from psycopg.types.json import Jsonb
    with transaction() as conn:
        conn.execute(
            "INSERT INTO chapter_plans (notice_code,edition,required,neighbors,training_digest,scores) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (code, edition, required, Jsonb([]), "a" * 64, Jsonb({})),
        )


def test_shift_lifecycle_over_http():
    operator = auth("operator", "op-pw")
    admin = auth("admin", "admin-pw")
    make_edition("SW-NOTICE-09", "s" * 20, operator)
    make_plan("SW-NOTICE-09", 1, ["registry", "operations", "archive"])

    # Viewer cannot open a shift.
    response = client.post("/shifts", json={"label": "morning", "quotas": {"registry": 2}},
                           headers=auth("viewer", "view-pw"))
    assert response.status_code == 403

    response = client.post("/shifts", json={"label": "morning shift", "quotas": {
        "registry": 2, "operations": 1, "archive": 1,
    }}, headers=admin)
    assert response.status_code == 201, response.text
    shift_id = response.json()["id"]

    # Proposal skips nothing yet missing... it proposes all three gaps.
    response = client.post(f"/shifts/{shift_id}/proposal", headers=operator)
    assert response.status_code == 200
    proposed = sorted(item["chapter"] for item in response.json()["reservations"])
    assert proposed == ["archive", "operations", "registry"]

    # Operator schedules only the registry and archive slots directly.
    response = client.post(f"/shifts/{shift_id}/reservations", json={"reservations": [
        {"notice_code": "SW-NOTICE-09", "edition": 1, "chapter": "registry"},
        {"notice_code": "SW-NOTICE-09", "edition": 1, "chapter": "archive"},
    ]}, headers=operator)
    assert response.status_code == 201, response.text
    body = response.json()
    assert len(body["reserved"]) == 2
    registry_id = next(item["id"] for item in body["reserved"] if item["chapter"] == "registry")

    # Unauthenticated requests are rejected.
    response = client.get(f"/shifts/{shift_id}")
    assert response.status_code == 401

    # Wrong custodian cannot receive; the registry die belongs to the operator.
    response = client.post(
        f"/shifts/{shift_id}/reservations/{registry_id}/receive",
        json={"slip_ref": "SLIP-HTTP-1", "serial": "DIE-SW-R"}, headers=admin,
    )
    assert response.status_code == 403

    response = client.post(
        f"/shifts/{shift_id}/reservations/{registry_id}/receive",
        json={"slip_ref": "SLIP-HTTP-1", "serial": "DIE-SW-R"}, headers=operator,
    )
    assert response.status_code == 201, response.text
    assert response.json()["reservation"]["status"] == "received"

    # Shift read-back carries reservations grouped by state and remaining quota.
    response = client.get(f"/shifts/{shift_id}", headers=admin)
    assert response.status_code == 200
    detail = response.json()
    assert len(detail["received"]) == 1
    assert len(detail["held"]) == 1
    assert detail["remaining_quotas"]["registry"] == 1

    # Closing blocks further scheduling.
    response = client.post(f"/shifts/{shift_id}/close", headers=admin)
    assert response.status_code == 200
    response = client.post(f"/shifts/{shift_id}/reservations", json={"reservations": [
        {"notice_code": "SW-NOTICE-09", "edition": 1, "chapter": "operations"},
    ]}, headers=operator)
    assert response.status_code == 409


def test_revision_frees_held_slots_seen_through_http():
    operator = auth("operator", "op-pw")
    admin = auth("admin", "admin-pw")
    make_edition("SW-NOTICE-10", "t" * 20, operator)
    make_plan("SW-NOTICE-10", 1, ["registry", "operations"])
    response = client.post("/shifts", json={"label": "second shift", "quotas": {"registry": 1, "operations": 1}},
                           headers=admin)
    shift_id = response.json()["id"]
    response = client.post(f"/shifts/{shift_id}/reservations", json={"reservations": [
        {"notice_code": "SW-NOTICE-10", "edition": 1, "chapter": "registry"},
        {"notice_code": "SW-NOTICE-10", "edition": 1, "chapter": "operations"},
    ]}, headers=operator)
    assert response.status_code == 201

    response = client.post(
        "/notices/SW-NOTICE-10/editions",
        json={"expected_previous": 1, "summary": "u" * 20, "topics": ["premises"],
              "mandatory_chapters": []},
        headers=operator,
    )
    assert response.status_code == 201, response.text

    response = client.get(f"/shifts/{shift_id}", headers=admin)
    detail = response.json()
    assert len(detail["released"]) == 2
    assert detail["remaining_quotas"] == {"registry": 1, "operations": 1}
