from datetime import date, timedelta
import importlib.util
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

MODULE_PATH = Path(__file__).with_name("main.py")
SPEC = importlib.util.spec_from_file_location("portal_rest_main", MODULE_PATH)
rest = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = rest
SPEC.loader.exec_module(rest)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(rest, "DB_PATH", tmp_path / "portal-test.db")
    with TestClient(rest.app) as test_client:
        yield test_client


def test_patient_profile_crud_and_prescriptions(client):
    profile = client.get("/api/v1/patients/P0001")
    assert profile.status_code == 200
    assert profile.json()["name"] == "Amira Ben Salah"

    updated = client.put(
        "/api/v1/patients/P0001",
        json={
            "name": "Amira Updated", "birth_date": "1985-04-12",
            "email": "updated@example.test", "phone": "20000001", "address": "Tunis",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Amira Updated"
    assert client.get("/api/v1/patients/P0001/prescriptions").json()[0]["medication"] == "Amlodipine"

    created = client.post(
        "/api/v1/patients",
        json={"name": "Patient Test", "birth_date": "2000-01-01"},
    )
    assert created.status_code == 201
    assert client.delete(f"/api/v1/patients/{created.json()['id']}").status_code == 204


def test_appointment_crud_and_slot_conflict(client):
    appointment_day = (date.today() + timedelta(days=1)).isoformat()
    slots = client.get(
        "/api/v1/slots",
        params={"appointment_date": appointment_day, "doctor": "Dr. Test"},
    ).json()
    assert slots
    payload = {
        "patient_id": "P0001", "doctor": "Dr. Test",
        "appointment_date": appointment_day, "appointment_time": slots[0]["time"],
        "reason": "Consultation",
    }
    created = client.post("/api/v1/appointments", json=payload)
    assert created.status_code == 201
    appointment_id = created.json()["id"]
    assert client.post("/api/v1/appointments", json=payload).status_code == 409
    assert len(client.get("/api/v1/appointments", params={"patient_id": "P0001"}).json()) == 1
    assert client.get(f"/api/v1/appointments/{appointment_id}").status_code == 200

    payload["status"] = "ANNULÉE"
    assert client.put(f"/api/v1/appointments/{appointment_id}", json=payload).status_code == 200
    assert any(slot["time"] == payload["appointment_time"] for slot in client.get(
        "/api/v1/slots",
        params={"appointment_date": appointment_day, "doctor": "Dr. Test"},
    ).json())
    payload["status"] = "CONFIRMÉE"
    rebooked = client.post("/api/v1/appointments", json=payload)
    assert rebooked.status_code == 201
    assert client.delete(f"/api/v1/appointments/{appointment_id}").status_code == 204
    assert client.get(f"/api/v1/appointments/{appointment_id}").status_code == 404


def test_invalid_profile_and_unknown_patient_are_reported(client):
    assert client.get("/api/v1/patients/UNKNOWN").status_code == 404
    response = client.post("/api/v1/patients", json={"name": "x", "birth_date": "bad-date"})
    assert response.status_code == 422
