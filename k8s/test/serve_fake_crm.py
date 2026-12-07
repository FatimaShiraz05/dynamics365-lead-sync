"""Runs the FAKE Dataverse API (mock_dataverse.py) as a long-running server, for the Kubernetes test only.

    python k8s/test/serve_fake_crm.py 8080

It starts with no leads and keeps them in memory, so a second sync run can show that nothing is created twice.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from mock_dataverse import FakeDataverse  # noqa: E402

port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
with FakeDataverse(host="0.0.0.0", port=port) as fake:
    print(f"Fake Dataverse listening on port {port}", flush=True)
    while True:
        time.sleep(30)
        print(f"leads in fake CRM: {len(fake.leads)}", flush=True)
