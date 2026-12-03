import http.client

conn = http.client.HTTPConnection("127.0.0.1", 8001, timeout=5)
conn.request("GET", "/?wsdl", headers={"Host": "soap:8001"})
d = conn.getresponse().read().decode()
import re

print("locations:", re.findall(r"location=['\"]([^'\"]+)['\"]", d))
