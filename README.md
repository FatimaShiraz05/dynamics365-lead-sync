# Website enquiries to Dynamics 365 leads

[![CI](https://github.com/FatimaShiraz05/dynamics365-lead-sync/actions/workflows/ci.yml/badge.svg)](https://github.com/FatimaShiraz05/dynamics365-lead-sync/actions/workflows/ci.yml) [![Docker](https://github.com/FatimaShiraz05/dynamics365-lead-sync/actions/workflows/docker.yml/badge.svg)](https://github.com/FatimaShiraz05/dynamics365-lead-sync/actions/workflows/docker.yml) [![Kubernetes](https://github.com/FatimaShiraz05/dynamics365-lead-sync/actions/workflows/kubernetes.yml/badge.svg)](https://github.com/FatimaShiraz05/dynamics365-lead-sync/actions/workflows/kubernetes.yml)

**Animated demo:** [fatimashiraz05.github.io/dynamics365-lead-sync](https://fatimashiraz05.github.io/dynamics365-lead-sync/) (a replay of a real tested run, fictional data)

A Python tool for a small business in Malaysia that gets enquiries from its website contact form (exported as CSV)
and uses **Microsoft Dynamics 365 Sales** as its CRM. It cleans each enquiry and creates or updates a **lead**
through the **Dataverse Web API**, so nobody has to type enquiries into the CRM by hand.

**All data here is fictional.** Names are made up, emails use the reserved `example.com` / `example.org` domains,
and the phone numbers are invented.

![Report from the demo](screenshots/report.jpg)

## What it does
1. Reads the CSV (columns: `submitted, name, email, phone, company, interest, message`).
2. Cleans every row:
   - email must be valid and is stored in lower case
   - phone must be a Malaysian mobile number and is stored as `+601...` (`012-345 6789` -> `+60123456789`)
   - submitted date must be a real date written `YYYY-MM-DD`
   - the same email twice in one file: the first row is used, the next is skipped
3. For each clean enquiry it searches Dynamics for a lead with the same email:
   - none: **creates** a lead (first name, last name, email, mobile, company, subject, description, lead source = Web)
   - found and something is different: **updates** only the changed fields (an empty cell never blanks a field in the CRM)
   - found and nothing is different: leaves it alone
4. Writes `sync-report.csv`: one line per enquiry with what happened and why.

Running the same file twice creates nothing new. Problems with the connection are handled:
`429 Too Many Requests` and `5xx` errors are retried (waiting the `Retry-After` time Dataverse sends),
an expired token is renewed once, and a wrong secret stops the run before any data is sent.

## Try it (no Microsoft account needed)
```
pip install -r requirements.txt
python run_demo.py
```
The demo starts `mock_dataverse.py`, a small **fake** Dataverse API on your own computer, with two leads already in it,
then syncs `sample/enquiries-2026-11.csv` into it and writes `output/report.html`.

Demo result: 9 enquiries -> 3 created, 1 updated (company name changed), 1 unchanged, 4 skipped with a reason.

Check a file without connecting to anything:
```
python -m leadsync.sync sample/enquiries-2026-11.csv --dry-run
```
Result: `ready: 5, skipped: 4.`

## Quality checks on every push
| Check | What it does | Result |
|---|---|---|
| CI | Ruff lint; 24 tests on Python 3.11, 3.12 and 3.13; coverage must stay at 90% or more | no lint findings, 93% coverage |
| Docker | tests and demo inside the image; Trivy scan of the app image | no fixable HIGH or CRITICAL issues (after adding Debian security updates to the image) |
| Kubernetes | the shipped CronJob on a kind cluster, 3 runs | 5 created, then nothing created twice, wrong secret fails |
| Dependabot | weekly update pull requests for pip, the Docker base image and the Actions | opens PRs; they are reviewed by hand, not merged automatically |

## Run it in Docker
The `Dockerfile` has two stages:
- `app`: Python 3.12 slim, only `requests` and the `leadsync` package, runs as a non-root user. Settings are passed
  at run time and are never stored in the image.
- `test`: the same image plus pytest, the fake Dataverse API and the demo. Building it runs the tests.

```
docker build --target app -t leadsync .
docker run --rm -v "$PWD/sample:/data:ro" leadsync /data/enquiries-2026-11.csv --dry-run --report /tmp/report.csv
docker run --rm --env-file .env -v "$PWD/sample:/data:ro" leadsync /data/enquiries-2026-11.csv --report /tmp/report.csv
```
`.env` holds `DATAVERSE_URL`, `TENANT_ID`, `CLIENT_ID` and `CLIENT_SECRET` and is in `.gitignore`.

**Checked on GitHub Actions** (`.github/workflows/docker.yml`, runs on every push): the test image builds and the
24 tests pass inside Docker; the demo inside Docker gives the hand-checked result (3 created, 1 updated,
1 unchanged, 4 skipped, 2 leads before and 5 after); the app image's dry run gives `ready: 5, skipped: 4`; and the
app image refuses to sync when the settings are missing. Docker was not run on the author's own laptop (8 GB RAM),
only on GitHub's Linux runners.

## Run it on Kubernetes
`k8s/cronjob.yaml` runs the sync as a **CronJob** every weekday at 9:00 Malaysia time (`timeZone: Asia/Kuala_Lumpur`).
Never two runs at once (`concurrencyPolicy: Forbid`), 2 retries, 10-minute limit, non-root user, read-only file system,
small CPU and memory limits. Settings come from a Secret, the CSV from a ConfigMap:

```
kubectl create secret generic leadsync-settings --from-env-file=.env
kubectl create configmap leadsync-input --from-file=enquiries.csv=sample/enquiries-2026-11.csv
kubectl apply -f k8s/cronjob.yaml
kubectl create job sync-now --from=cronjob/leadsync     # run it once now
kubectl logs job/sync-now
```
Build the image from the `Dockerfile`, push it to your registry and change `image:` in `k8s/cronjob.yaml` first.
`k8s/secret.example.yaml` shows the Secret's keys (example values only).

**Checked on GitHub Actions** (`.github/workflows/kubernetes.yml`, every push): a real Kubernetes cluster is created
with kind, the fake Dataverse API runs in it as a Deployment (`k8s/test/`, test only), and the shipped CronJob is
applied unchanged and run three times:
| Run | Situation | Result in the Job log |
|---|---|---|
| 1 | empty CRM | `created: 5, skipped: 4` |
| 2 | same file again | `skipped: 4, unchanged: 5` (nothing created twice) |
| 3 | wrong client secret | Job fails: `Sign-in failed (HTTP 401)` |

Not tested on a managed cloud cluster (AKS, EKS, GKE) or against a real Dynamics 365. The input file in a ConfigMap
suits small files (under 1 MB); a bigger setup would read the CSV from storage such as Azure Blob or SharePoint.

## Use it with a real Dynamics 365
1. In Microsoft Entra ID, register an app and create a client secret.
2. In the Power Platform admin center, add that app as an **application user** in your environment with a security role
   that can read, create and write leads.
3. Set these environment variables (never put them in the code, the CSV or Git):
   `DATAVERSE_URL` (like `https://yourorg.crm5.dynamics.com`), `TENANT_ID`, `CLIENT_ID`, `CLIENT_SECRET`
4. `python -m leadsync.sync enquiries.csv`

## Tests
```
python -m pytest
```
24 tests passed (Python 3.12). Expected results were worked out by hand. They cover: Malaysian phone formats
(10 cases, including landlines and Singapore numbers that must be refused), name splitting, empty and broken files,
Excel encodings, the dry run line by line, the exact lead fields, the full sync against the fake API, a second run that
changes nothing, an apostrophe in an email (OData quoting), retry after 429 and 500, giving up after 3 retries,
a wrong secret, an expired token, and the error message Dataverse gives for an unknown field.

## Files
- `leadsync/clean.py`: reading and cleaning, no network
- `leadsync/dataverse.py`: the Dataverse Web API client (OAuth 2.0 client credentials, OData query, create, update, retries)
- `leadsync/sync.py`: the command line tool
- `mock_dataverse.py`: the fake API used by the tests and the demo

## Limits
- **Not yet run against a real Dynamics 365 environment.** It was tested only against `mock_dataverse.py`,
  which copies the parts of the Dataverse Web API this tool uses. Field names follow the standard lead table;
  a customised CRM may need changes.
- Matches leads by email only. It does not check contacts or accounts, and it does not merge duplicates already in the CRM.
- One request per lead (no `$batch`), which is fine for hundreds of enquiries a day, not for very large imports.
- Mobile numbers only; landlines are refused on purpose.
