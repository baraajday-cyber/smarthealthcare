import os
from zeep import Client
from zeep.wsse.username import UsernameToken

c = Client(
    "http://soap:8001/?wsdl",
    wsse=UsernameToken("smart-healthcare-client", "demo-password-change-me"),
)
try:
    r = c.service.verifierDroitsCNAM("P0001", "URG", "2026-12-03")
    print("OK:", r)
except Exception as e:
    print("ECHEC:", type(e).__name__, e)
