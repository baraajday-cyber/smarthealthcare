"""Flask interface tests that use an isolated temporary SQLite database."""
import os
import tempfile
import unittest
from types import SimpleNamespace

import db
from service import DossierPatientService
from web_ui import create_app


class FlaskInterfaceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_db_path = db.DB_PATH
        db.DB_PATH = os.path.join(self.temp_dir.name, "test.db")
        db.init_db(reset=True)
        soap_service = SimpleNamespace(
            **{
                operation: lambda *args, _method=getattr(DossierPatientService, operation):
                _method(None, *args)
                for operation in (
                    "ajouterPatient",
                    "modifierPatient",
                    "archiverPatient",
                    "verifierDroitsCNAM",
                    "emettreFeuilleDeSoins",
                    "consulterHistorique",
                    "comparerGaranties",
                )
            }
        )
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-key",
                "SOAP_WSDL_URL": "http://127.0.0.1:8001/?wsdl",
                "SOAP_CLIENT": SimpleNamespace(service=soap_service),
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        db.DB_PATH = self.old_db_path
        self.temp_dir.cleanup()

    def test_dashboard_has_summary_and_separate_page_links(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Bonjour, bienvenue.", response.data)
        self.assertIn(b"Amira Ben Salah", response.data)
        self.assertIn(b"/patients", response.data)
        self.assertIn(b"/records", response.data)
        self.assertIn(b"/tools", response.data)
        self.assertIn(b"/services", response.data)

    def test_patients_and_records_are_separate_pages(self):
        patients = self.client.get("/patients")
        records = self.client.get("/records")
        self.assertEqual(patients.status_code, 200)
        self.assertIn(b"R\xc3\xa9pertoire des patients", patients.data)
        self.assertIn(b"P0001", patients.data)
        self.assertEqual(records.status_code, 200)
        self.assertIn(b"Aucune feuille pour le moment", records.data)

    def test_emission_appears_in_records_and_history(self):
        response = self.client.post(
            "/tools",
            data={
                "operation": "emit",
                "patient_id": "P0001",
                "code_acte": "CS",
                "medecin": "Dr. Amine Ben Salem",
                "date_acte": "2026-11-04",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"FS-2026-000001", response.data)

        records = self.client.get("/records")
        self.assertIn(b"Dr. Amine Ben Salem", records.data)
        history = self.client.post(
            "/tools",
            data={"operation": "history", "patient_id": "P0001"},
            follow_redirects=True,
        )
        self.assertIn(b"Feuilles enregistr\xc3\xa9es", history.data)
        self.assertIn(b"<strong>1</strong>", history.data)
        self.assertIn(b"Dr. Amine Ben Salem", history.data)

    def test_verification_reports_inactive_coverage(self):
        response = self.client.post(
            "/tools",
            data={
                "operation": "verify",
                "patient_id": "P0003",
                "code_acte": "C",
                "date_acte": "2026-11-04",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Droits suspendus", response.data)
        self.assertIn(b"state-warning", response.data)
        self.assertIn(b"operation-result-actions", response.data)

    def test_verification_result_replaces_services_and_highlights_coverage(self):
        response = self.client.post(
            "/tools",
            data={
                "operation": "verify",
                "patient_id": "P0001",
                "code_acte": "CS",
                "date_acte": "2026-11-04",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"R\xc3\xa9sultat de l\xe2\x80\x99op\xc3\xa9ration", response.data)
        self.assertIn(b"Droits ouverts", response.data)
        self.assertIn(b"80 %", response.data)
        self.assertIn(b"state-success", response.data)
        self.assertIn(b"Remboursement", response.data)
        self.assertIn(b"Statut assurance", response.data)
        self.assertIn(b"operation-result-actions", response.data)
        self.assertNotIn(b'class="info-banner"', response.data)
        self.assertNotIn(b"soap-service-button", response.data)
        self.assertNotIn(b'<form method="post"', response.data)

    def test_compare_two_sheets(self):
        for code, day in (("CS", "2026-11-04"), ("Z", "2026-11-05")):
            self.client.post(
                "/tools",
                data={
                    "operation": "emit",
                    "patient_id": "P0001",
                    "code_acte": code,
                    "medecin": "Dr. Amine Ben Salem",
                    "date_acte": day,
                },
            )

        response = self.client.post(
            "/tools",
            data={
                "operation": "compare",
                "patient_id": "P0001",
                "sheet_one": "FS-2026-000001",
                "sheet_two": "FS-2026-000002",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"points", response.data)
        self.assertIn(b"FS-2026-000001", response.data)
        self.assertIn(b"comparison-sheets", response.data)

    def test_added_doctor_is_available_for_sheet_emission(self):
        response = self.client.post(
            "/doctors",
            data={
                "nom": "Dr. Nour Haddad",
                "specialite": "Cardiologie",
                "telephone": "+216 70 123 456",
                "email": "nour@example.test",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Dr. Nour Haddad", response.data)
        self.assertIn(b"Cardiologie", response.data)
        self.assertIn(b"+216 70 123 456", response.data)
        self.assertIn(b"nour@example.test", response.data)

        tools = self.client.get("/tools")
        self.assertIn(b'value="Dr. Nour Haddad"', tools.data)
        emitted = self.client.post(
            "/tools",
            data={
                "operation": "emit",
                "patient_id": "P0001",
                "code_acte": "CS",
                "medecin": "Dr. Nour Haddad",
                "date_acte": "2026-11-04",
            },
            follow_redirects=True,
        )
        self.assertIn(b"FS-2026-000001", emitted.data)

    def test_patients_are_grouped_by_each_real_consulted_doctor(self):
        for code, doctor, day in (
            ("CS", "Dr. Amine Ben Salem", "2026-11-04"),
            ("Z", "Dr. Leila Mansour", "2026-11-05"),
        ):
            self.client.post(
                "/tools",
                data={
                    "operation": "emit",
                    "patient_id": "P0001",
                    "code_acte": code,
                    "medecin": doctor,
                    "date_acte": day,
                },
            )

        response = self.client.get("/doctors")
        self.assertEqual(response.status_code, 200)
        expected_dates = {
            "Dr. Amine Ben Salem": b"2026-11-04",
            "Dr. Leila Mansour": b"2026-11-05",
        }
        for doctor, last_visit in expected_dates.items():
            self.assertIn(
                f'data-open-dialog="doctor-patients-dialog" data-doctor-group="{doctor}"'.encode(),
                response.data,
            )
            group = response.data.split(f'data-patient-list="{doctor}"'.encode(), 1)[1]
            group = group.split(b"</div>", 1)[0]
            self.assertIn(b'data-patient="P0001"', group)
            self.assertIn(b"Amira Ben Salah", group)
            self.assertIn(last_visit, group)
        self.assertIn(b'id="doctor-patients-dialog"', response.data)
        self.assertNotIn(b'class="doctor-patient-card"', response.data)

    def test_doctor_profile_can_be_updated_without_rewriting_issued_sheet(self):
        self.client.post(
            "/tools",
            data={
                "operation": "emit",
                "patient_id": "P0001",
                "code_acte": "CS",
                "medecin": "Dr. Amine Ben Salem",
                "date_acte": "2026-11-04",
            },
        )
        response = self.client.post(
            "/doctors",
            data={
                "operation": "update",
                "ancien_nom": "Dr. Amine Ben Salem",
                "nom": "Dr. Amine Ben Salem",
                "specialite": "Médecine interne",
                "telephone": "+216 71 000 111",
                "email": "amine@example.test",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"M\xc3\xa9decine interne", response.data)
        self.assertIn(b"amine@example.test", response.data)
        self.assertIn(b'data-patient-list="Dr. Amine Ben Salem"', response.data)

        records = self.client.get("/records")
        self.assertIn(b"Dr. Amine Ben Salem", records.data)
        doctors = self.client.get("/doctors")
        historical_group = doctors.data.split(
            b'data-patient-list="Dr. Amine Ben Salem"', 1
        )[1].split(b"</div>", 1)[0]
        self.assertIn(b"Amira Ben Salah", historical_group)

    def test_invalid_doctor_email_is_rejected(self):
        response = self.client.post(
            "/doctors",
            data={
                "nom": "Dr. Invalid Email",
                "specialite": "Cardiologie",
                "telephone": "",
                "email": "not-an-email",
            },
            follow_redirects=True,
        )
        self.assertIn(b"adresse e-mail est invalide", response.data)
        self.assertNotIn(b"Dr. Invalid Email</b>", response.data)

    def test_duplicate_active_doctor_is_not_reported_as_success(self):
        response = self.client.post(
            "/doctors",
            data={"nom": "Dr. Amine Ben Salem"},
            follow_redirects=True,
        )
        self.assertIn(b"actif dans le r\xc3\xa9pertoire", response.data.lower())

    def test_added_patient_appears_in_all_patient_dropdowns(self):
        response = self.client.post(
            "/patients",
            data={
                "prenom": "Nour",
                "nom": "Haddad",
                "date_naissance": "1990-04-12",
                "regime": "CNAM-Salarié",
                "statut": "ACTIF",
                "date_fin_validite": "2027-12-31",
                "plafond_annuel": "3000",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Patient ajout", response.data)
        self.assertIn(b"P0005", response.data)

        tools = self.client.get("/tools")
        self.assertIn(b'value="P0005"', tools.data)
        self.assertIn(b"Nour Haddad", tools.data)

        with db.get_conn() as conn:
            assurance = conn.execute(
                "SELECT statut, plafond_annuel FROM assurances WHERE id_cnam = 'CNAM-10458736'"
            ).fetchone()
        self.assertEqual(assurance["statut"], "ACTIF")
        self.assertEqual(assurance["plafond_annuel"], 3000)

    def test_patient_update_changes_future_soap_rights_but_preserves_sheet_snapshot(self):
        self.client.post(
            "/tools",
            data={
                "operation": "emit",
                "patient_id": "P0001",
                "code_acte": "CS",
                "medecin": "Dr. Amine Ben Salem",
                "date_acte": "2026-11-04",
            },
        )
        response = self.client.post(
            "/patients",
            data={
                "operation": "update",
                "id_patient": "P0001",
                "prenom": "Amira",
                "nom": "Nouveau Nom",
                "date_naissance": "1985-03-14",
                "regime": "CNAM-Salarié",
                "statut": "SUSPENDU",
                "date_fin_validite": "2027-12-31",
                "plafond_annuel": "3000",
                "actif": "1",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"modifi", response.data.lower())

        records = self.client.get("/records")
        self.assertIn(b"Amira Ben Salah", records.data)
        self.assertNotIn(b"Amira Nouveau Nom", records.data)
        verification = self.client.post(
            "/tools",
            data={
                "operation": "verify",
                "patient_id": "P0001",
                "code_acte": "CS",
                "date_acte": "2026-11-17",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Droits suspendus", verification.data)

    def test_patient_archive_blocks_mutations_but_keeps_history(self):
        self.client.post(
            "/tools",
            data={
                "operation": "emit",
                "patient_id": "P0001",
                "code_acte": "CS",
                "medecin": "Dr. Amine Ben Salem",
                "date_acte": "2026-11-04",
            },
        )
        archived = self.client.post(
            "/patients",
            data={"operation": "archive", "id_patient": "P0001"},
            follow_redirects=True,
        )
        self.assertEqual(archived.status_code, 200)
        self.assertIn(b"ARCHIV", archived.data)
        self.assertIn(b"P0001", archived.data)

        tools = self.client.get("/tools")
        self.assertNotIn(b'value="P0001"', tools.data)
        rejected = self.client.post(
            "/tools",
            data={
                "operation": "emit",
                "patient_id": "P0001",
                "code_acte": "C",
                "medecin": "Dr. Amine Ben Salem",
                "date_acte": "2026-11-17",
            },
            follow_redirects=True,
        )
        self.assertIn(b"archiv", rejected.data.lower())
        history = self.client.post(
            "/tools",
            data={"operation": "history", "patient_id": "P0001"},
            follow_redirects=True,
        )
        self.assertIn(b"Amira Ben Salah", history.data)
        self.assertIn(b"Feuilles enregistr\xc3\xa9es", history.data)
        self.assertIn(b"<strong>1</strong>", history.data)

    def test_doctor_rename_and_archive_only_affect_future_emissions(self):
        self.client.post(
            "/tools",
            data={
                "operation": "emit",
                "patient_id": "P0001",
                "code_acte": "CS",
                "medecin": "Dr. Amine Ben Salem",
                "date_acte": "2026-11-04",
            },
        )
        renamed = self.client.post(
            "/doctors",
            data={
                "operation": "update",
                "ancien_nom": "Dr. Amine Ben Salem",
                "nom": "Dr. Amine Renommé",
            },
            follow_redirects=True,
        )
        self.assertIn("Dr. Amine Renommé".encode(), renamed.data)
        records = self.client.get("/records")
        self.assertIn(b"Dr. Amine Ben Salem", records.data)

        rejected_old = self.client.post(
            "/tools",
            data={
                "operation": "emit",
                "patient_id": "P0001",
                "code_acte": "C",
                "medecin": "Dr. Amine Ben Salem",
                "date_acte": "2026-11-17",
            },
            follow_redirects=True,
        )
        self.assertIn(b"r\xc3\xa9pertoire", rejected_old.data)

        self.client.post(
            "/doctors",
            data={"operation": "delete", "ancien_nom": "Dr. Amine Renommé"},
        )
        tools = self.client.get("/tools")
        self.assertNotIn(b'value="Dr. Amine Renomm\xc3\xa9"', tools.data)
        reactivated = self.client.post(
            "/doctors",
            data={"operation": "create", "nom": "Dr. Amine Renommé"},
            follow_redirects=True,
        )
        self.assertIn("Dr. Amine Renommé".encode(), reactivated.data)
        tools = self.client.get("/tools")
        self.assertIn(b'value="Dr. Amine Renomm\xc3\xa9"', tools.data)

    def test_management_pages_use_transient_dialogs_and_toast_results(self):
        patients = self.client.get("/patients")
        doctors = self.client.get("/doctors")
        self.assertIn(b"<dialog", patients.data)
        self.assertIn(b"management-dialogs.js", patients.data)
        self.assertIn(b"<dialog", doctors.data)
        self.assertIn(b"management-dialogs.js", doctors.data)
        created = self.client.post(
            "/doctors",
            data={"nom": "Dr. Toast"},
            follow_redirects=True,
        )
        self.assertIn(b"data-toast", created.data)
        self.assertIn(b"data-dismiss-toast", created.data)

    def test_tools_page_shows_service_buttons_and_dialog_forms(self):
        response = self.client.get("/tools")
        self.assertEqual(response.status_code, 200)
        for dialog_id in (
            b"verify-dialog",
            b"emit-dialog",
            b"history-dialog",
            b"compare-dialog",
        ):
            self.assertIn(dialog_id, response.data)
        self.assertEqual(response.data.count(b'class="soap-service-button"'), 4)
        self.assertIn(b"tools-dialogs.js", response.data)
        self.assertNotIn(b'class="tools-grid"', response.data)

    def test_archived_entries_stay_archived_after_database_initialization(self):
        with db.get_conn() as conn:
            conn.execute("UPDATE patients SET actif = 0 WHERE id_patient = 'P0001'")
            conn.execute("UPDATE medecins SET actif = 0 WHERE nom = 'Dr. Hammami'")
            conn.execute("UPDATE medecins SET nom = 'Dr. Renommé' WHERE nom = 'Dr. Jlassi'")

        db.init_db()

        with db.get_conn() as conn:
            patient = conn.execute(
                "SELECT actif FROM patients WHERE id_patient = 'P0001'"
            ).fetchone()
            archived_doctor = conn.execute(
                "SELECT actif FROM medecins WHERE nom = 'Dr. Hammami'"
            ).fetchone()
            old_doctor = conn.execute(
                "SELECT 1 FROM medecins WHERE nom = 'Dr. Jlassi'"
            ).fetchone()
        self.assertEqual(patient["actif"], 0)
        self.assertEqual(archived_doctor["actif"], 0)
        self.assertIsNone(old_doctor)

    def test_invalid_patient_shows_soap_fault(self):
        response = self.client.post(
            "/tools",
            data={"operation": "history", "patient_id": "P9999"},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Patient &#39;P9999&#39; introuvable", response.data)

    def test_health_endpoint(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "ok")


if __name__ == "__main__":
    unittest.main()
