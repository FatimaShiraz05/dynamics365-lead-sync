"""A FAKE Dataverse Web API for tests and the demo. It is not Microsoft code and not a real Dynamics 365.

It copies only the parts the sync uses: the client-credentials token endpoint, and on /api/data/v9.2/leads
a GET with an emailaddress1 filter, POST (create) and PATCH (update). It can also answer with an error
on purpose (fail_next) to test retries.
"""
import json
import re
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

LEAD_FIELDS = {"firstname", "lastname", "emailaddress1", "mobilephone", "companyname", "subject",
               "description", "leadsourcecode"}
SECRET = "demo-secret"


class FakeDataverse:
    def __init__(self, host="127.0.0.1", port=0):
        self.leads = {}
        self.tokens = set()
        self.fail_next = []     # e.g. [429, 500] -> next two API calls get those codes
        self.log = []           # (method, path) of every API call
        self.server = ThreadingHTTPServer((host, port), self._handler())
        self.url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{self.server.server_port}"
        self.token_url = self.url + "/token"

    def add_lead(self, **fields):
        lead_id = str(uuid.uuid4())
        self.leads[lead_id] = {"leadid": lead_id, **fields}
        return lead_id

    def by_email(self, email):
        return next((lead for lead in self.leads.values() if lead.get("emailaddress1") == email), None)

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()

    def _handler(self):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code, body=None, headers=None):
                data = json.dumps(body).encode() if body is not None else b""
                self.send_response(code)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                if body is not None:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _body(self):
                n = int(self.headers.get("Content-Length") or 0)
                return self.rfile.read(n) if n else b""

            def _api_ok(self):
                fake.log.append((self.command, self.path))
                auth = self.headers.get("Authorization", "")
                if auth[7:] not in fake.tokens:
                    self._send(401, {"error": {"message": "Unauthorized"}})
                    return False
                if fake.fail_next:
                    code = fake.fail_next.pop(0)
                    self._send(code, {"error": {"message": "Fake failure"}}, {"Retry-After": "0"})
                    return False
                return True

            def _check_fields(self, fields):
                bad = [k for k in fields if k not in LEAD_FIELDS]
                if bad:
                    self._send(400, {"error": {"message": f"Invalid property '{bad[0]}' on lead."}})
                    return False
                return True

            def do_POST(self):
                path = urlparse(self.path).path
                if path == "/token":
                    form = parse_qs(self._body().decode())
                    bad_secret = form.get("client_secret", [""])[0] != SECRET
                    if bad_secret or form.get("grant_type", [""])[0] != "client_credentials":
                        return self._send(401, {"error": "invalid_client"})
                    token = uuid.uuid4().hex
                    fake.tokens.add(token)
                    return self._send(200, {"access_token": token, "token_type": "Bearer", "expires_in": 3599})
                if path != "/api/data/v9.2/leads" or not self._api_ok():
                    if path == "/api/data/v9.2/leads":
                        return None
                    return self._send(404, {"error": {"message": "Not found"}})
                fields = json.loads(self._body() or b"{}")
                if not self._check_fields(fields):
                    return None
                lead_id = fake.add_lead(**fields)
                self._send(204, headers={"OData-EntityId": f"{fake.url}/api/data/v9.2/leads({lead_id})"})

            def do_PATCH(self):
                m = re.fullmatch(r"/api/data/v9\.2/leads\(([0-9a-f-]+)\)", urlparse(self.path).path)
                if not m:
                    return self._send(404, {"error": {"message": "Not found"}})
                if not self._api_ok():
                    return None
                if m.group(1) not in fake.leads:
                    return self._send(404, {"error": {"message": "lead does not exist"}})
                fields = json.loads(self._body() or b"{}")
                if not self._check_fields(fields):
                    return None
                fake.leads[m.group(1)].update(fields)
                self._send(204)

            def do_GET(self):
                url = urlparse(self.path)
                if url.path != "/api/data/v9.2/leads":
                    return self._send(404, {"error": {"message": "Not found"}})
                if not self._api_ok():
                    return None
                q = parse_qs(url.query)
                m = re.fullmatch(r"emailaddress1 eq '((?:[^']|'')*)'", q.get("$filter", [""])[0])
                if not m:
                    return self._send(400, {"error": {"message": "Unsupported filter in the fake server."}})
                email = m.group(1).replace("''", "'")
                select = q.get("$select", [""])[0].split(",")
                matches = [lead for lead in fake.leads.values() if lead.get("emailaddress1") == email]
                found = [{k: lead.get(k) for k in select} for lead in matches]
                self._send(200, {"value": found[: int(q.get("$top", ["50"])[0])]})

        return Handler
