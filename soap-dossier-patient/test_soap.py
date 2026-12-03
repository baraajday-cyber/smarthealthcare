"""
Tests du service SOAP avec un vrai client SOAP (zeep).
Lancer le serveur d'abord :  python service.py
Puis :                       python test_soap.py
"""
import hashlib
import hmac
import os
import sys
from zeep import Client
from zeep.wsse.username import UsernameToken
from zeep.exceptions import Fault

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8001/?wsdl"
client = Client(URL, wsse=UsernameToken(
    os.environ.get("SOAP_WS_USER", "smart-healthcare-client"),
    os.environ.get("SOAP_WS_PASSWORD", "demo-password-change-me"),
))
svc = client.service

ok, ko = 0, 0


def check(nom, condition, detail=""):
    global ok, ko
    if condition:
        ok += 1
        print(f"  [OK] {nom}")
    else:
        ko += 1
        print(f"  [ECHEC] {nom} {detail}")


def attend_fault(nom, fonction, mot_cle):
    global ok, ko
    try:
        fonction()
        ko += 1
        print(f"  [ECHEC] {nom} : aucune erreur levée")
    except Fault as f:
        if mot_cle.lower() in (f.message or "").lower() or mot_cle.lower() in str(f.code).lower():
            ok += 1
            print(f"  [OK] {nom} -> {f.code} : {f.message}")
        else:
            ko += 1
            print(f"  [ECHEC] {nom} : Fault inattendue {f.code} / {f.message}")


print("\n1) verifierDroitsCNAM")
r = svc.verifierDroitsCNAM("P0001", "CS", "2026-11-04")
check("patient actif -> droits ouverts", r.droitsOuverts is True)
check("taux consultation spécialiste = 80%", r.tauxRemboursement == 80)
r = svc.verifierDroitsCNAM("P0001", "Z", "2026-11-04")
check("radiologie (Z) -> taux 50%", r.tauxRemboursement == 50)
r = svc.verifierDroitsCNAM("P0003", "C", "2026-11-04")
check("patient suspendu -> droits fermés", r.droitsOuverts is False and "suspendus" in r.motif.lower())
r = svc.verifierDroitsCNAM("P0004", "C", "2026-11-04")
check("patient expiré -> droits fermés", r.droitsOuverts is False and "expir" in r.motif.lower())
attend_fault("patient inconnu", lambda: svc.verifierDroitsCNAM("P9999", "C", "2026-11-04"), "PatientInconnu")
attend_fault("acte inconnu", lambda: svc.verifierDroitsCNAM("P0001", "XYZ", "2026-11-04"), "ActeInconnu")
attend_fault("date invalide", lambda: svc.verifierDroitsCNAM("P0001", "C", "04/11/2026"), "DateInvalide")

print("\n2) emettreFeuilleDeSoins")
f1 = svc.emettreFeuilleDeSoins("P0001", "CS", "Dr. Hammami", "2026-11-04")
check("numéro de feuille généré", f1.numeroFeuille.startswith("FS-2026-"))
check("montant 60 DT, remboursé 48 DT, reste 12 DT",
      (f1.montantTotal, f1.montantRembourse, f1.resteACharge) == (60.0, 48.0, 12.0))
cle = os.environ.get("SOAP_SIGNING_KEY", "smart-healthcare-cle-demo")
contenu = (
    f"{f1.numeroFeuille}|{f1.idPatient}|{f1.codeActe}|{f1.dateActe}|"
    f"{f1.montantTotal:.3f}|{f1.tauxRemboursement}"
)
signature_attendue = hmac.new(
    cle.encode("utf-8"), contenu.encode("utf-8"), hashlib.sha256
).hexdigest()
check(
    "signature HMAC-SHA-256 valide (64 caractères)",
    len(f1.signature) == 64 and hmac.compare_digest(f1.signature, signature_attendue),
)
f2 = svc.emettreFeuilleDeSoins("P0001", "Z", "Dr. Jlassi", "2026-11-05")
check("radiologie : remboursé 45 DT (50% de 90)", f2.montantRembourse == 45.0)
attend_fault("patient suspendu refusé", lambda: svc.emettreFeuilleDeSoins("P0003", "C", "Dr. X", "2026-11-04"), "DroitsRefuses")
attend_fault("médecin manquant", lambda: svc.emettreFeuilleDeSoins("P0001", "C", "", "2026-11-04"), "MedecinManquant")

print("\n3) consulterHistorique")
h = svc.consulterHistorique("P0001")
check("2 actes dans l'historique", h.nombreActes == 2)
check("total remboursé = 93 DT", h.totalRembourse == 93.0)
check("nom complet", h.nomComplet == "Amira Ben Salah")
h0 = svc.consulterHistorique("P0002")
check("patient sans acte -> historique vide", h0.nombreActes == 0)

print("\n4) comparerGaranties")
c = svc.comparerGaranties("P0001", f1.numeroFeuille, f2.numeroFeuille)
check("écart de taux = +30 points", c.ecartTaux == 30)
check("meilleure prise en charge = feuille 1", c.meilleurePriseEnCharge == f1.numeroFeuille)
c2 = svc.comparerGaranties("P0001", f1.numeroFeuille, f1.numeroFeuille)
check("même feuille -> égalité", c2.meilleurePriseEnCharge == "EGALITE")
attend_fault("feuille d'un autre patient", lambda: svc.comparerGaranties("P0002", f1.numeroFeuille, f2.numeroFeuille), "FeuilleInconnue")

print("\n5) plafond annuel par année civile (P0002 : 4000 DT)")
emises, refus = 0, None
for _ in range(30):  # chaque acte K = 200 DT remboursés -> 20 actes = 4000 DT
    try:
        svc.emettreFeuilleDeSoins("P0002", "K", "Dr. Chirurgien", "2026-11-06")
        emises += 1
    except Fault as f:
        refus = f.message
        break
check("20 actes acceptés avant le plafond", emises == 20, f"(obtenu : {emises})")
check("le 21e acte est refusé pour plafond", refus is not None and "plafond" in refus.lower(), f"({refus})")
# Le plafond est calculé par ANNÉE CIVILE : les années voisines ne doivent pas compter.
r = svc.verifierDroitsCNAM("P0002", "K", "2027-03-01")
check("plafond 2026 atteint -> l'année 2027 reste ouverte", r.droitsOuverts is True, f"({r.motif})")
r = svc.verifierDroitsCNAM("P0002", "K", "2025-06-01")
check("plafond 2026 atteint -> l'année 2025 reste ouverte", r.droitsOuverts is True, f"({r.motif})")

print(f"\nRésultat : {ok} réussis, {ko} échecs")
sys.exit(1 if ko else 0)
