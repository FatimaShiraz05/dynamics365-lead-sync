"""Demo: sync the sample enquiries into the FAKE Dataverse (mock_dataverse.py) and show what happened.

No Microsoft account is needed. Two leads already "exist" in the fake CRM so you can see an update and an
unchanged lead. Writes output/report.html.

    python run_demo.py
"""
import html
from pathlib import Path

from leadsync.dataverse import Dataverse
from leadsync.sync import counts, sync
from mock_dataverse import SECRET, FakeDataverse

HERE = Path(__file__).resolve().parent


def main():
    with FakeDataverse() as fake:
        fake.add_lead(firstname="Aina", lastname="Rahman", emailaddress1="aina.rahman@example.com",
                      mobilephone="+60120001001", companyname="Aina Trading Example",
                      subject="Website enquiry: Stock report", description="Need a weekly stock report.", leadsourcecode=8)
        fake.add_lead(firstname="Priya", lastname="Nair", emailaddress1="priya.nair@example.org",
                      mobilephone="+60120003003", companyname="Old Company Example",
                      subject="Website enquiry: Invoice reminders",
                      description="Chasing unpaid invoices takes too long.", leadsourcecode=8)
        before = len(fake.leads)
        dv = Dataverse(fake.url, fake.token_url, "demo-client", SECRET)
        report, error = sync((HERE / "sample" / "enquiries-2026-11.csv").read_bytes(), dv)
        if error:
            print(error)
            return 1
        c = counts(report)
        for r in report:
            print(f"line {r['line']:>2}  {r['action']:<9}  {r['email']:<28}  {r['detail']}")
        print(f"\nLeads in the CRM: {before} before, {len(fake.leads)} after. API calls: {len(fake.log)}.")
        leads = sorted(fake.leads.values(), key=lambda lead: lead["emailaddress1"])

    esc = html.escape
    rows = "".join(f"<tr class='{esc(r['action'])}'><td>{r['line']}</td><td>{esc(r['action'])}</td>"
                   f"<td>{esc(r['email'])}</td><td>{esc(r['detail'])}</td></tr>" for r in report)
    crm = "".join(f"<tr><td>{esc((lead.get('firstname') or '') + ' ' + (lead.get('lastname') or ''))}</td>"
                  f"<td>{esc(lead['emailaddress1'])}</td><td>{esc(lead.get('mobilephone') or '')}</td>"
                  f"<td>{esc(lead.get('companyname') or '')}</td><td>{esc(lead.get('subject') or '')}</td></tr>" for lead in leads)
    page = f"""<!doctype html><meta charset="utf-8"><title>Lead sync report</title>
<style>body{{font:14px "Segoe UI",system-ui,sans-serif;margin:24px;color:#20262e;max-width:1000px}}h1{{font-size:20px;margin:0 0 4px}}
.k{{display:flex;gap:10px;margin:14px 0}}.k div{{border-left:4px solid #2f6f9f;background:#f2f6f9;padding:8px 14px}}.k b{{display:block;font-size:20px}}
table{{border-collapse:collapse;width:100%;margin:6px 0 20px}}td,th{{border-bottom:1px solid #e3e8ec;padding:5px 8px;text-align:left}}
th{{background:#e9eff4}}tr.skipped td,tr.failed td{{color:#8f1d1d}}tr.updated td{{color:#7a4f00}}tr.created td{{color:#1f5f2f}}small{{color:#5d6a74}}</style>
<h1>Website enquiries to Dynamics 365 leads</h1><small>Fictional demo data, synced into a fake Dataverse API (mock_dataverse.py), not a real CRM.</small>
<div class="k"><div>Created<b>{c.get('created', 0)}</b></div><div>Updated<b>{c.get('updated', 0)}</b></div>
<div>Unchanged<b>{c.get('unchanged', 0)}</b></div><div>Skipped<b>{c.get('skipped', 0)}</b></div></div>
<h2>What happened to each enquiry</h2><table><tr><th>Line</th><th>Action</th><th>Email</th><th>Detail</th></tr>{rows}</table>
<h2>Leads in the CRM after the sync</h2><table><tr><th>Name</th><th>Email</th><th>Mobile</th><th>Company</th><th>Subject</th></tr>{crm}</table>"""
    (HERE / "output").mkdir(exist_ok=True)
    (HERE / "output" / "report.html").write_text(page, encoding="utf-8")
    print("Open output/report.html to see the report.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
