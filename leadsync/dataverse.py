"""A small Dataverse Web API client (Dynamics 365 Sales). Uses OAuth 2.0 client credentials."""
import time

import requests

API = "/api/data/v9.2"
LEAD_FIELDS = ("leadid", "firstname", "lastname", "emailaddress1", "mobilephone", "companyname", "subject",
               "description", "leadsourcecode")


class DataverseError(Exception):
    pass


class Dataverse:
    def __init__(self, base_url, token_url, client_id, client_secret, scope=None, session=None,
                 max_retries=3, sleep=time.sleep):
        self.base = base_url.rstrip("/")
        self.token_url = token_url
        self.client_id = client_id
        self.client_secret = client_secret
        self.scope = scope or f"{self.base}/.default"
        self.http = session or requests.Session()
        self.max_retries = max_retries
        self.sleep = sleep
        self._token = None

    def _get_token(self):
        r = self.http.post(self.token_url, data={"grant_type": "client_credentials", "client_id": self.client_id,
                                                 "client_secret": self.client_secret, "scope": self.scope}, timeout=30)
        if r.status_code != 200:
            raise DataverseError(f"Sign-in failed (HTTP {r.status_code}). Check tenant, client ID and secret.")
        self._token = r.json()["access_token"]

    def _call(self, method, path, **kw):
        if self._token is None:
            self._get_token()
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json",
                   "OData-MaxVersion": "4.0", "OData-Version": "4.0", **kw.pop("headers", {})}
        for attempt in range(self.max_retries + 1):
            r = self.http.request(method, self.base + API + path, headers=headers, timeout=30, **kw)
            if r.status_code == 401 and attempt == 0:
                self._get_token()  # token expired: get a new one once
                headers["Authorization"] = f"Bearer {self._token}"
                continue
            if r.status_code == 429 or r.status_code >= 500:
                if attempt == self.max_retries:
                    break
                wait = r.headers.get("Retry-After")
                self.sleep(float(wait) if wait and wait.replace(".", "", 1).isdigit() else 2 ** attempt)
                continue
            if r.status_code >= 400:
                try:
                    msg = r.json()["error"]["message"]
                except (ValueError, KeyError, TypeError):
                    msg = r.text[:200]
                raise DataverseError(f"HTTP {r.status_code}: {msg}")
            return r
        raise DataverseError(f"HTTP {r.status_code} after {self.max_retries} retries.")

    def find_lead(self, email):
        safe = email.replace("'", "''")  # OData string literal
        r = self._call("GET", "/leads", params={"$select": ",".join(LEAD_FIELDS),
                                                "$filter": f"emailaddress1 eq '{safe}'", "$top": "2"})
        found = r.json().get("value", [])
        return found[0] if found else None

    def create_lead(self, fields):
        r = self._call("POST", "/leads", json=fields, headers={"Content-Type": "application/json"})
        entity = r.headers.get("OData-EntityId", "")
        return entity[entity.rfind("(") + 1:-1] if "(" in entity else ""

    def update_lead(self, lead_id, fields):
        self._call("PATCH", f"/leads({lead_id})", json=fields,
                   headers={"Content-Type": "application/json", "If-Match": "*"})
