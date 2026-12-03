import importlib.util
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

MODULE_PATH = Path(__file__).with_name("main.py")
SPEC = importlib.util.spec_from_file_location("smart_healthcare_gateway", MODULE_PATH)
gateway = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = gateway
SPEC.loader.exec_module(gateway)


class FakeChannel:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class FakeResponse:
    status_code = 201

    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


@pytest.fixture
def client():
    return TestClient(gateway.app)


def test_gateway_returns_to_the_existing_interface_and_serves_extra_services(client):
    assert client.get("/health").json()["status"] == "ok"
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "http://127.0.0.1:5000/"
    services = client.get("/services")
    assert "ClairSanté" in services.text
    assert "Rendez-vous" in services.text
    assert "SOAP" not in services.text
    assert services.text.count('class="service-button"') == 10
    assert services.text.count("<dialog") == 10
    assert 'id="prescriptions-form"' in services.text
    assert 'id="appointment-form"' in services.text
    assert 'id="profile-form"' in services.text
    assert 'id="dashboard-results"' in services.text
    assert 'id="telemetry-result"' in services.text
    assert client.get("/static/app.js").status_code == 200


def test_normal_reading_is_forwarded_to_graphql_without_emergency_booking(client, monkeypatch):
    monkeypatch.setattr(gateway.grpc, "insecure_channel", lambda _target: FakeChannel())
    monkeypatch.setattr(
        gateway.telemetry_pb2_grpc, "TelemetryServiceStub",
        lambda _channel: type("Stub", (), {"StreamVitals": lambda *_args, **_kwargs: []})(),
    )
    recorded = []
    monkeypatch.setattr(
        gateway, "update_graphql_reading",
        lambda payload, alert: recorded.append((payload.patient_id, alert)),
    )

    result = client.post(
        "/api/workflow/alert",
        json={"patient_id": "P0001", "heart_rate_bpm": 78, "spo2_percent": 98},
    )
    assert result.status_code == 200
    assert result.json()["status"] == "SURVEILLANCE_NORMALE"
    assert recorded == [("P0001", None)]


def test_critical_alerts_are_all_recorded_before_emergency_booking(client, monkeypatch):
    alerts = [
        gateway.telemetry_pb2.MedicalAlert(
            id="alert-fall", patient_id="P0001", category="CHUTE",
            priority="CRITIQUE", message="Chute détectée",
        ),
        gateway.telemetry_pb2.MedicalAlert(
            id="alert-oxygen", patient_id="P0001", category="DETRESSE_RESPIRATOIRE",
            priority="CRITIQUE", message="Saturation basse",
        ),
    ]
    monkeypatch.setattr(gateway.grpc, "insecure_channel", lambda _target: FakeChannel())
    monkeypatch.setattr(
        gateway.telemetry_pb2_grpc, "TelemetryServiceStub",
        lambda _channel: type("Stub", (), {"StreamVitals": lambda *_args, **_kwargs: alerts})(),
    )
    written = []
    monkeypatch.setattr(
        gateway, "update_graphql_reading",
        lambda payload, alert: written.append(alert.category) or {"category": alert.category},
    )
    monkeypatch.setattr(gateway, "call_soap", lambda *_args: {"droitsOuverts": True})
    monkeypatch.setattr(
        gateway.requests, "get",
        lambda *_args, **_kwargs: FakeResponse([{"time": "08:00"}]),
    )
    monkeypatch.setattr(
        gateway.requests, "post",
        lambda *_args, **_kwargs: FakeResponse({"data": {"patient": {"id": "P0001"}}}),
    )

    result = client.post(
        "/api/workflow/alert",
        json={
            "patient_id": "P0001", "heart_rate_bpm": 145, "spo2_percent": 86,
            "fall_detected": True,
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "ALERTE_URGENTE_TRAITEE"
    assert [alert["id"] for alert in result.json()["alerts"]] == ["alert-fall", "alert-oxygen"]
    assert written == ["CHUTE", "DETRESSE_RESPIRATOIRE"]
    assert result.json()["patient_dashboard"]["id"] == "P0001"
    assert result.json()["prise_en_charge"] == "VALIDEE"


def test_closed_rights_still_book_emergency_but_flag_coverage_to_regularise(client, monkeypatch):
    alert = gateway.telemetry_pb2.MedicalAlert(
        id="alert-fall", patient_id="P0003", category="CHUTE",
        priority="CRITIQUE", message="Chute détectée",
    )
    monkeypatch.setattr(gateway.grpc, "insecure_channel", lambda _target: FakeChannel())
    monkeypatch.setattr(
        gateway.telemetry_pb2_grpc, "TelemetryServiceStub",
        lambda _channel: type("Stub", (), {"StreamVitals": lambda *_args, **_kwargs: [alert]})(),
    )
    monkeypatch.setattr(
        gateway, "update_graphql_reading", lambda payload, a: {"category": a.category}
    )
    monkeypatch.setattr(gateway, "call_soap", lambda *_args: {"droitsOuverts": False})
    monkeypatch.setattr(
        gateway.requests, "get",
        lambda *_args, **_kwargs: FakeResponse([{"time": "08:00"}]),
    )
    monkeypatch.setattr(
        gateway.requests, "post",
        lambda *_args, **_kwargs: FakeResponse({"data": {"patient": {"id": "P0003"}}}),
    )

    result = client.post(
        "/api/workflow/alert",
        json={"patient_id": "P0003", "heart_rate_bpm": 150, "spo2_percent": 95},
    )
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "ALERTE_URGENTE_TRAITEE"
    assert result.json()["prise_en_charge"] == "A_REGULARISER"
    assert result.json()["appointment"] is not None or "appointment" in result.json()


def test_soap_authentication_refusal_is_reported_as_gateway_error(client, monkeypatch):
    class FakeService:
        def verifierDroitsCNAM(self, *_args):
            raise gateway.Fault("Authentification WS-Security requise ou invalide")

    monkeypatch.setattr(gateway, "soap_client", lambda: type("C", (), {"service": FakeService()})())
    result = client.post(
        "/api/soap/verify",
        json={"patient_id": "P0001", "act_code": "C", "date": "2026-12-03"},
    )
    assert result.status_code == 502
    assert "WS-Security" in result.json()["detail"]
