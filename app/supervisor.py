"""Local-only supervisor console. Run on 127.0.0.1, not on a public network."""
import html
import os
import secrets
import hmac
from urllib.parse import parse_qs
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from vaaniops_agent.api_tools import dashboard_snapshot, supervisor_decision

PASSWORD = os.environ.get('VAANIOPS_SUPERVISOR_PASSWORD', '')
if len(PASSWORD) < 12:
    raise RuntimeError('Set VAANIOPS_SUPERVISOR_PASSWORD to a password of at least 12 characters before starting the console.')
CSRF = secrets.token_urlsafe(32)
security = HTTPBasic()
app = FastAPI(title='VaaniOps Supervisor', docs_url=None, redoc_url=None, openapi_url=None)


def authenticate(credentials: HTTPBasicCredentials = Depends(security)):
    if not (hmac.compare_digest(credentials.username.encode(), b'supervisor') and
            hmac.compare_digest(credentials.password.encode(), PASSWORD.encode())):
        raise HTTPException(status_code=401, detail='Supervisor login required', headers={'WWW-Authenticate':'Basic realm="VaaniOps"'})
    return credentials.username


def esc(value):
    return html.escape(str(value if value is not None else '—'), quote=True)


def table(rows, columns):
    if not rows:
        return '<p class="muted">No records yet.</p>'
    head = ''.join(f'<th>{esc(label)}</th>' for key,label in columns)
    body = ''.join('<tr>'+''.join(f'<td>{esc(row.get(key))}</td>' for key,label in columns)+'</tr>' for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def page(message=''):
    s = dashboard_snapshot()
    pending = [r for r in s['drafts'] if r['status']=='PENDING_APPROVAL']
    cards = []
    for r in pending:
        cards.append(f'''<article class="pending"><div class="tag">Pending approval · version {esc(r['version'])}</div>
        <h3>{esc(r['order_id'])}</h3><p>{esc(r['delivered'])} delivered · {esc(r['damaged'])} damaged · {esc(r['missing'])} missing</p>
        <form method="post" action="/supervisor/decision"><input type="hidden" name="csrf" value="{CSRF}">
        <input type="hidden" name="draft_id" value="{esc(r['draft_id'])}"><input type="hidden" name="version" value="{esc(r['version'])}">
        <button name="decision" value="approve">Approve &amp; commit</button> <button class="reject" name="decision" value="reject">Reject</button></form></article>''')
    pending_html = ''.join(cards) or '<p class="muted">No pending exceptions. Refresh after the driver confirms a damaged or missing shipment.</p>'
    msg = f'<p class="notice">{esc(message)}</p>' if message else ''
    return HTMLResponse(f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>VaaniOps · Supervisor</title>
    <style>
    *{{box-sizing:border-box}}body{{margin:0;background:#f3f6fa;color:#142c43;font:15px/1.5 system-ui,sans-serif}}header{{background:#102b47;color:white;padding:22px max(24px,calc((100% - 1100px)/2))}}header h1{{margin:0;font-size:27px}}header p{{margin:5px 0 0;color:#c8d9eb}}main{{max-width:1148px;margin:auto;padding:24px}}.top{{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}}.stats{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:18px 0}}.stat,section{{background:white;border:1px solid #dce5ee;border-radius:12px;padding:19px}}.stat strong{{display:block;font-size:28px}}section{{margin-bottom:16px}}h2{{font-size:19px;margin:0 0 12px}}h3{{margin:7px 0}}.pending{{background:#fffaf0;border:1px solid #ecd6a5;border-radius:9px;padding:15px;margin:10px 0}}.tag{{color:#885300;font-weight:700;font-size:12px}}button,.link{{display:inline-block;border:0;background:#087c79;color:white;border-radius:7px;padding:10px 14px;font:inherit;font-weight:600;text-decoration:none;cursor:pointer}}.reject{{background:#a63535}}.muted{{color:#586b7d}}.scroll{{overflow:auto}}table{{border-collapse:collapse;width:100%;font-size:13px}}th,td{{text-align:left;border-bottom:1px solid #e5ebf2;padding:10px;vertical-align:top}}th{{color:#50637a;background:#f3f6fa}}td{{overflow-wrap:anywhere}}.notice{{padding:12px;background:#e9f3f6;border-radius:8px}}footer{{color:#586b7d;font-size:12px}}@media(max-width:600px){{.stats{{grid-template-columns:1fr}}}}
    </style></head><body><header><h1>VaaniOps | Supervisor console</h1><p>Delivery exceptions · Transaction approvals · Audit trail</p></header><main>
    <div class="top"><h2>Operations overview</h2><a class="link" href="/supervisor/">Refresh dashboard</a></div>{msg}
    <div class="stats"><div class="stat"><span>Pending approvals</span><strong>{len(pending)}</strong></div><div class="stat"><span>Committed demo transactions</span><strong>{len(s['ledger'])}</strong></div><div class="stat"><span>Recorded workflow events (latest 100)</span><strong>{len(s['events'])}</strong></div></div>
    <section><h2>Approval queue</h2>{pending_html}</section>
    <section><h2>Delivery orders</h2>{table(s['orders'],[('order_id','Order'),('customer','Customer'),('expected_quantity','Expected'),('status','Status')])}</section>
    <section><h2>Transaction ledger</h2>{table(s['ledger'],[('transaction_id','Transaction'),('order_id','Order'),('delivered','Delivered'),('damaged','Damaged'),('missing','Missing'),('committed_at','UTC time')])}</section>
    <section><h2>Audit timeline</h2>{table(s['events'],[('created_at','UTC time'),('order_id','Order'),('actor','Actor'),('event','Action'),('details','Details')])}</section>
    <footer>Hosted demo using fictional records. Supervisor authentication is a demo password, not enterprise IAM. SQLite state is temporary and may reset on instance restart.</footer></main></body></html>''', headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY'})


@app.get('/', response_class=HTMLResponse)
def index(user: str = Depends(authenticate)):
    return page()


@app.post('/decision', response_class=HTMLResponse)
async def decision(request: Request, user: str = Depends(authenticate)):
    if request.headers.get('content-type','').split(';')[0] != 'application/x-www-form-urlencoded':
        raise HTTPException(status_code=415, detail='Invalid form content type')
    form = parse_qs((await request.body()).decode(), max_num_fields=8)
    def field(name):
        return form.get(name,[''])[0]
    if not hmac.compare_digest(field('csrf'),CSRF):
        raise HTTPException(status_code=403,detail='Invalid form token. Refresh dashboard.')
    if field('decision') not in ('approve','reject'):
        raise HTTPException(status_code=400,detail='Invalid decision')
    try:
        version = int(field('version'))
    except ValueError:
        raise HTTPException(status_code=400,detail='Invalid draft version')
    result = supervisor_decision(field('draft_id'),version,field('decision')=='approve')
    message = (f"{result['order_id']}: {result['status']} | {result.get('transaction_id') or 'No transaction committed'}" if result['success'] else result['message'])
    return page(message)
