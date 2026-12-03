"""Tests de la sécurité WS-Security du service SOAP (serveur réel sur un port libre)."""
import os
import tempfile
import threading
from wsgiref.simple_server import WSGIRequestHandler, make_server

import pytest
from zeep import Client
from zeep.exceptions import Fault
from zeep.wsse.username import UsernameToken

os.environ.setdefault("SOAP_DB_PATH", os.path.join(tempfile.mkdtemp(), "securite.db"))

import db  # noqa: E402
import service  # noqa: E402


class _Silencieux(WSGIRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def wsdl_url():
    db.init_db()
    serveur = make_server("127.0.0.1", 0, service.creer_application(), handler_class=_Silencieux)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{serveur.server_port}/?wsdl"
    serveur.shutdown()


def _client(url, user=None, password=None):
    wsse = UsernameToken(user, password) if user is not None else None
    return Client(url, wsse=wsse)


def test_wsdl_reste_public(wsdl_url):
    assert _client(wsdl_url).service is not None  # le WSDL se lit sans identifiants


def test_appel_sans_identifiants_est_refuse(wsdl_url):
    with pytest.raises(Fault) as exc:
        _client(wsdl_url).service.consulterHistorique("P0001")
    assert "Authentification" in exc.value.message


def test_appel_avec_mauvais_mot_de_passe_est_refuse(wsdl_url):
    with pytest.raises(Fault) as exc:
        _client(wsdl_url, service.WS_USER, "mauvais").service.consulterHistorique("P0001")
    assert "Authentification" in exc.value.message


def test_appel_avec_mauvais_utilisateur_est_refuse(wsdl_url):
    with pytest.raises(Fault) as exc:
        _client(wsdl_url, "intrus", service.WS_PASSWORD).service.consulterHistorique("P0001")
    assert "Authentification" in exc.value.message


def test_appel_avec_bons_identifiants_fonctionne(wsdl_url):
    reponse = _client(wsdl_url, service.WS_USER, service.WS_PASSWORD).service.consulterHistorique("P0001")
    assert reponse.idPatient == "P0001"
