"""Flask web interface for the SOAP patient-record demonstration."""
import logging
import os
import re
import sqlite3
from datetime import date

import db
from flask import Flask, current_app, flash, redirect, render_template, request, session, url_for
from spyne.model.fault import Fault as SpyneFault
from zeep import Client
from zeep.wsse.username import UsernameToken
from zeep.exceptions import Fault as ZeepFault

LOG = logging.getLogger("smart_healthcare.web")


def _soap_call(operation, *args):
    soap_service = current_app.extensions.get("soap_service")
    if soap_service is None:
        client = current_app.config.get("SOAP_CLIENT")
        if client is None:
            client = Client(
                current_app.config["SOAP_WSDL_URL"],
                wsse=UsernameToken(
                    os.environ.get("SOAP_WS_USER", "smart-healthcare-client"),
                    os.environ.get("SOAP_WS_PASSWORD", "demo-password-change-me"),
                ),
            )
        soap_service = getattr(client, "service", client)
        current_app.extensions["soap_service"] = soap_service
    return getattr(soap_service, operation)(*args)


def _load_dashboard_data():
    with db.get_conn() as conn:
        patients = conn.execute(
            "SELECT p.id_patient, p.prenom, p.nom, p.id_cnam, p.date_naissance, p.actif, "
            "COALESCE(a.statut, 'INCONNU') AS statut, "
            "COALESCE(a.regime, '—') AS regime, a.date_fin_validite, a.plafond_annuel "
            "FROM patients p LEFT JOIN assurances a ON a.id_cnam = p.id_cnam "
            "ORDER BY p.id_patient"
        ).fetchall()
        acts = conn.execute(
            "SELECT code_acte, libelle, tarif_base, taux_remb FROM actes ORDER BY code_acte"
        ).fetchall()
        sheets = conn.execute(
            "SELECT f.numero_feuille, f.id_patient, "
            "COALESCE(f.patient_prenom, p.prenom) AS prenom, "
            "COALESCE(f.patient_nom, p.nom) AS nom, f.code_acte, "
            "a.libelle AS libelle_acte, f.medecin, f.date_acte, f.montant_total, "
            "f.taux_remb, f.montant_remb, f.reste_a_charge "
            "FROM feuilles_soins f JOIN patients p ON p.id_patient = f.id_patient "
            "JOIN actes a ON a.code_acte = f.code_acte "
            "ORDER BY f.date_acte DESC, f.numero_feuille DESC"
        ).fetchall()
    return patients, acts, sheets


def _serialize_sheet(sheet):
    return {
        "numero": sheet.numeroFeuille,
        "patient": sheet.idPatient,
        "acte": sheet.codeActe,
        "libelle": sheet.libelleActe,
        "medecin": sheet.medecin,
        "date": sheet.dateActe,
        "total": sheet.montantTotal,
        "taux": sheet.tauxRemboursement,
        "rembourse": sheet.montantRembourse,
        "reste": sheet.resteACharge,
        "signature": sheet.signature,
    }


def _soap_array_items(value, item_name):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    items = getattr(value, item_name, None)
    if isinstance(items, (list, tuple)):
        return list(items)
    if items is not None:
        return [items]
    raise TypeError(f"Réponse SOAP invalide : tableau {item_name} attendu")


def _load_doctors(active_only=False):
    with db.get_conn() as conn:
        query = "SELECT nom, actif, specialite, telephone, email FROM medecins"
        if active_only:
            query += " WHERE actif = 1"
        return conn.execute(query + " ORDER BY nom COLLATE NOCASE").fetchall()


def _load_doctor_patient_groups():
    with db.get_conn() as conn:
        rows = conn.execute(
            "SELECT f.medecin, f.id_patient, "
            "COALESCE(f.patient_prenom, p.prenom) AS prenom, "
            "COALESCE(f.patient_nom, p.nom) AS nom, p.actif AS patient_actif, "
            "COUNT(*) AS sheet_count, MAX(f.date_acte) AS last_visit "
            "FROM feuilles_soins f JOIN patients p ON p.id_patient = f.id_patient "
            "GROUP BY f.medecin, f.id_patient, prenom, nom, p.actif "
            "ORDER BY f.medecin COLLATE NOCASE, prenom COLLATE NOCASE, nom COLLATE NOCASE"
        ).fetchall()
    groups = {}
    for row in rows:
        groups.setdefault(row["medecin"], []).append(row)
    return groups


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SOAP_UI_SECRET_KEY", "clair-sante-demo-only"),
        SOAP_WSDL_URL=os.environ.get("SOAP_WSDL_URL", "http://127.0.0.1:8001/?wsdl"),
        SOAP_CLIENT=None,
    )
    if test_config:
        app.config.update(test_config)

    @app.get("/")
    def dashboard():
        patients, acts, sheets = _load_dashboard_data()
        return render_template(
            "dashboard.html",
            patients=patients,
            acts=acts,
            sheets=sheets[:6],
            active_count=sum(patient["actif"] and patient["statut"] == "ACTIF" for patient in patients),
            reimbursed_total=sum(sheet["montant_remb"] for sheet in sheets),
            today=date.today().isoformat(),
        )

    @app.route("/patients", methods=["GET", "POST"])
    def patients_page():
        if request.method == "POST":
            try:
                operation = request.form.get("operation", "create")
                if operation == "archive":
                    patient = _soap_call("archiverPatient", request.form.get("id_patient", ""))
                    message = (
                        f"{patient.prenom} {patient.nom} est archivé. Son historique est conservé "
                        "et les opérations SOAP sont désactivées."
                    )
                elif operation in {"create", "update"}:
                    plafond = float(request.form.get("plafond_annuel", ""))
                    fields = (
                        request.form.get("prenom", ""),
                        request.form.get("nom", ""),
                        request.form.get("date_naissance", ""),
                        request.form.get("regime", ""),
                        request.form.get("statut", ""),
                        request.form.get("date_fin_validite", ""),
                        plafond,
                    )
                    if operation == "create":
                        patient = _soap_call("ajouterPatient", *fields)
                        message = (
                            f"Patient ajouté : {patient.prenom} {patient.nom} "
                            f"({patient.idPatient})."
                        )
                    else:
                        patient = _soap_call(
                            "modifierPatient",
                            request.form.get("id_patient", ""),
                            *fields,
                            request.form.get("actif") == "1",
                        )
                        message = (
                            f"Fiche de {patient.prenom} {patient.nom} modifiée. "
                            "Les feuilles déjà émises gardent leurs montants et leur signature."
                        )
                else:
                    raise ValueError("Action patient inconnue.")
                flash(message, "success")
            except (SpyneFault, ZeepFault, ValueError) as exc:
                message = (
                    getattr(exc, "message", None)
                    or getattr(exc, "faultstring", None)
                    or str(exc)
                )
                flash(message, "error")
            return redirect(url_for("patients_page"))

        patients, _, _ = _load_dashboard_data()
        return render_template(
            "patients.html",
            patients=patients,
            regimes=db.REGIMES,
            today=date.today().isoformat(),
            default_valid_until=f"{date.today().year + 1}-12-31",
        )

    @app.route("/doctors", methods=["GET", "POST"])
    def doctors_page():
        if request.method == "POST":
            operation = request.form.get("operation", "create")
            name = request.form.get("nom", "").strip()
            old_name = request.form.get("ancien_nom", "").strip()
            specialty = request.form.get("specialite", "").strip()
            phone = request.form.get("telephone", "").strip()
            email = request.form.get("email", "").strip()
            try:
                if operation == "delete":
                    with db.get_conn() as conn:
                        cursor = conn.execute(
                            "UPDATE medecins SET actif = 0 WHERE nom = ? AND actif = 1",
                            (old_name,),
                        )
                        if not cursor.rowcount:
                            raise ValueError("Médecin introuvable ou déjà retiré du répertoire.")
                    flash(
                        f"{old_name} retiré du répertoire. Les anciennes feuilles conservent "
                        "le nom enregistré ; les prochaines émissions ne pourront plus le choisir.",
                        "success",
                    )
                elif operation in {"create", "update"}:
                    if not name or len(name) > 120:
                        raise ValueError("Le nom du médecin est obligatoire (120 caractères maximum).")
                    if len(specialty) > 100:
                        raise ValueError("La spécialité est limitée à 100 caractères.")
                    if len(phone) > 30:
                        raise ValueError("Le téléphone est limité à 30 caractères.")
                    if len(email) > 254 or (email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)):
                        raise ValueError("L’adresse e-mail est invalide.")
                    with db.get_conn() as conn:
                        if operation == "create":
                            existing = conn.execute(
                                "SELECT actif FROM medecins WHERE nom = ?", (name,)
                            ).fetchone()
                            if existing and existing["actif"]:
                                raise ValueError("Ce médecin est déjà actif dans le répertoire.")
                            if existing:
                                conn.execute(
                                    "UPDATE medecins SET actif = 1, specialite = ?, telephone = ?, "
                                    "email = ? WHERE nom = ?",
                                    (specialty, phone, email, name),
                                )
                                message = f"Médecin réactivé : {name}."
                            else:
                                conn.execute(
                                    "INSERT INTO medecins (nom, specialite, telephone, email) "
                                    "VALUES (?, ?, ?, ?)",
                                    (name, specialty, phone, email),
                                )
                                message = f"Médecin ajouté : {name}."
                        else:
                            cursor = conn.execute(
                                "UPDATE medecins SET nom = ?, actif = 1, specialite = ?, "
                                "telephone = ?, email = ? WHERE nom = ?",
                                (name, specialty, phone, email, old_name),
                            )
                            if not cursor.rowcount:
                                raise ValueError("Médecin introuvable dans le répertoire.")
                            message = f"Fiche du médecin {name} enregistrée."
                    flash(message, "success")
                else:
                    raise ValueError("Action médecin inconnue.")
            except sqlite3.IntegrityError:
                flash("Ce nom de médecin existe déjà dans le répertoire.", "error")
            except ValueError as exc:
                flash(str(exc), "error")
            return redirect(url_for("doctors_page"))

        doctors = _load_doctors()
        patient_groups = _load_doctor_patient_groups()
        return render_template(
            "doctors.html",
            doctors=doctors,
            patient_groups=patient_groups,
            historical_doctors=sorted(
                set(patient_groups) - {doctor["nom"] for doctor in doctors},
                key=str.casefold,
            ),
        )

    @app.get("/records")
    def records_page():
        patients, _, sheets = _load_dashboard_data()
        return render_template("records.html", sheets=sheets, patients=patients)

    @app.route("/tools", methods=["GET", "POST"])
    def tools_page():
        all_patients, acts, sheets = _load_dashboard_data()
        patients = [patient for patient in all_patients if patient["actif"]]
        result = session.pop("tool_result", None)
        form_state = session.pop("tool_form", {})
        if request.method == "POST":
            operation = request.form.get("operation", "")
            patient_id = request.form.get("patient_id", "")
            form_state = request.form.to_dict()
            try:
                if operation == "verify":
                    response = _soap_call(
                        "verifierDroitsCNAM",
                        patient_id,
                        request.form.get("code_acte", ""),
                        request.form.get("date_acte", ""),
                    )
                    if response.droitsOuverts:
                        result_state = "success"
                        result_title = "Droits ouverts"
                    elif response.statut == "SUSPENDU":
                        result_state = "warning"
                        result_title = "Droits suspendus"
                    else:
                        result_state = "denied"
                        result_title = "Droits fermés"
                    result = {
                        "type": "verify",
                        "state": result_state,
                        "title": result_title,
                        "data": {
                            "open": response.droitsOuverts,
                            "motif": response.motif,
                            "rate": response.tauxRemboursement,
                            "valid_until": response.dateFinValidite,
                            "status": response.statut,
                        },
                    }
                elif operation == "emit":
                    medecin = request.form.get("medecin", "").strip()
                    with db.get_conn() as conn:
                        doctor_exists = conn.execute(
                            "SELECT 1 FROM medecins WHERE nom = ? AND actif = 1", (medecin,)
                        ).fetchone()
                    if not doctor_exists:
                        raise ValueError("Choisissez un médecin présent dans le répertoire.")
                    response = _soap_call(
                        "emettreFeuilleDeSoins",
                        patient_id,
                        request.form.get("code_acte", ""),
                        medecin,
                        request.form.get("date_acte", ""),
                    )
                    result = {
                        "type": "emit",
                        "state": "success",
                        "title": "Feuille émise",
                        "data": {
                            **_serialize_sheet(response),
                            "patient_id": response.idPatient,
                        },
                    }
                elif operation == "history":
                    response = _soap_call("consulterHistorique", patient_id)
                    result = {
                        "type": "history",
                        "state": "info",
                        "title": "Historique chargé",
                        "data": {
                            "name": response.nomComplet,
                            "count": response.nombreActes,
                            "total": response.totalRembourse,
                            "sheets": [
                                _serialize_sheet(sheet)
                                for sheet in _soap_array_items(response.feuilles, "FeuilleDeSoins")
                            ],
                        },
                    }
                elif operation == "compare":
                    response = _soap_call(
                        "comparerGaranties",
                        patient_id,
                        request.form.get("sheet_one", ""),
                        request.form.get("sheet_two", ""),
                    )
                    result = {
                        "type": "compare",
                        "state": "info",
                        "title": "Comparaison terminée",
                        "data": {
                            "conclusion": response.conclusion,
                            "rate_difference": response.ecartTaux,
                            "reimbursement_difference": response.ecartRembourse,
                            "best": response.meilleurePriseEnCharge,
                            "sheets": [
                                _serialize_sheet(response.feuille1),
                                _serialize_sheet(response.feuille2),
                            ],
                        },
                    }
                else:
                    raise ValueError("Opération inconnue.")
                session["tool_result"] = result
                session["tool_form"] = form_state
            except (SpyneFault, ZeepFault) as exc:
                message = (
                    getattr(exc, "message", None)
                    or getattr(exc, "faultstring", None)
                    or str(exc)
                )
                flash(message, "error")
                session["tool_form"] = form_state
            except ValueError as exc:
                flash(str(exc), "error")
                session["tool_form"] = form_state
            except Exception:
                LOG.exception("Échec du traitement d'un outil SOAP")
                flash("La requête a échoué. Vérifiez les données envoyées.", "error")
                session["tool_form"] = form_state
            return redirect(url_for("tools_page"))

        return render_template(
            "tools.html",
            patients=patients,
            acts=acts,
            sheets=sheets,
            doctors=_load_doctors(active_only=True),
            today=date.today().isoformat(),
            result=result,
            form_state=form_state,
            wsdl_url=app.config["SOAP_WSDL_URL"],
        )

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "ClairSante Flask"}

    @app.errorhandler(500)
    def internal_error(_error):
        LOG.exception("Erreur interne de l'interface Flask")
        return render_template("error.html"), 500

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    db.init_db()
    app = create_app()
    host = os.environ.get("SOAP_UI_HOST", "127.0.0.1")
    port = int(os.environ.get("SOAP_UI_PORT", "5000"))
    app.run(host=host, port=port, debug=False)
