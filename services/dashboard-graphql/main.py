from __future__ import annotations

from datetime import datetime, timezone
from threading import RLock
from typing import Optional
from uuid import uuid4

import strawberry
from fastapi import FastAPI
from strawberry.fastapi import GraphQLRouter

_lock = RLock()
_patients: dict[str, dict] = {
    "P0001": {
        "id": "P0001", "name": "Amira Ben Salah", "department": "Cardiologie",
        "pathology": "Hypertension", "risk_level": "ÉLEVÉ",
        "vitals": {"heart_rate": 88, "spo2": 96, "recorded_at": "2025-02-20T09:30:00Z"},
        "alerts": [{"id": "A-001", "category": "Tension élevée", "priority": "MOYENNE",
                    "message": "Surveillance renforcée", "created_at": "2025-02-20T09:30:00Z"}],
        "treatment": {"name": "Amlodipine", "instructions": "5 mg, une fois par jour"},
        "history": [{"date": "2025-02-20", "event": "Contrôle cardiologique"},
                    {"date": "2025-01-10", "event": "Consultation de suivi"}],
    },
    "P0002": {
        "id": "P0002", "name": "Karim Trabelsi", "department": "Endocrinologie",
        "pathology": "Diabète type 2", "risk_level": "MOYEN",
        "vitals": {"heart_rate": 76, "spo2": 98, "recorded_at": "2025-02-21T11:00:00Z"},
        "alerts": [], "treatment": {"name": "Metformine", "instructions": "500 mg, deux fois par jour"},
        "history": [{"date": "2025-02-02", "event": "Bilan glycémique"}],
    },
    "P0003": {
        "id": "P0003", "name": "Sana Gharbi", "department": "Médecine générale",
        "pathology": "Carence en vitamine D", "risk_level": "FAIBLE",
        "vitals": {"heart_rate": 72, "spo2": 99, "recorded_at": "2025-02-22T08:15:00Z"},
        "alerts": [], "treatment": {"name": "Vitamine D", "instructions": "1000 UI par jour"},
        "history": [{"date": "2025-02-15", "event": "Consultation de routine"}],
    },
    "P0004": {
        "id": "P0004", "name": "Youssef Mansouri", "department": "Pneumologie",
        "pathology": "Asthme", "risk_level": "MOYEN",
        "vitals": {"heart_rate": 81, "spo2": 94, "recorded_at": "2025-02-19T13:45:00Z"},
        "alerts": [{"id": "A-004", "category": "Saturation basse", "priority": "MOYENNE",
                    "message": "Contrôle recommandé", "created_at": "2025-02-19T13:45:00Z"}],
        "treatment": {"name": "Salbutamol", "instructions": "Selon prescription"},
        "history": [{"date": "2025-02-19", "event": "Suivi respiratoire"}],
    },
}


@strawberry.type
class VitalSnapshot:
    heart_rate: int
    spo2: int
    recorded_at: str


@strawberry.type
class AlertRecord:
    id: str
    category: str
    priority: str
    message: str
    created_at: str


@strawberry.type
class Treatment:
    name: str
    instructions: str


@strawberry.type
class CareEvent:
    date: str
    event: str


@strawberry.type
class PatientDashboard:
    id: str
    name: str
    department: str
    pathology: str
    risk_level: str
    latest_vitals: Optional[VitalSnapshot]
    recent_alerts: list[AlertRecord]
    current_treatment: Optional[Treatment]
    care_history: list[CareEvent]


def _dashboard(record: dict) -> PatientDashboard:
    return PatientDashboard(
        id=record["id"], name=record["name"], department=record["department"],
        pathology=record["pathology"], risk_level=record["risk_level"],
        latest_vitals=VitalSnapshot(**record["vitals"]),
        recent_alerts=[AlertRecord(**item) for item in reversed(record["alerts"][-10:])],
        current_treatment=Treatment(**record["treatment"]) if record["treatment"] else None,
        care_history=[CareEvent(**item) for item in record["history"]],
    )


@strawberry.type
class Query:
    @strawberry.field
    def patient(self, patient_id: str) -> Optional[PatientDashboard]:
        with _lock:
            record = _patients.get(patient_id)
            return _dashboard(record) if record else None

    @strawberry.field
    def patients(
        self,
        department: Optional[str] = None,
        pathology: Optional[str] = None,
        risk_level: Optional[str] = None,
    ) -> list[PatientDashboard]:
        with _lock:
            records = list(_patients.values())
            if department:
                records = [p for p in records if p["department"].casefold() == department.casefold()]
            if pathology:
                records = [p for p in records if pathology.casefold() in p["pathology"].casefold()]
            if risk_level:
                records = [p for p in records if p["risk_level"].casefold() == risk_level.casefold()]
            return [_dashboard(record) for record in records]


@strawberry.type
class Mutation:
    @strawberry.mutation
    def record_reading(
        self,
        patient_id: str,
        heart_rate: int,
        spo2: int,
        alert_category: Optional[str] = None,
        priority: str = "URGENTE",
        alert_message: str = "",
    ) -> Optional[AlertRecord]:
        if not 0 <= heart_rate <= 300 or not 0 <= spo2 <= 100:
            raise ValueError("Mesures biométriques hors limites")
        with _lock:
            patient = _patients.get(patient_id)
            if patient is None:
                raise ValueError("Patient introuvable")
            now = datetime.now(timezone.utc).isoformat()
            patient["vitals"] = {
                "heart_rate": heart_rate, "spo2": spo2, "recorded_at": now
            }
            if not alert_category:
                return None
            alert = {
                "id": f"A-{uuid4()}",
                "category": alert_category, "priority": priority,
                "message": alert_message or alert_category, "created_at": now,
            }
            patient["alerts"].append(alert)
            return AlertRecord(**alert)


schema = strawberry.Schema(query=Query, mutation=Mutation)
graphql_app = GraphQLRouter(schema, graphql_ide="graphiql")
app = FastAPI(title="Smart Healthcare — Tableau de bord GraphQL", version="1.0.0")
app.include_router(graphql_app, prefix="/graphql")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "dashboard-graphql"}
