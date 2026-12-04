"""Local HTTP sandbox for TMS/workflow/inventory. Uses the Phase 2 database as source of truth."""
import os
import secrets
from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, StrictInt, StrictBool
from vaaniops_agent import tools as db

DRIVER = os.environ.get('VAANIOPS_DRIVER_API_TOKEN', '')
SUPERVISOR = os.environ.get('VAANIOPS_SUPERVISOR_API_TOKEN', '')
if min(len(DRIVER), len(SUPERVISOR)) < 20 or DRIVER == SUPERVISOR:
    raise RuntimeError('Set two distinct API tokens (at least 20 characters each).')
app = FastAPI(title='VaaniOps | TMS and Inventory Sandbox', version='3.0')
bearer = HTTPBearer(auto_error=False)

def role(expected):
    def check(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if not credentials or not secrets.compare_digest(credentials.credentials.encode(), expected.encode()):
            raise HTTPException(401, 'Invalid API credentials', headers={'WWW-Authenticate':'Bearer'})
    return check

driver = role(DRIVER)
supervisor = role(SUPERVISOR)

class Quantities(BaseModel):
    order_id: str
    delivered_quantity: StrictInt
    damaged_quantity: StrictInt
    missing_quantity: StrictInt

class Draft(BaseModel):
    draft_id: str
    version: StrictInt

class Decision(Draft):
    approve: StrictBool

@app.get('/health')
def health():
    return {'status':'ok','mode':'local sandbox; fictional data'}

@app.get('/v1/tms/orders/{order_id}', dependencies=[Depends(driver)])
def lookup(order_id: str):
    return db.get_order_details(order_id)

@app.get('/v1/tms/orders/{order_id}/status', dependencies=[Depends(driver)])
def status(order_id: str):
    return db.get_delivery_status(order_id)

@app.post('/v1/workflow/validate', dependencies=[Depends(driver)])
def validate(body: Quantities):
    return db.validate_delivery(**body.model_dump())

@app.post('/v1/workflow/drafts', dependencies=[Depends(driver)])
def save(body: Quantities):
    return db.save_delivery_draft(**body.model_dump())

@app.post('/v1/workflow/confirm', dependencies=[Depends(driver)])
def confirm(body: Draft):
    return db.confirm_delivery_draft(**body.model_dump())

@app.post('/v1/workflow/withdraw', dependencies=[Depends(driver)])
def withdraw(body: Draft):
    return db.withdraw_delivery_draft(**body.model_dump())

@app.post('/v1/supervisor/decision', dependencies=[Depends(supervisor)])
def decide(body: Decision):
    return db.supervisor_decision(**body.model_dump())

@app.get('/v1/supervisor/snapshot', dependencies=[Depends(supervisor)])
def snapshot():
    return db.dashboard_snapshot()

@app.get('/v1/inventory/ledger', dependencies=[Depends(supervisor)])
def ledger():
    rows = db.dashboard_snapshot()['ledger']
    return {'mode':'shipment movement ledger, not warehouse stock on hand', 'movements':rows,
            'totals':{k:sum(r[k] for r in rows) for k in ('delivered','damaged','missing')}}
