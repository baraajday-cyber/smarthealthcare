"""
Couche base de données (SQLite) du service SOAP "Dossier Patient & Assurance".

Tables :
  - patients        : identité du patient + identifiant CNAM
  - assurances      : situation d'assurance (actif / suspendu / expiré)
  - actes           : nomenclature des actes cotés en lettres-clés
  - medecins        : répertoire des médecins disponibles à l'émission
  - feuilles_soins  : feuilles de soins certifiées émises par le service
"""
import os
import sqlite3
from contextlib import contextmanager

DB_PATH = os.environ.get(
    "SOAP_DB_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "dossier_patient.db"),
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    id_patient      TEXT PRIMARY KEY,          -- ex: P0001
    nom             TEXT NOT NULL,
    prenom          TEXT NOT NULL,
    date_naissance  TEXT NOT NULL,             -- AAAA-MM-JJ
    id_cnam         TEXT NOT NULL UNIQUE,      -- identifiant unique CNAM (vignette)
    actif           INTEGER NOT NULL DEFAULT 1 CHECK (actif IN (0, 1))
);

CREATE TABLE IF NOT EXISTS assurances (
    id_cnam             TEXT PRIMARY KEY REFERENCES patients(id_cnam),
    regime              TEXT NOT NULL,         -- CNAM-Salarié, CNAM-Retraité...
    statut              TEXT NOT NULL CHECK (statut IN ('ACTIF','SUSPENDU','EXPIRE')),
    date_fin_validite   TEXT NOT NULL,         -- AAAA-MM-JJ
    plafond_annuel      REAL NOT NULL          -- en dinars
);

CREATE TABLE IF NOT EXISTS actes (
    code_acte       TEXT PRIMARY KEY,          -- lettre-clé : C, CS, K, Z, B, AMI...
    libelle         TEXT NOT NULL,
    tarif_base      REAL NOT NULL,             -- en dinars
    taux_remb       INTEGER NOT NULL           -- 80 ou 50 (%)
);

CREATE TABLE IF NOT EXISTS medecins (
    nom             TEXT PRIMARY KEY COLLATE NOCASE,
    actif           INTEGER NOT NULL DEFAULT 1 CHECK (actif IN (0, 1)),
    specialite      TEXT NOT NULL DEFAULT '',
    telephone       TEXT NOT NULL DEFAULT '',
    email           TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS feuilles_soins (
    numero_feuille  TEXT PRIMARY KEY,          -- ex: FS-2026-000001
    id_patient      TEXT NOT NULL REFERENCES patients(id_patient),
    code_acte       TEXT NOT NULL REFERENCES actes(code_acte),
    medecin         TEXT NOT NULL,
    date_acte       TEXT NOT NULL,
    montant_total   REAL NOT NULL,
    taux_remb       INTEGER NOT NULL,
    montant_remb    REAL NOT NULL,
    reste_a_charge  REAL NOT NULL,
    signature       TEXT NOT NULL,             -- empreinte SHA-256 (certification)
    patient_prenom  TEXT,
    patient_nom     TEXT
);
"""

PATIENTS = [
    ("P0001", "Ben Salah", "Amira", "1985-03-14", "CNAM-10458732"),
    ("P0002", "Trabelsi", "Karim", "1958-11-02", "CNAM-10458733"),
    ("P0003", "Gharbi", "Sana", "1992-07-21", "CNAM-10458734"),
    ("P0004", "Mansouri", "Youssef", "1975-01-30", "CNAM-10458735"),
]

ASSURANCES = [
    ("CNAM-10458732", "CNAM-Salarié", "ACTIF", "2027-12-31", 3000.0),
    ("CNAM-10458733", "CNAM-Retraité", "ACTIF", "2027-06-30", 4000.0),
    ("CNAM-10458734", "CNAM-Salarié", "SUSPENDU", "2027-12-31", 3000.0),
    ("CNAM-10458735", "CNAM-Salarié", "EXPIRE", "2025-12-31", 3000.0),
]

# Nomenclature inspirée des lettres-clés (valeurs fictives pour le projet)
ACTES = [
    ("C",   "Consultation médecin généraliste",      30.0,  80),
    ("CS",  "Consultation médecin spécialiste",      60.0,  80),
    ("K",   "Acte chirurgical (coefficient K)",     250.0,  80),
    ("Z",   "Acte de radiologie (coefficient Z)",    90.0,  50),
    ("B",   "Analyse de biologie médicale",          45.0,  80),
    ("AMI", "Soins infirmiers à domicile",           25.0,  50),
    ("URG", "Intervention médicale d'urgence",      120.0,  80),
]

MEDECINS = [
    "Dr. Amine Ben Salem",
    "Dr. Leila Mansour",
    "Dr. Chirurgien",
    "Dr. Hammami",
    "Dr. Jlassi",
    "Dr. X",
]

REGIMES = [
    "CNAM-Salarié",
    "CNAM-Retraité",
    "CNAM-Indépendant",
    "CNAM-Étudiant",
]


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(reset=False):
    """Crée les tables et insère les données de test si la base est vide."""
    if reset and os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        patient_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(patients)")
        }
        if "actif" not in patient_columns:
            conn.execute(
                "ALTER TABLE patients ADD COLUMN actif INTEGER NOT NULL DEFAULT 1 "
                "CHECK (actif IN (0, 1))"
            )
        doctor_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(medecins)")
        }
        migrate_doctors = "actif" not in doctor_columns
        if migrate_doctors:
            conn.execute(
                "ALTER TABLE medecins ADD COLUMN actif INTEGER NOT NULL DEFAULT 1 "
                "CHECK (actif IN (0, 1))"
            )
        for column in ("specialite", "telephone", "email"):
            if column not in doctor_columns:
                conn.execute(
                    f"ALTER TABLE medecins ADD COLUMN {column} TEXT NOT NULL DEFAULT ''"
                )
        sheet_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(feuilles_soins)")
        }
        for column in ("patient_prenom", "patient_nom"):
            if column not in sheet_columns:
                conn.execute(f"ALTER TABLE feuilles_soins ADD COLUMN {column} TEXT")
        conn.execute(
            "UPDATE feuilles_soins SET "
            "patient_prenom = (SELECT prenom FROM patients WHERE patients.id_patient = feuilles_soins.id_patient), "
            "patient_nom = (SELECT nom FROM patients WHERE patients.id_patient = feuilles_soins.id_patient) "
            "WHERE patient_prenom IS NULL OR patient_nom IS NULL"
        )
        if conn.execute("SELECT COUNT(*) FROM medecins").fetchone()[0] == 0:
            conn.executemany(
                "INSERT OR IGNORE INTO medecins (nom) VALUES (?)",
                [(nom,) for nom in MEDECINS],
            )
        if migrate_doctors:
            conn.execute(
                "INSERT OR IGNORE INTO medecins (nom) "
                "SELECT DISTINCT medecin FROM feuilles_soins WHERE TRIM(medecin) != ''"
            )
        if conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO patients (id_patient, nom, prenom, date_naissance, id_cnam) "
                "VALUES (?,?,?,?,?)",
                PATIENTS,
            )
            conn.executemany("INSERT INTO assurances VALUES (?,?,?,?,?)", ASSURANCES)
            conn.executemany("INSERT INTO actes VALUES (?,?,?,?)", ACTES)


if __name__ == "__main__":
    init_db(reset=True)
    print(f"Base initialisée : {DB_PATH}")
