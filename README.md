<<<<<<< HEAD
# Smart Healthcare — plateforme multi-protocoles

Prototype pédagogique répondant au cahier des charges : quatre microservices
indépendants et une API Gateway. L’interface historique ClairSanté reste l’accueil ;
les services complémentaires sont accessibles depuis sa navigation. Toutes les
données fournies sont fictives.

## Architecture

| Composant | Protocole | Responsabilités | Port local |
|---|---|---|---:|
| `soap-dossier-patient` | SOAP 1.1 | Dossier CNAM, contrôle des droits, feuilles certifiées, historique et comparaison | 8001 |
| `services/portal-rest` | REST / JSON | Profils patients, prescriptions, créneaux et CRUD des rendez-vous | 8100 |
| `services/dashboard-graphql` | GraphQL | Fiche médicale composée, filtres et enregistrement des constantes/alertes | 8200 |
| `services/telemetry-grpc` | gRPC | Flux biométrique bidirectionnel et détection de seuils critiques | 50051 |
| `api-gateway` | HTTP / JSON | Client Web unifié, proxy REST et orchestration métier | 8080 |
| `legacy-ui` | Flask | Interface ClairSanté historique | 5000 |

La page « Rendez-vous & suivi » reprend le parcours de « Outils SOAP » :
boutons de fonctions, formulaire en fenêtre modale, puis résultat détaillé après
validation.

Workflow d’urgence : mesure envoyée au service gRPC → détection d’une alerte →
vérification de couverture SOAP → réservation d’un créneau REST → mise à jour et
lecture de la fiche GraphQL consolidée.

## Flux d’architecture

```mermaid
flowchart LR
  Client[Client Web] --> GW[API Gateway :8080]
  GW -->|SOAP| SOAP[Dossier patient :8001]
  GW -->|REST| REST[Portail patient :8100]
  GW -->|GraphQL| GQL[Tableau médical :8200]
  GW -->|gRPC| GRPC[Télémétrie :50051]
  Sensor[Capteur virtuel] --> GRPC
```

## Routes de la Gateway

| Route | Service | Rôle |
|---|---|---|
| `POST /api/soap/verify` | SOAP | Droits d’assurance |
| `POST /api/soap/emit` | SOAP | Feuille de soins |
| `GET /api/soap/history/{patient}` | SOAP | Historique certifié |
| `POST /api/soap/compare` | SOAP | Comparaison de deux feuilles |
| `/api/portal/*` | REST | Patients, créneaux, rendez-vous, prescriptions |
| `GET /api/dashboard` | GraphQL | Dossiers filtrés par service, pathologie, risque |
| `POST /api/workflow/alert` | gRPC → SOAP → REST → GraphQL | Prise en charge d’une alerte |

Le client web (`/services`) appelle uniquement ces routes : droits, feuilles de
soins, historique, rendez-vous, profil, prescriptions, dossier médical et surveillance.

## Démarrage avec Docker

Depuis la racine de ce dossier :

```powershell
docker compose up --build
```

Ouvrir ensuite `http://127.0.0.1:5000` pour retrouver l’interface ClairSanté
historique. Le lien « Rendez-vous & suivi » ouvre les services complémentaires.
`http://127.0.0.1:8080` redirige aussi vers l’interface historique. Les services
sont publiés uniquement sur la boucle locale ; le navigateur accède aux API via le
Gateway. Le WSDL reste
consultable sur `http://127.0.0.1:8001/?wsdl`, l’OpenAPI REST sur
`http://127.0.0.1:8100/docs` et l’interface GraphQL sur
`http://127.0.0.1:8200/graphql`.

Arrêt : `docker compose down`. Les données SOAP et REST de démonstration sont
persistées dans des volumes Docker dédiés ; GraphQL utilise des données fictives
en mémoire, réinitialisées au redémarrage.

## Vérification et capteur virtuel

Installer les dépendances de développement dans l’environnement Python du projet,
puis lancer les tests ciblés :

```powershell
python -m pip install -r requirements-test.txt
python -m pytest -q
```

Le test SOAP `soap-dossier-patient/test_soap.py` est un script d’intégration
manuel, exclu de la collecte pytest : il exige un serveur actif et écrit dans sa
base configurée. Les tests de l’interface SOAP utilisent une base SQLite temporaire.

Le capteur gRPC peut être lancé quand le service tourne :

```powershell
.\soap-dossier-patient\.venv\Scripts\python.exe .\services\telemetry-grpc\sensor.py --scenario critical --count 3
```

Pour le scénario normal, remplacer `critical` par `normal`. Options disponibles :
`--patient-id`, `--count`, `--interval` et `--target`.

## Contrats techniques

- WSDL SOAP : `docs/dossier_patient.wsdl` (et endpoint `/?wsdl` du service).
- OpenAPI REST : `docs/openapi-rest.json` (et endpoint `/openapi.json` du service).
- SDL GraphQL : `docs/dashboard.graphql` (copie de `services/dashboard-graphql/schema.graphql`).
- Contrat gRPC : `docs/telemetry.proto` (copie de `services/telemetry-grpc/telemetry.proto`).
- API Gateway : OpenAPI généré automatiquement sur `http://127.0.0.1:8080/docs`.

Les services exposent aussi `/health` (sauf gRPC, qui écoute sur son port HTTP/2).
Les routes documentées par OpenAPI permettent le CRUD des patients et rendez-vous,
la recherche de créneaux et la consultation des prescriptions.

## Sécurité du service SOAP (WS-Security)

Le service SOAP est protégé par une authentification **WS-Security UsernameToken** :
tout appel d'opération sans identifiants valides reçoit HTTP 401 et un Fault SOAP
`Client.Authentication`. Seule la lecture du WSDL (`GET /?wsdl`) reste libre, car les
clients en ont besoin pour se configurer. Les feuilles de soins sont en plus signées
(HMAC-SHA-256).

- Variables d'environnement : `SOAP_WS_USER` et `SOAP_WS_PASSWORD` (valeurs de démonstration par défaut,
  à changer ; `docker compose` les transmet au service SOAP, à l'interface Flask et à la passerelle).
- Clients authentifiés : API Gateway, interface Flask (`web_ui.py`), script `test_soap.py`.
- Le mot de passe circule en clair dans l'en-tête SOAP : en production, ajouter TLS (HTTPS) devant le service.
- Tests : `soap-dossier-patient/test_security.py` (sans identifiants, mauvais mot de passe, mauvais utilisateur, bons identifiants).

## Prise en charge dans le workflow d'urgence

`POST /api/workflow/alert` interroge `verifierDroitsCNAM` (acte URG) et renvoie le champ
`prise_en_charge` : `VALIDEE` si les droits sont ouverts, `A_REGULARISER` sinon. Le créneau d'urgence
est réservé dans les deux cas (la sécurité du patient passe avant l'administratif).

## Limites importantes

Il s’agit d’une démonstration locale, sans authentification des utilisateurs finaux (seul le service SOAP exige des identifiants
WS-Security) ni autorisation par rôle. Ne pas l’exposer à Internet ni l’utiliser avec des données ou des
décisions médicales réelles. Les dossiers GraphQL et seuils biométriques sont
des exemples de démonstration, pas un dossier patient de production.
=======
>>>>>>> aae10bf0fb6cc53da956fa766d9fad4123854368
# smarthealthcare
