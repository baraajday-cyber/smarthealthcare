"""
Service 1 — Dossier Patient Informatisé & Facturation Assurance (SOAP)

Service de démonstration simulant un système institutionnel / legacy interfacé avec la CNAM.
Opérations exposées :
  - ajouterPatient          : crée un patient et son dossier d'assurance
  - modifierPatient          : met à jour l'identité, les droits et l'accès
  - archiverPatient          : désactive les opérations tout en conservant l'historique
  - verifierDroitsCNAM      : vérifie les droits d'assurance pour un acte donné
  - emettreFeuilleDeSoins   : enregistre un acte et émet une feuille de soins certifiée
  - consulterHistorique     : renvoie l'historique médical certifié d'un patient
  - comparerGaranties       : compare la prise en charge de deux feuilles de soins

Le WSDL est généré automatiquement : http://localhost:8001/?wsdl
"""
import hashlib
import hmac
import io
import logging
import math
import os
import re
from datetime import date, datetime
from html import unescape
from wsgiref.simple_server import make_server

from spyne import Application, ServiceBase, rpc, Unicode, Float, Integer, Boolean, Array
from spyne.model.complex import ComplexModel
from spyne.model.fault import Fault
from spyne.protocol.soap import Soap11
from spyne.server.wsgi import WsgiApplication

import db

TNS = "urn:smart-healthcare:dossier-patient"
CLE_CERTIFICATION = os.environ.get("SOAP_SIGNING_KEY", "smart-healthcare-cle-demo")
if not CLE_CERTIFICATION:
    raise RuntimeError("SOAP_SIGNING_KEY ne peut pas être vide")

# Authentification WS-Security (UsernameToken, mot de passe en clair dans l'en-tête SOAP).
# Valeurs de démonstration : à remplacer par des variables d'environnement en production,
# et à protéger par TLS (le mot de passe circule en clair sans HTTPS).
WS_USER = os.environ.get("SOAP_WS_USER", "smart-healthcare-client")
WS_PASSWORD = os.environ.get("SOAP_WS_PASSWORD", "demo-password-change-me")
if not WS_USER or not WS_PASSWORD:
    raise RuntimeError("SOAP_WS_USER et SOAP_WS_PASSWORD ne peuvent pas être vides")


# --------------------------------------------------------------------------
# Types de données (deviennent les types XSD du WSDL)
# --------------------------------------------------------------------------
class DroitsResponse(ComplexModel):
    __namespace__ = TNS
    idPatient = Unicode
    idCnam = Unicode
    regime = Unicode
    statut = Unicode
    droitsOuverts = Boolean
    codeActe = Unicode
    tauxRemboursement = Integer
    dateFinValidite = Unicode
    motif = Unicode


class FeuilleDeSoins(ComplexModel):
    __namespace__ = TNS
    numeroFeuille = Unicode
    idPatient = Unicode
    codeActe = Unicode
    libelleActe = Unicode
    nomPatient = Unicode
    medecin = Unicode
    dateActe = Unicode
    montantTotal = Float
    tauxRemboursement = Integer
    montantRembourse = Float
    resteACharge = Float
    signature = Unicode


class HistoriqueResponse(ComplexModel):
    __namespace__ = TNS
    idPatient = Unicode
    nomComplet = Unicode
    idCnam = Unicode
    nombreActes = Integer
    totalRembourse = Float
    feuilles = Array(FeuilleDeSoins)


class ComparaisonGaranties(ComplexModel):
    __namespace__ = TNS
    idPatient = Unicode
    feuille1 = FeuilleDeSoins
    feuille2 = FeuilleDeSoins
    ecartTaux = Integer
    ecartRembourse = Float
    ecartResteACharge = Float
    meilleurePriseEnCharge = Unicode
    conclusion = Unicode


class PatientResponse(ComplexModel):
    __namespace__ = TNS
    idPatient = Unicode
    idCnam = Unicode
    prenom = Unicode
    nom = Unicode
    actif = Boolean


# --------------------------------------------------------------------------
# Fonctions internes
# --------------------------------------------------------------------------
def _erreur_client(code, message):
    """Fault SOAP côté client (donnée invalide, patient inconnu...)."""
    return Fault(faultcode=f"Client.{code}", faultstring=message)


def _parse_date(texte):
    if not texte:
        return date.today()
    try:
        return datetime.strptime(texte, "%Y-%m-%d").date()
    except ValueError:
        raise _erreur_client("DateInvalide", f"Date invalide '{texte}' (format attendu : AAAA-MM-JJ)")


def _get_patient(conn, id_patient):
    row = conn.execute("SELECT * FROM patients WHERE id_patient = ?", (id_patient,)).fetchone()
    if row is None:
        raise _erreur_client("PatientInconnu", f"Patient '{id_patient}' introuvable")
    return row


def _get_patient_for_operation(conn, id_patient):
    row = _get_patient(conn, id_patient)
    if not row["actif"]:
        raise _erreur_client("PatientArchive", f"Patient '{id_patient}' archivé : opération SOAP refusée")
    return row


def _validate_patient_data(prenom, nom, dateNaissance, regime, statut, dateFinValidite, plafondAnnuel):
    prenom = (prenom or "").strip()
    nom = (nom or "").strip()
    regime = (regime or "").strip()
    statut = (statut or "").strip().upper()
    if not prenom or not nom:
        raise _erreur_client("IdentiteInvalide", "Le prénom et le nom sont obligatoires")
    if len(prenom) > 80 or len(nom) > 80:
        raise _erreur_client("IdentiteInvalide", "Le prénom et le nom sont limités à 80 caractères")
    if regime not in db.REGIMES:
        raise _erreur_client("RegimeInvalide", "Le régime d'assurance sélectionné est invalide")
    if statut not in {"ACTIF", "SUSPENDU", "EXPIRE"}:
        raise _erreur_client("StatutInvalide", "Le statut doit être ACTIF, SUSPENDU ou EXPIRE")
    try:
        plafondAnnuel = float(plafondAnnuel)
    except (TypeError, ValueError):
        raise _erreur_client("PlafondInvalide", "Le plafond annuel doit être un nombre positif")
    if not math.isfinite(plafondAnnuel) or plafondAnnuel <= 0:
        raise _erreur_client("PlafondInvalide", "Le plafond annuel doit être un nombre positif")
    if not dateNaissance or not dateFinValidite:
        raise _erreur_client("DateInvalide", "La naissance et la fin de validité sont obligatoires")

    naissance = _parse_date(dateNaissance)
    fin_validite = _parse_date(dateFinValidite)
    if naissance > date.today():
        raise _erreur_client("DateNaissanceInvalide", "La date de naissance ne peut pas être future")
    return prenom, nom, regime, statut, naissance, fin_validite, plafondAnnuel


def _get_acte(conn, code_acte):
    row = conn.execute("SELECT * FROM actes WHERE code_acte = ?", (code_acte,)).fetchone()
    if row is None:
        raise _erreur_client("ActeInconnu", f"Acte '{code_acte}' absent de la nomenclature")
    return row


def _signer(numero, id_patient, code_acte, date_acte, montant, taux):
    """Authentifie les champs de la feuille avec HMAC-SHA-256."""
    contenu = f"{numero}|{id_patient}|{code_acte}|{date_acte}|{montant:.3f}|{taux}"
    return hmac.new(
        CLE_CERTIFICATION.encode("utf-8"),
        contenu.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _row_to_feuille(row, libelle):
    return FeuilleDeSoins(
        numeroFeuille=row["numero_feuille"],
        idPatient=row["id_patient"],
        codeActe=row["code_acte"],
        libelleActe=libelle,
        nomPatient=f"{row['patient_prenom']} {row['patient_nom']}",
        medecin=row["medecin"],
        dateActe=row["date_acte"],
        montantTotal=row["montant_total"],
        tauxRemboursement=row["taux_remb"],
        montantRembourse=row["montant_remb"],
        resteACharge=row["reste_a_charge"],
        signature=row["signature"],
    )


def _evaluer_droits(conn, patient, acte, date_acte):
    """Renvoie (droits_ouverts, assurance_row, motif)."""
    ass = conn.execute("SELECT * FROM assurances WHERE id_cnam = ?", (patient["id_cnam"],)).fetchone()
    if ass is None:
        return False, None, "Aucune couverture d'assurance trouvée"
    if ass["statut"] == "SUSPENDU":
        return False, ass, "Droits suspendus (cotisations impayées)"
    if ass["statut"] == "EXPIRE" or ass["date_fin_validite"] < date_acte.isoformat():
        return False, ass, f"Couverture expirée le {ass['date_fin_validite']}"

    debut_annee = f"{date_acte.year}-01-01"
    fin_annee = f"{date_acte.year}-12-31"
    deja = conn.execute(
        "SELECT COALESCE(SUM(montant_remb), 0) FROM feuilles_soins "
        "WHERE id_patient = ? AND date_acte >= ? AND date_acte <= ?",
        (patient["id_patient"], debut_annee, fin_annee),
    ).fetchone()[0]
    remb_prevu = acte["tarif_base"] * acte["taux_remb"] / 100
    if deja + remb_prevu > ass["plafond_annuel"]:
        return False, ass, f"Plafond annuel de {ass['plafond_annuel']:.0f} DT dépassé"
    return True, ass, "Droits ouverts"


# --------------------------------------------------------------------------
# Service SOAP
# --------------------------------------------------------------------------
class DossierPatientService(ServiceBase):

    @rpc(Unicode, Unicode, Unicode, Unicode, Unicode, Unicode, Float, _returns=PatientResponse)
    def ajouterPatient(ctx, prenom, nom, dateNaissance, regime, statut, dateFinValidite, plafondAnnuel):
        """Crée un patient et son dossier d'assurance."""
        prenom, nom, regime, statut, naissance, fin_validite, plafondAnnuel = (
            _validate_patient_data(
                prenom, nom, dateNaissance, regime, statut, dateFinValidite, plafondAnnuel
            )
        )

        with db.get_conn() as conn:
            patient_seq = 1
            while conn.execute(
                "SELECT 1 FROM patients WHERE id_patient = ?", (f"P{patient_seq:04d}",)
            ).fetchone():
                patient_seq += 1
            id_patient = f"P{patient_seq:04d}"

            cnam_numbers = []
            for row in conn.execute("SELECT id_cnam FROM patients"):
                suffix = row["id_cnam"].removeprefix("CNAM-")
                if suffix.isdigit():
                    cnam_numbers.append(int(suffix))
            cnam_seq = max(cnam_numbers, default=10458731) + 1
            id_cnam = f"CNAM-{cnam_seq}"
            while conn.execute(
                "SELECT 1 FROM patients WHERE id_cnam = ?", (id_cnam,)
            ).fetchone():
                cnam_seq += 1
                id_cnam = f"CNAM-{cnam_seq}"

            conn.execute(
                "INSERT INTO patients (id_patient, nom, prenom, date_naissance, id_cnam) "
                "VALUES (?, ?, ?, ?, ?)",
                (id_patient, nom, prenom, naissance.isoformat(), id_cnam),
            )
            conn.execute(
                "INSERT INTO assurances "
                "(id_cnam, regime, statut, date_fin_validite, plafond_annuel) "
                "VALUES (?, ?, ?, ?, ?)",
                (id_cnam, regime, statut, fin_validite.isoformat(), plafondAnnuel),
            )

        return PatientResponse(
            idPatient=id_patient,
            idCnam=id_cnam,
            prenom=prenom,
            nom=nom,
            actif=True,
        )

    @rpc(
        Unicode, Unicode, Unicode, Unicode, Unicode, Unicode, Unicode, Float, Boolean,
        _returns=PatientResponse,
    )
    def modifierPatient(
        ctx, idPatient, prenom, nom, dateNaissance, regime, statut,
        dateFinValidite, plafondAnnuel, actif,
    ):
        """Modifie l'identité et la couverture sans réécrire les feuilles historiques."""
        prenom, nom, regime, statut, naissance, fin_validite, plafondAnnuel = (
            _validate_patient_data(
                prenom, nom, dateNaissance, regime, statut, dateFinValidite, plafondAnnuel
            )
        )
        with db.get_conn() as conn:
            patient = _get_patient(conn, idPatient)
            conn.execute(
                "UPDATE patients SET prenom = ?, nom = ?, date_naissance = ?, actif = ? "
                "WHERE id_patient = ?",
                (prenom, nom, naissance.isoformat(), int(bool(actif)), idPatient),
            )
            conn.execute(
                "UPDATE assurances SET regime = ?, statut = ?, date_fin_validite = ?, "
                "plafond_annuel = ? WHERE id_cnam = ?",
                (regime, statut, fin_validite.isoformat(), plafondAnnuel, patient["id_cnam"]),
            )
        return PatientResponse(
            idPatient=idPatient,
            idCnam=patient["id_cnam"],
            prenom=prenom,
            nom=nom,
            actif=bool(actif),
        )

    @rpc(Unicode, _returns=PatientResponse)
    def archiverPatient(ctx, idPatient):
        """Archive un patient en conservant ses feuilles et son assurance."""
        with db.get_conn() as conn:
            patient = _get_patient(conn, idPatient)
            conn.execute("UPDATE patients SET actif = 0 WHERE id_patient = ?", (idPatient,))
        return PatientResponse(
            idPatient=idPatient,
            idCnam=patient["id_cnam"],
            prenom=patient["prenom"],
            nom=patient["nom"],
            actif=False,
        )

    @rpc(Unicode, Unicode, Unicode, _returns=DroitsResponse)
    def verifierDroitsCNAM(ctx, idPatient, codeActe, dateActe):
        """Vérifie les droits d'assurance d'un patient pour un acte donné."""
        jour = _parse_date(dateActe)
        with db.get_conn() as conn:
            patient = _get_patient_for_operation(conn, idPatient)
            acte = _get_acte(conn, codeActe)
            ouverts, ass, motif = _evaluer_droits(conn, patient, acte, jour)
            return DroitsResponse(
                idPatient=patient["id_patient"],
                idCnam=patient["id_cnam"],
                regime=ass["regime"] if ass else "INCONNU",
                statut=ass["statut"] if ass else "AUCUN",
                droitsOuverts=ouverts,
                codeActe=acte["code_acte"],
                tauxRemboursement=acte["taux_remb"] if ouverts else 0,
                dateFinValidite=ass["date_fin_validite"] if ass else "",
                motif=motif,
            )

    @rpc(Unicode, Unicode, Unicode, Unicode, _returns=FeuilleDeSoins)
    def emettreFeuilleDeSoins(ctx, idPatient, codeActe, medecin, dateActe):
        """Enregistre un acte médical et émet une feuille de soins certifiée."""
        jour = _parse_date(dateActe)
        if not medecin or not medecin.strip():
            raise _erreur_client("MedecinManquant", "Le nom du médecin est obligatoire")
        with db.get_conn() as conn:
            patient = _get_patient_for_operation(conn, idPatient)
            acte = _get_acte(conn, codeActe)
            if not conn.execute(
                "SELECT 1 FROM medecins WHERE nom = ? AND actif = 1", (medecin.strip(),)
            ).fetchone():
                raise _erreur_client(
                    "MedecinInconnu", "Le médecin doit être enregistré dans le répertoire"
                )
            ouverts, _, motif = _evaluer_droits(conn, patient, acte, jour)
            if not ouverts:
                raise _erreur_client("DroitsRefuses", f"Feuille de soins refusée : {motif}")

            total = acte["tarif_base"]
            taux = acte["taux_remb"]
            remb = round(total * taux / 100, 3)
            reste = round(total - remb, 3)

            seq = conn.execute("SELECT COUNT(*) FROM feuilles_soins").fetchone()[0] + 1
            numero = f"FS-{jour.year}-{seq:06d}"
            signature = _signer(numero, idPatient, codeActe, jour.isoformat(), total, taux)

            conn.execute(
                "INSERT INTO feuilles_soins "
                "(numero_feuille, id_patient, code_acte, medecin, date_acte, montant_total, "
                "taux_remb, montant_remb, reste_a_charge, signature, patient_prenom, patient_nom) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    numero, idPatient, codeActe, medecin.strip(), jour.isoformat(),
                    total, taux, remb, reste, signature, patient["prenom"], patient["nom"],
                ),
            )
            row = conn.execute("SELECT * FROM feuilles_soins WHERE numero_feuille = ?", (numero,)).fetchone()
            return _row_to_feuille(row, acte["libelle"])

    @rpc(Unicode, _returns=HistoriqueResponse)
    def consulterHistorique(ctx, idPatient):
        """Renvoie l'historique médical certifié d'un patient."""
        with db.get_conn() as conn:
            patient = _get_patient(conn, idPatient)
            rows = conn.execute(
                "SELECT f.*, a.libelle FROM feuilles_soins f "
                "JOIN actes a ON a.code_acte = f.code_acte "
                "WHERE f.id_patient = ? ORDER BY f.date_acte, f.numero_feuille",
                (idPatient,),
            ).fetchall()
            feuilles = [_row_to_feuille(r, r["libelle"]) for r in rows]
            return HistoriqueResponse(
                idPatient=patient["id_patient"],
                nomComplet=f"{patient['prenom']} {patient['nom']}",
                idCnam=patient["id_cnam"],
                nombreActes=len(feuilles),
                totalRembourse=round(sum(f.montantRembourse for f in feuilles), 3),
                feuilles=feuilles,
            )

    @rpc(Unicode, Unicode, Unicode, _returns=ComparaisonGaranties)
    def comparerGaranties(ctx, idPatient, numeroFeuille1, numeroFeuille2):
        """Compare les garanties (prise en charge) de deux feuilles de soins."""
        with db.get_conn() as conn:
            _get_patient(conn, idPatient)
            feuilles = []
            for numero in (numeroFeuille1, numeroFeuille2):
                row = conn.execute(
                    "SELECT f.*, a.libelle FROM feuilles_soins f "
                    "JOIN actes a ON a.code_acte = f.code_acte "
                    "WHERE f.numero_feuille = ? AND f.id_patient = ?",
                    (numero, idPatient),
                ).fetchone()
                if row is None:
                    raise _erreur_client(
                        "FeuilleInconnue",
                        f"Feuille '{numero}' introuvable pour le patient '{idPatient}'",
                    )
                feuilles.append(_row_to_feuille(row, row["libelle"]))
            f1, f2 = feuilles

            if f1.tauxRemboursement == f2.tauxRemboursement:
                meilleure = "EGALITE"
                conclusion = f"Les deux prises en charge ont le même taux ({f1.tauxRemboursement}%)."
            else:
                gagnante = f1 if f1.tauxRemboursement > f2.tauxRemboursement else f2
                meilleure = gagnante.numeroFeuille
                conclusion = (
                    f"{gagnante.numeroFeuille} est mieux couverte "
                    f"({gagnante.tauxRemboursement}% contre "
                    f"{min(f1.tauxRemboursement, f2.tauxRemboursement)}%)."
                )
            return ComparaisonGaranties(
                idPatient=idPatient,
                feuille1=f1,
                feuille2=f2,
                ecartTaux=f1.tauxRemboursement - f2.tauxRemboursement,
                ecartRembourse=round(f1.montantRembourse - f2.montantRembourse, 3),
                ecartResteACharge=round(f1.resteACharge - f2.resteACharge, 3),
                meilleurePriseEnCharge=meilleure,
                conclusion=conclusion,
            )


# --------------------------------------------------------------------------
# Sécurité : WS-Security UsernameToken
# --------------------------------------------------------------------------
_WSSE_USER = re.compile(rb"<(?:\w+:)?Username[^>]*>([^<]*)</(?:\w+:)?Username>")
_WSSE_PASS = re.compile(rb"<(?:\w+:)?Password[^>]*>([^<]*)</(?:\w+:)?Password>")
_FAULT_401 = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<soap11env:Envelope xmlns:soap11env="http://schemas.xmlsoap.org/soap/envelope/">'
    "<soap11env:Body><soap11env:Fault><faultcode>soap11env:Client.Authentication</faultcode>"
    "<faultstring>Authentification WS-Security requise ou invalide</faultstring>"
    "</soap11env:Fault></soap11env:Body></soap11env:Envelope>"
).encode("utf-8")


def _xml_text(raw):
    return unescape(raw.decode("utf-8", "replace")).strip()


class WsSecurityMiddleware:
    """Refuse (HTTP 401 + Fault SOAP) tout appel POST sans UsernameToken valide.

    La lecture du WSDL (GET) reste libre : les clients en ont besoin pour se configurer.
    """

    def __init__(self, app):
        self.app = app

    def __call__(self, environ, start_response):
        if environ.get("REQUEST_METHOD") != "POST":
            return self.app(environ, start_response)
        try:
            taille = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            taille = 0
        corps = environ["wsgi.input"].read(taille) if taille else b""
        user, pwd = _WSSE_USER.search(corps), _WSSE_PASS.search(corps)
        ok = bool(user and pwd)
        if ok:
            ok_user = hmac.compare_digest(_xml_text(user.group(1)).encode(), WS_USER.encode())
            ok_pass = hmac.compare_digest(_xml_text(pwd.group(1)).encode(), WS_PASSWORD.encode())
            ok = ok_user and ok_pass
        if not ok:
            logging.getLogger("smart_healthcare.soap").warning("Appel SOAP refusé : authentification invalide")
            start_response("401 Unauthorized", [
                ("Content-Type", "text/xml; charset=utf-8"),
                ("Content-Length", str(len(_FAULT_401))),
                ("WWW-Authenticate", 'WSSE realm="smart-healthcare"'),
            ])
            return [_FAULT_401]
        environ["wsgi.input"] = io.BytesIO(corps)
        return self.app(environ, start_response)


# --------------------------------------------------------------------------
# Application WSGI
# --------------------------------------------------------------------------
def creer_application():
    soap_app = Application(
        [DossierPatientService],
        tns=TNS,
        name="DossierPatientService",
        in_protocol=Soap11(validator="lxml"),
        out_protocol=Soap11(),
    )
    return WsSecurityMiddleware(WsgiApplication(soap_app))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    db.init_db()
    host = os.environ.get("SOAP_HOST", "127.0.0.1")
    port = int(os.environ.get("SOAP_PORT", "8001"))
    server = make_server(host, port, creer_application())
    print(f"Service SOAP démarré : http://{host}:{port}/   (WSDL : /?wsdl)")
    server.serve_forever()
