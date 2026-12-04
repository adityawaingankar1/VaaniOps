"""Network adapters for Phase 2 workflows. No database access from agent tools."""
import json
import os
from urllib.request import Request, urlopen
from urllib.parse import quote
from urllib.error import HTTPError, URLError


def _call(path, data=None, supervisor=False):
    key = 'VAANIOPS_SUPERVISOR_API_TOKEN' if supervisor else 'VAANIOPS_DRIVER_API_TOKEN'
    token = os.environ.get(key, '')
    if not token:
        return {'success':False,'message':f'Missing {key} configuration.'}
    url = 'http://127.0.0.1:8082' + path
    request = Request(url, data=None if data is None else json.dumps(data).encode(),
                      headers={'Authorization':'Bearer '+token, 'Content-Type':'application/json'})
    try:
        with urlopen(request, timeout=90) as response:
            return json.load(response)
    except HTTPError as exc:
        return {'success':False,'message':f'Workflow API returned HTTP {exc.code}. Verify status before retrying a write.'}
    except (URLError, TimeoutError, OSError, ValueError):
        return {'success':False,'message':'Workflow API unavailable or response uncertain. Verify actual status before retrying; do not claim success.'}


def get_order_details(order_id: str) -> dict:
    """Retrieve a demo shipment from the TMS REST API by order ID."""
    return _call('/v1/tms/orders/'+quote(order_id,safe=''))


def validate_delivery(order_id: str, delivered_quantity: int, damaged_quantity: int, missing_quantity: int) -> dict:
    """Validate delivery quantities and approval requirements without committing."""
    return _call('/v1/workflow/validate',locals())


def save_delivery_draft(order_id: str, delivered_quantity: int, damaged_quantity: int, missing_quantity: int) -> dict:
    """Save or revise a delivery proposal before read-back; returns draft_id and version."""
    return _call('/v1/workflow/drafts',locals())


def confirm_delivery_draft(draft_id: str, version: int) -> dict:
    """Call only after explicit confirmation of this exact read-back. Queues exceptions or commits routine delivery."""
    return _call('/v1/workflow/confirm',locals())


def withdraw_delivery_draft(draft_id: str, version: int) -> dict:
    """Withdraw an uncommitted proposal after cancellation or unclear correction."""
    return _call('/v1/workflow/withdraw',locals())


def get_delivery_status(order_id: str) -> dict:
    """Retrieve persisted order and transaction status from the TMS REST API."""
    return _call('/v1/tms/orders/'+quote(order_id,safe='')+'/status')


def dashboard_snapshot():
    result = _call('/v1/supervisor/snapshot',supervisor=True)
    if 'orders' not in result:
        from fastapi import HTTPException
        raise HTTPException(503, result.get('message','Workflow API unavailable'))
    return result


def supervisor_decision(draft_id: str, version: int, approve: bool):
    return _call('/v1/supervisor/decision',locals(),supervisor=True)
