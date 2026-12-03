from __future__ import annotations

import os
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import grpc
import httpx
import requests
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from zeep import Client
from zeep.exceptions import Fault, TransportError
from zeep.wsse.username import UsernameToken

from shared import telemetry_pb2, telemetry_pb2_grpc

ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
SOAP_WSDL_URL = os.environ.get("SOAP_WSDL_URL", "http://127.0.0.1:8001/?wsdl")
REST_URL = os.environ.get("PORTAL_REST_URL", "http://127.0.0.1:8100")
GRAPHQL_URL = os.environ.get("DASHBOARD_GRAPHQL_URL", "http://127.0.0.1:8200/graphql")
GRPC_TARGET = os.environ.get("TELEMETRY_GRPC_TARGET", "127.0.0.1:50051")

app = FastAPI(title="Smart Healthcare — API Gateway", version="1.0.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@lru_cache(maxsize=1)
def soap_client() -> Client:
    client = Client(
        SOAP_WSDL_URL,
        wsse=UsernameToken(
            os.environ.get("SOAP_WS_USER", "smart-healthcare-client"),
            os.environ.get("SOAP_WS_PASSWORD", "demo-password-change-me"),
        ),
    )
    # Le WSDL généré par Spyne publie http://127.0.0.1:8001/ (adresse locale du service).
    # Dans les conteneurs, cette adresse n'est pas joignable : on re-pointe vers l'hôte
    # réel déduit de l'URL du WSDL (ex. http://soap:8001/).
    base = SOAP_WSDL_URL.split("/")[2]  # host:port du WSDL
    endpoint = f"http://{base}/"
    for binding in client.wsdl.bindings.values():
        for op in binding._operations.values():
            if getattr(op.target, "url", "") == "http://127.0.0.1:8001/":
                op.target.url = endpoint
    return client


def serialize(value: Any) -> Any:
    if isinstance(value, telemetry_pb2.MedicalAlert):
        return {
            "id": value.id, "patient_id": value.patient_id, "category": value.category,
            "priority": value.priority, "message": value.message,
            "created_at_unix_ms": value.created_at_unix_ms,
            "heart_rate_bpm": value.heart_rate_bpm, "spo2_percent": value.spo2_percent,
        }
    if hasattr(value, "__values__"):
        return {key: serialize(item) for key, item in value.__values__.items()}
    if isinstance(value, (list, tuple)):
        return [serialize(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def call_soap(operation: str, *args: Any) -> Any:
    try:
        return serialize(getattr(soap_client().service, operation)(*args))
    except Fault as exc:
        if "Authentification" in (exc.message or ""):
            raise HTTPException(
                502, "Le service SOAP a refusé les identifiants WS-Security de la passerelle"
            ) from exc
        raise HTTPException(422, f"Le service SOAP a refusé la demande : {exc.message}") from exc
    except TransportError as exc:
        if getattr(exc, "status_code", None) == 401:
            raise HTTPException(
                502, "Le service SOAP a refusé les identifiants WS-Security de la passerelle"
            ) from exc
        raise HTTPException(502, f"Service SOAP indisponible : {exc}") from exc
    except requests.RequestException as exc:
        raise HTTPException(502, f"Service SOAP indisponible : {exc}") from exc


class VerifyRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=30)
    act_code: str = Field(min_length=1, max_length=10)
    date: date


class EmitRequest(VerifyRequest):
    doctor: str = Field(min_length=2, max_length=120)


class CompareRequest(BaseModel):
    patient_id: str
    sheet_1: str
    sheet_2: str


class TelemetryRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=30)
    device_id: str = Field(default="WEB-SIMULATOR", max_length=100)
    heart_rate_bpm: int = Field(ge=0, le=300)
    spo2_percent: int = Field(ge=0, le=100)
    fall_detected: bool = False


@app.get("/", include_in_schema=False)
def home() -> RedirectResponse:
    return RedirectResponse(os.environ.get("LEGACY_UI_URL", "http://127.0.0.1:5000/"))


@app.get("/services", include_in_schema=False)
def services() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "api-gateway"}


@app.post("/api/soap/verify")
def verify_rights(payload: VerifyRequest) -> Any:
    return call_soap("verifierDroitsCNAM", payload.patient_id, payload.act_code, payload.date.isoformat())


@app.post("/api/soap/emit")
def emit_sheet(payload: EmitRequest) -> Any:
    return call_soap(
        "emettreFeuilleDeSoins", payload.patient_id, payload.act_code,
        payload.doctor, payload.date.isoformat(),
    )


@app.get("/api/soap/history/{patient_id}")
def soap_history(patient_id: str) -> Any:
    return call_soap("consulterHistorique", patient_id)


@app.post("/api/soap/compare")
def compare_sheets(payload: CompareRequest) -> Any:
    return call_soap(
        "comparerGaranties", payload.patient_id, payload.sheet_1, payload.sheet_2
    )


@app.api_route(
    "/api/portal/{path:path}", methods=["GET", "POST", "PUT", "DELETE"],
    response_model=None,
)
async def portal_proxy(path: str, request: Request) -> Response:
    url = f"{REST_URL.rstrip('/')}/api/v1/{path}"
    body = await request.body()
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            upstream = await client.request(
                request.method, url, params=request.query_params,
                content=body or None,
                headers={"content-type": request.headers.get("content-type", "application/json")},
            )
    except httpx.RequestError as exc:
        raise HTTPException(502, f"Service REST indisponible : {exc}") from exc
    return Response(
        content=upstream.content, status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type", "application/json"),
    )


@app.get("/api/dashboard")
async def dashboard(
    department: str | None = None,
    pathology: str | None = None,
    risk_level: str | None = None,
) -> dict:
    query = """
      query PatientDashboard($department: String, $pathology: String, $riskLevel: String) {
        patients(department: $department, pathology: $pathology, riskLevel: $riskLevel) {
          id name department pathology riskLevel
          latestVitals { heartRate spo2 recordedAt }
          recentAlerts { id category priority message createdAt }
          currentTreatment { name instructions }
          careHistory { date event }
        }
      }
    """
    variables = {
        "department": department, "pathology": pathology, "riskLevel": risk_level
    }
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                GRAPHQL_URL, json={"query": query, "variables": variables}
            )
    except httpx.RequestError as exc:
        raise HTTPException(502, f"Service GraphQL indisponible : {exc}") from exc
    if response.is_error:
        raise HTTPException(502, f"Erreur du service GraphQL : {response.text}")
    result = response.json()
    if result.get("errors"):
        raise HTTPException(502, detail={"message": "Échec de la requête GraphQL", "errors": result["errors"]})
    return result.get("data", {})


def update_graphql_reading(payload: TelemetryRequest, alert) -> dict:
    query = """
      mutation RecordReading(
        $patientId: String!, $heartRate: Int!, $spo2: Int!,
        $alertCategory: String, $priority: String, $alertMessage: String
      ) {
        recordReading(
          patientId: $patientId, heartRate: $heartRate, spo2: $spo2,
          alertCategory: $alertCategory, priority: $priority, alertMessage: $alertMessage
        ) { id category priority message createdAt }
      }
    """
    variables = {
        "patientId": payload.patient_id,
        "heartRate": payload.heart_rate_bpm,
        "spo2": payload.spo2_percent,
        "alertCategory": alert.category if alert else None,
        "priority": alert.priority if alert else "NORMALE",
        "alertMessage": alert.message if alert else "",
    }
    try:
        response = requests.post(
            GRAPHQL_URL, json={"query": query, "variables": variables}, timeout=10
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise HTTPException(502, f"Échec de la mise à jour GraphQL : {exc}") from exc
    result = response.json()
    if result.get("errors"):
        raise HTTPException(502, detail={"message": "Échec GraphQL", "errors": result["errors"]})
    return result["data"]["recordReading"]


@app.post("/api/workflow/alert")
def handle_telemetry_alert(payload: TelemetryRequest) -> dict:
    reading = telemetry_pb2.VitalReading(
        patient_id=payload.patient_id, device_id=payload.device_id,
        heart_rate_bpm=payload.heart_rate_bpm, spo2_percent=payload.spo2_percent,
        fall_detected=payload.fall_detected,
    )
    try:
        with grpc.insecure_channel(GRPC_TARGET) as channel:
            stub = telemetry_pb2_grpc.TelemetryServiceStub(channel)
            alerts = list(stub.StreamVitals(iter([reading]), timeout=5))
    except grpc.RpcError as exc:
        code = exc.code()
        http_status = {
            grpc.StatusCode.NOT_FOUND: 404,
            grpc.StatusCode.INVALID_ARGUMENT: 422,
            grpc.StatusCode.UNAVAILABLE: 503,
        }.get(code, 502)
        raise HTTPException(
            http_status, f"Échec du service gRPC : {code.name}: {exc.details()}"
        ) from exc

    if not alerts:
        update_graphql_reading(payload, None)
        return {
            "status": "SURVEILLANCE_NORMALE",
            "reading": {"heart_rate_bpm": payload.heart_rate_bpm, "spo2_percent": payload.spo2_percent},
            "dashboard_alert": None,
        }

    recorded_alerts = [update_graphql_reading(payload, alert) for alert in alerts]
    coverage = call_soap("verifierDroitsCNAM", payload.patient_id, "URG", date.today().isoformat())
    # Étape 2 du sujet : la couverture CNAM valide (ou non) la prise en charge.
    # Le créneau d'urgence est réservé dans tous les cas (sécurité du patient d'abord),
    # mais la fiche indique clairement si les droits sont ouverts.
    coverage_ok = bool(isinstance(coverage, dict) and coverage.get("droitsOuverts"))
    prise_en_charge = "VALIDEE" if coverage_ok else "A_REGULARISER"
    alert_summary = ", ".join(sorted({alert.category for alert in alerts}))
    booking = None
    for offset in range(1, 8):
        appointment_day = date.today() + timedelta(days=offset)
        try:
            slots = requests.get(
                f"{REST_URL.rstrip('/')}/api/v1/slots",
                params={"appointment_date": appointment_day.isoformat(), "doctor": "Service d'urgence"},
                timeout=10,
            )
            slots.raise_for_status()
            available = slots.json()
            if not available:
                continue
            booking_response = requests.post(
                f"{REST_URL.rstrip('/')}/api/v1/appointments",
                json={
                    "patient_id": payload.patient_id, "doctor": "Service d'urgence",
                    "appointment_date": appointment_day.isoformat(),
                    "appointment_time": available[0]["time"],
                    "reason": f"Alertes {alert_summary}",
                },
                timeout=10,
            )
            if booking_response.status_code == 409:
                continue
            booking_response.raise_for_status()
            booking = booking_response.json()
            break
        except requests.RequestException as exc:
            raise HTTPException(502, f"Échec du service REST pendant la réservation : {exc}") from exc
    if booking is None:
        raise HTTPException(503, "Aucun créneau d'urgence n'a pu être réservé")

    patient_result = dashboard_for_patient(payload.patient_id)
    return {
        "status": "ALERTE_URGENTE_TRAITEE",
        "alerts": [serialize(alert) for alert in alerts],
        "dashboard_alerts": recorded_alerts,
        "coverage": coverage,
        "prise_en_charge": prise_en_charge,
        "appointment": booking,
        "patient_dashboard": patient_result,
    }


def dashboard_for_patient(patient_id: str) -> dict:
    query = """
      query Patient($patientId: String!) {
        patient(patientId: $patientId) {
          id name department pathology riskLevel
          latestVitals { heartRate spo2 recordedAt }
          recentAlerts { id category priority message createdAt }
          currentTreatment { name instructions }
          careHistory { date event }
        }
      }
    """
    try:
        response = requests.post(
            GRAPHQL_URL, json={"query": query, "variables": {"patientId": patient_id}},
            timeout=10,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise HTTPException(502, f"Échec de lecture du tableau GraphQL : {exc}") from exc
    result = response.json()
    if result.get("errors"):
        raise HTTPException(502, detail={"message": "Échec GraphQL", "errors": result["errors"]})
    return result.get("data", {}).get("patient")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("GATEWAY_PORT", "8080")))
