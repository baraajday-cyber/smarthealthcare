import importlib.util
import sys
from pathlib import Path

from fastapi.testclient import TestClient

MODULE_PATH = Path(__file__).with_name("main.py")
SPEC = importlib.util.spec_from_file_location("dashboard_graphql_main", MODULE_PATH)
dashboard = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = dashboard
SPEC.loader.exec_module(dashboard)


def test_patient_query_returns_consolidated_health_record():
    client = TestClient(dashboard.app)
    response = client.post(
        "/graphql",
        json={"query": "{ patient(patientId: \"P0001\") { id name latestVitals { heartRate spo2 } recentAlerts { priority } currentTreatment { name } careHistory { event } } }"},
    )
    assert response.status_code == 200
    patient = response.json()["data"]["patient"]
    assert patient["id"] == "P0001"
    assert patient["latestVitals"]["spo2"] == 96
    assert patient["recentAlerts"][0]["priority"] == "MOYENNE"
    assert patient["currentTreatment"]["name"] == "Amlodipine"


def test_filters_and_record_reading_mutation():
    client = TestClient(dashboard.app)
    filtered = client.post(
        "/graphql",
        json={"query": "{ patients(department: \"Cardiologie\", riskLevel: \"ÉLEVÉ\") { id } }"},
    )
    assert [item["id"] for item in filtered.json()["data"]["patients"]] == ["P0001"]

    mutation = client.post(
        "/graphql",
        json={
            "query": "mutation { recordReading(patientId: \"P0003\", heartRate: 140, spo2: 87, alertCategory: \"DETRESSE\", priority: \"CRITIQUE\") { category priority } }"
        },
    )
    assert mutation.status_code == 200
    assert mutation.json()["data"]["recordReading"]["priority"] == "CRITIQUE"
    patient = client.post(
        "/graphql", json={"query": "{ patient(patientId: \"P0003\") { latestVitals { heartRate spo2 recordedAt } recentAlerts { category } } }"}
    ).json()["data"]["patient"]
    assert patient["latestVitals"]["heartRate"] == 140
    assert patient["latestVitals"]["spo2"] == 87
    assert patient["recentAlerts"][0]["category"] == "DETRESSE"
