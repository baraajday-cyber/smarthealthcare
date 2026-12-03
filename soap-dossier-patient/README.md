# Service 1 — Dossier Patient & Assurance (SOAP)

Service SOAP de démonstration et application web Flask ClairSanté pour le dossier patient.
Le service SOAP écoute sur le port **8001** et l'interface web Flask sur le port **5000**.

## Prérequis
**Python 3.11** (spyne 2.14 ne fonctionne pas avec Python 3.12+).

## Lancer sous Windows (PowerShell)
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python db.py
python service.py
```

Dans ce premier terminal, le service SOAP démarre sur `http://127.0.0.1:8001/`.
Ouvrez un **deuxième terminal PowerShell** dans le même dossier, activez
l'environnement puis lancez :

```powershell
.\.venv\Scripts\Activate.ps1
python web_ui.py
```

Ouvrez l'interface Flask sur `http://127.0.0.1:5000/`. Ses pages séparées sont
`/` (tableau de bord), `/patients`, `/records` (feuilles de soins) et `/tools`
(vérification, émission, historique et comparaison), ainsi que `/doctors` (répertoire des médecins). Les pages Patients et Médecins proposent
des dialogues temporaires pour créer ou modifier une entrée. Les messages de
résultat apparaissent sous forme de notifications qui se ferment automatiquement.
La page Outils SOAP présente chaque opération sous forme de grand bouton ; son
formulaire s’ouvre dans une fenêtre dédiée et le résultat détaillé remplace la
liste des services jusqu’au retour à cette page.
Le profil médecin comprend le nom, la spécialité, ainsi que le téléphone et
l’e-mail (facultatifs). Le bouton « Voir les patients » dans le répertoire ouvre
la liste des patients et leurs informations de consultation, calculées à partir
des feuilles de soins réellement émises ; un patient peut donc apparaître auprès
de plusieurs médecins. Un changement de nom conserve l’accès à l’historique
sous l’ancien nom.
L’archivage d’un patient conserve ses feuilles mais bloque les vérifications et
émissions SOAP ; il peut être réactivé depuis sa fiche. Les changements
d’identité ou de couverture s’appliquent aux prochaines opérations et ne
réécrivent pas les feuilles déjà signées. Retirer ou renommer un médecin ne
change pas les feuilles historiques ; le service SOAP refuse un médecin retiré
pour toute nouvelle émission. Le contrat SOAP reste sur
`http://127.0.0.1:8001/?wsdl`.

Dans un troisième terminal, activez l'environnement pour lancer les tests.
Gardez le service SOAP actif pour `python test_soap.py`. Ces tests SOAP ajoutent
des feuilles de démonstration à la base active. Les tests Flask se lancent avec
`python -m unittest test_web_ui.py` et utilisent une base SQLite temporaire
isolée.

Si PowerShell bloque l'activation, utilisez directement
`.venv\Scripts\python.exe` à la place de `python`.

## Lancer sous Linux ou macOS
```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python db.py
python service.py
```

Dans un deuxième terminal, activez l'environnement et lancez `python web_ui.py`.
Ouvrez `http://127.0.0.1:5000/` pour l'interface ou
`http://127.0.0.1:8001/?wsdl` pour le contrat SOAP. Dans un troisième terminal,
activez l'environnement et lancez `python test_soap.py` ou
`python -m unittest test_web_ui.py`.

> **Attention :** `python db.py` réinitialise la base et supprime les feuilles de
> soins existantes. Faites une sauvegarde avant de l'utiliser sur une base à
> conserver. Évitez de lancer les tests SOAP sur une base dont les données sont
> à conserver.

Le serveur est destiné aux démonstrations locales et n'active aucune
authentification. Ne l'exposez pas sur un réseau ni à Internet avec des données
réelles. La signature utilise HMAC-SHA-256 ; pour une clé personnalisée, définissez
la variable d'environnement `SOAP_SIGNING_KEY` avant de démarrer le service.
La clé par défaut est uniquement prévue pour la démonstration.

Le serveur SOAP peut être lancé seul avec `python service.py` si l'interface
Flask n'est pas nécessaire.

## Opérations
| Opération | Entrées | Sortie |
|---|---|---|
| `ajouterPatient` | prénom, nom, dateNaissance, régime, statut, dateFinValidité, plafondAnnuel | patient et identifiants générés |
| `modifierPatient` | identifiant, identité, assurance, actif | dossier mis à jour sans modifier les anciennes feuilles |
| `archiverPatient` | identifiant patient | patient archivé ; historique conservé |
| `verifierDroitsCNAM` | idPatient, codeActe, dateActe | droits ouverts, taux, motif |
| `emettreFeuilleDeSoins` | idPatient, codeActe, medecin, dateActe | feuille de soins signée (HMAC-SHA-256) |
| `consulterHistorique` | idPatient | liste des feuilles + total remboursé |
| `comparerGaranties` | idPatient, numeroFeuille1, numeroFeuille2 | écarts + meilleure prise en charge |

## Patients de test
| id | Nom | Statut assurance |
|---|---|---|
| P0001 | Amira Ben Salah | ACTIF |
| P0002 | Karim Trabelsi | ACTIF (plafond 4000 DT) |
| P0003 | Sana Gharbi | SUSPENDU |
| P0004 | Youssef Mansouri | EXPIRE |

## Actes (lettres-clés)
C, CS, K, Z, B, AMI, URG — taux de remboursement 80 % ou 50 %.
Le répertoire des médecins est conservé dans la base locale ; les médecins
associés aux feuilles déjà enregistrées sont repris automatiquement. Une entrée
retirée est archivée plutôt que supprimée afin de préserver les traces et peut
être réactivée.
