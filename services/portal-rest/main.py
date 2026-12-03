from __future__ import annotations

from contextlib import asynccontextmanager
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Iterator

from fastapi import FastAPI, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

DB_PATH = Path(os.environ.get("PORTAL_DB_PATH", Path(__file__).with_name("portal.db")))


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize() -> None:
    with connection() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS patients (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, birth_date TEXT NOT NULL,
                email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
                address TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS appointments (
                id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id),
                doctor TEXT NOT NULL, appointment_date TEXT NOT NULL,
                appointment_time TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'CONFIRMÉE'
            );
            CREATE TABLE IF NOT EXISTS prescriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT, patient_id TEXT NOT NULL,
                date TEXT NOT NULL, doctor TEXT NOT NULL, medication TEXT NOT NULL,
                dosage TEXT NOT NULL
            );
            """
        )
        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS unique_confirmed_appointment_slot "
            "ON appointments(doctor, appointment_date, appointment_time) "
            "WHERE status = 'CONFIRMÉE'"
        )
        if db.execute("SELECT COUNT(*) FROM patients").fetchone()[0] == 0:
            db.executemany(
                "INSERT INTO patients (id, name, birth_date, email, phone, address) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [
                    ("P0001", "Amira Ben Salah", "1985-03-14", "amira@example.test", "20000001", "Tunis"),
                    ("P0002", "Karim Trabelsi", "1958-11-02", "karim@example.test", "20000002", "Sfax"),
                    ("P0003", "Sana Gharbi", "1992-07-21", "sana@example.test", "20000003", "Sousse"),
                    ("P0004", "Youssef Mansouri", "1975-01-30", "youssef@example.test", "20000004", "Tunis"),
                ],
            )
        if db.execute("SELECT COUNT(*) FROM prescriptions").fetchone()[0] == 0:
            db.executemany(
                "INSERT INTO prescriptions (patient_id, date, doctor, medication, dosage) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    ("P0001", "2025-01-10", "Dr. Sami", "Amlodipine", "5 mg/jour"),
                    ("P0002", "2025-02-02", "Dr. Ines", "Metformine", "500 mg x 2/jour"),
                    ("P0003", "2025-02-15", "Dr. Sami", "Vitamine D", "1000 UI/jour"),
                ],
            )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize()
    yield


app = FastAPI(
    title="Smart Healthcare — Portail REST",
    version="1.0.0",
    lifespan=lifespan,
)


class PatientInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    birth_date: date
    email: str = Field(default="", max_length=254)
    phone: str = Field(default="", max_length=40)
    address: str = Field(default="", max_length=200)


class AppointmentInput(BaseModel):
    patient_id: str = Field(min_length=1, max_length=30)
    doctor: str = Field(min_length=2, max_length=120)
    appointment_date: date
    appointment_time: time
    reason: str = Field(default="", max_length=500)
    status: str = Field(default="CONFIRMÉE", pattern="^(CONFIRMÉE|ANNULÉE|TERMINÉE)$")


def row_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "portal-rest"}


@app.get("/api/v1/patients")
def list_patients() -> list[dict]:
    with connection() as db:
        return [dict(row) for row in db.execute("SELECT * FROM patients ORDER BY name")]


@app.post("/api/v1/patients", status_code=status.HTTP_201_CREATED)
def create_patient(payload: PatientInput) -> dict:
    patient_id = f"P{uuid.uuid4().hex[:8].upper()}"
    with connection() as db:
        db.execute(
            "INSERT INTO patients (id, name, birth_date, email, phone, address) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (patient_id, payload.name.strip(), payload.birth_date.isoformat(),
             payload.email.strip(), payload.phone.strip(), payload.address.strip()),
        )
        return dict(db.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone())


@app.get("/api/v1/patients/{patient_id}")
def get_patient(patient_id: str) -> dict:
    with connection() as db:
        patient = row_dict(db.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone())
    if patient is None:
        raise HTTPException(404, "Patient introuvable")
    return patient


@app.put("/api/v1/patients/{patient_id}")
def update_patient(patient_id: str, payload: PatientInput) -> dict:
    with connection() as db:
        result = db.execute(
            "UPDATE patients SET name = ?, birth_date = ?, email = ?, phone = ?, address = ? "
            "WHERE id = ?",
            (payload.name.strip(), payload.birth_date.isoformat(), payload.email.strip(),
             payload.phone.strip(), payload.address.strip(), patient_id),
        )
        if result.rowcount == 0:
            raise HTTPException(404, "Patient introuvable")
        return dict(db.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone())


@app.delete("/api/v1/patients/{patient_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_patient(patient_id: str) -> Response:
    with connection() as db:
        if db.execute("SELECT 1 FROM patients WHERE id = ?", (patient_id,)).fetchone() is None:
            raise HTTPException(404, "Patient introuvable")
        db.execute("DELETE FROM appointments WHERE patient_id = ?", (patient_id,))
        db.execute("DELETE FROM prescriptions WHERE patient_id = ?", (patient_id,))
        db.execute("DELETE FROM patients WHERE id = ?", (patient_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/api/v1/patients/{patient_id}/prescriptions")
def list_prescriptions(patient_id: str) -> list[dict]:
    with connection() as db:
        if db.execute("SELECT 1 FROM patients WHERE id = ?", (patient_id,)).fetchone() is None:
            raise HTTPException(404, "Patient introuvable")
        return [
            dict(row) for row in db.execute(
                "SELECT id, patient_id, date, doctor, medication, dosage FROM prescriptions "
                "WHERE patient_id = ? ORDER BY date DESC", (patient_id,)
            )
        ]


@app.get("/api/v1/slots")
def available_slots(
    appointment_date: date = Query(),
    doctor: str = Query(default="Service d'urgence", min_length=2, max_length=120),
    exclude_appointment_id: str | None = None,
) -> list[dict[str, str]]:
    if appointment_date < date.today():
        raise HTTPException(422, "La date du rendez-vous doit être future ou aujourd'hui")
    times = ("08:00", "09:00", "10:00", "11:00", "14:00", "15:00")
    if appointment_date == date.today():
        now = time.fromisoformat(datetime.now().strftime("%H:%M"))
        times = tuple(slot for slot in times if time.fromisoformat(slot) > now)
    with connection() as db:
        query = (
            "SELECT appointment_time FROM appointments WHERE doctor = ? "
            "AND appointment_date = ? AND status = 'CONFIRMÉE'"
        )
        params: tuple[str, ...] = (doctor, appointment_date.isoformat())
        if exclude_appointment_id:
            query += " AND id != ?"
            params += (exclude_appointment_id,)
        booked = {
            row["appointment_time"]
            for row in db.execute(query, params)
        }
    return [
        {"doctor": doctor, "date": appointment_date.isoformat(), "time": slot}
        for slot in times if slot not in booked
    ]


@app.get("/api/v1/appointments")
def list_appointments(patient_id: str | None = None) -> list[dict]:
    with connection() as db:
        if patient_id is not None:
            return [
                dict(row) for row in db.execute(
                    "SELECT * FROM appointments WHERE patient_id = ? "
                    "ORDER BY appointment_date, appointment_time", (patient_id,)
                )
            ]
        return [
            dict(row) for row in db.execute(
                "SELECT * FROM appointments ORDER BY appointment_date, appointment_time"
            )
        ]


@app.post("/api/v1/appointments", status_code=status.HTTP_201_CREATED)
def create_appointment(payload: AppointmentInput) -> dict:
    if _appointment_is_in_past(payload):
        raise HTTPException(422, "Le créneau du rendez-vous doit être futur")
    appointment_id = str(uuid.uuid4())
    try:
        with connection() as db:
            if db.execute("SELECT 1 FROM patients WHERE id = ?", (payload.patient_id,)).fetchone() is None:
                raise HTTPException(404, "Patient introuvable")
            db.execute(
                "INSERT INTO appointments (id, patient_id, doctor, appointment_date, "
                "appointment_time, reason, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (appointment_id, payload.patient_id, payload.doctor.strip(),
                 payload.appointment_date.isoformat(), payload.appointment_time.strftime("%H:%M"),
                 payload.reason.strip(), payload.status),
            )
    except sqlite3.IntegrityError as exc:
        if "UNIQUE" in str(exc):
            raise HTTPException(409, "Ce créneau est déjà réservé") from exc
        raise
    return get_appointment(appointment_id)


@app.get("/api/v1/appointments/{appointment_id}")
def get_appointment(appointment_id: str) -> dict:
    with connection() as db:
        appointment = row_dict(
            db.execute("SELECT * FROM appointments WHERE id = ?", (appointment_id,)).fetchone()
        )
    if appointment is None:
        raise HTTPException(404, "Rendez-vous introuvable")
    return appointment


@app.put("/api/v1/appointments/{appointment_id}")
def update_appointment(appointment_id: str, payload: AppointmentInput) -> dict:
    if payload.status == "CONFIRMÉE" and _appointment_is_in_past(payload):
        raise HTTPException(422, "Le créneau du rendez-vous doit être futur")
    try:
        with connection() as db:
            if db.execute("SELECT 1 FROM patients WHERE id = ?", (payload.patient_id,)).fetchone() is None:
                raise HTTPException(404, "Patient introuvable")
            result = db.execute(
                "UPDATE appointments SET patient_id = ?, doctor = ?, appointment_date = ?, "
                "appointment_time = ?, reason = ?, status = ? WHERE id = ?",
                (payload.patient_id, payload.doctor.strip(), payload.appointment_date.isoformat(),
                 payload.appointment_time.strftime("%H:%M"), payload.reason.strip(), payload.status,
                 appointment_id),
            )
            if result.rowcount == 0:
                raise HTTPException(404, "Rendez-vous introuvable")
    except sqlite3.IntegrityError as exc:
        if "UNIQUE" in str(exc):
            raise HTTPException(409, "Ce créneau est déjà réservé") from exc
        raise
    return get_appointment(appointment_id)


@app.delete("/api/v1/appointments/{appointment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_appointment(appointment_id: str) -> Response:
    with connection() as db:
        result = db.execute("DELETE FROM appointments WHERE id = ?", (appointment_id,))
        if result.rowcount == 0:
            raise HTTPException(404, "Rendez-vous introuvable")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _appointment_is_in_past(payload: AppointmentInput) -> bool:
    appointment_at = datetime.combine(payload.appointment_date, payload.appointment_time)
    return appointment_at <= datetime.now()
