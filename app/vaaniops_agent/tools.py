"""Local single-driver demo. All state transitions are server-side SQLite transactions."""
import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / 'vaaniops.db'


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('BEGIN IMMEDIATE')
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize_database():
    with db() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS deliveries (
            order_id TEXT PRIMARY KEY, customer TEXT NOT NULL,
            expected_quantity INTEGER NOT NULL, status TEXT NOT NULL)''')
        c.executemany('INSERT OR IGNORE INTO deliveries VALUES (?,?,?,?)', [
            ('D-1042','Shree Ganesh Traders',10,'OUT_FOR_DELIVERY'),
            ('D-1043','Sai Enterprises',20,'OUT_FOR_DELIVERY'),
            ('D-1044','Mumbai Retail Solutions',15,'DELIVERED')])
        c.execute('''CREATE TABLE IF NOT EXISTS delivery_drafts (
            draft_id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES deliveries(order_id),
            version INTEGER NOT NULL, delivered INTEGER NOT NULL CHECK(delivered>=0),
            damaged INTEGER NOT NULL CHECK(damaged>=0), missing INTEGER NOT NULL CHECK(missing>=0),
            status TEXT NOT NULL, transaction_id TEXT, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        c.execute('''CREATE UNIQUE INDEX IF NOT EXISTS one_active_draft ON delivery_drafts(order_id)
            WHERE status IN ('DRAFT','PENDING_APPROVAL')''')
        c.execute('''CREATE TABLE IF NOT EXISTS inventory_ledger (
            transaction_id TEXT PRIMARY KEY, order_id TEXT UNIQUE NOT NULL REFERENCES deliveries(order_id),
            delivered INTEGER NOT NULL, damaged INTEGER NOT NULL, missing INTEGER NOT NULL,
            committed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        c.execute('''CREATE TABLE IF NOT EXISTS workflow_audit (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT NOT NULL,
            actor TEXT NOT NULL, event TEXT NOT NULL, details TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')


def _error(message, **fields):
    return {'success': False, 'message': message, **fields}


def _order_id(value):
    value = value.strip().upper().replace(' ', '')
    if value.startswith('D') and value[1:].isdigit():
        value = 'D-' + value[1:]
    return value


def _audit(c, order_id, actor, event, **details):
    c.execute('INSERT INTO workflow_audit(order_id,actor,event,details) VALUES (?,?,?,?)',
              (order_id,actor,event,json.dumps(details,ensure_ascii=False)))


def _order(c, order_id):
    return c.execute('SELECT * FROM deliveries WHERE order_id=?', (order_id,)).fetchone()


def _draft(c, draft_id):
    return c.execute('SELECT * FROM delivery_drafts WHERE draft_id=?', (draft_id,)).fetchone()


def _result(row):
    return {'success': True, **dict(row),
            'supervisor_approval_required': bool(row['damaged'] or row['missing'])}


def get_order_details(order_id: str) -> dict:
    """Retrieve an actual demo shipment by order ID (for example D-1042)."""
    initialize_database()
    with db() as c:
        row = _order(c, _order_id(order_id))
        if not row:
            return _error('Delivery order not found.')
        return {'success': True, 'order': dict(row)}


def _validate(c, order_id, delivered, damaged, missing):
    row = _order(c, order_id)
    if not row:
        return _error('Delivery order not found.')
    if row['status'] != 'OUT_FOR_DELIVERY':
        return _error('Order is not open for delivery; do not submit it again.', duplicate_detected=True, status=row['status'])
    if any(type(q) is not int or q < 0 for q in (delivered, damaged, missing)):
        return _error('Quantities must be non-negative integers.')
    total = delivered + damaged + missing
    if total != row['expected_quantity']:
        return _error('Reported quantities do not match.', expected_quantity=row['expected_quantity'], reported_quantity=total)
    return {'success': True, 'order_id': order_id, 'expected_quantity': row['expected_quantity'],
            'delivered_quantity': delivered, 'damaged_quantity': damaged, 'missing_quantity': missing,
            'supervisor_approval_required': bool(damaged or missing), 'user_confirmation_required': True,
            'status': 'VALIDATED_NOT_COMMITTED'}


def validate_delivery(order_id: str, delivered_quantity: int, damaged_quantity: int, missing_quantity: int) -> dict:
    """Check quantities against the shipment and determine approval requirements; never commits."""
    initialize_database()
    with db() as c:
        return _validate(c, _order_id(order_id), delivered_quantity, damaged_quantity, missing_quantity)


def save_delivery_draft(order_id: str, delivered_quantity: int, damaged_quantity: int, missing_quantity: int) -> dict:
    """Save or revise a delivery proposal before read-back. Returns draft_id and version; does not commit."""
    initialize_database()
    order_id = _order_id(order_id)
    values = (delivered_quantity, damaged_quantity, missing_quantity)
    with db() as c:
        check = _validate(c, order_id, *values)
        old = c.execute("SELECT * FROM delivery_drafts WHERE order_id=? AND status IN ('DRAFT','PENDING_APPROVAL')", (order_id,)).fetchone()
        if not check['success']:
            if old:
                c.execute("UPDATE delivery_drafts SET status='SUPERSEDED',updated_at=CURRENT_TIMESTAMP WHERE draft_id=?", (old['draft_id'],))
                _audit(c,order_id,'driver_agent','DRAFT_WITHDRAWN_INVALID_CORRECTION',draft_id=old['draft_id'],version=old['version'])
            return check
        if old:
            if values == (old['delivered'], old['damaged'], old['missing']):
                return _result(old)
            draft_id = old['draft_id']
            version = old['version'] + 1
            c.execute("UPDATE delivery_drafts SET version=?,delivered=?,damaged=?,missing=?,status='DRAFT',updated_at=CURRENT_TIMESTAMP WHERE draft_id=?", (version,*values,draft_id))
            event = 'DRAFT_REVISED'
        else:
            draft_id = 'DR-' + uuid.uuid4().hex[:12]
            version = 1
            c.execute("INSERT INTO delivery_drafts(draft_id,order_id,version,delivered,damaged,missing,status) VALUES (?,?,?,?,?,?,'DRAFT')", (draft_id,order_id,version,*values))
            event = 'DRAFT_CREATED'
        _audit(c, order_id, 'driver_agent', event, draft_id=draft_id, version=version, quantities=list(values))
        return _result(_draft(c, draft_id))


def _commit(c, row, actor):
    check = _validate(c, row['order_id'], row['delivered'], row['damaged'], row['missing'])
    if not check['success']:
        return check
    tx = 'TX-' + uuid.uuid4().hex[:12]
    status = 'DELIVERED_WITH_EXCEPTION' if row['damaged'] or row['missing'] else 'DELIVERED'
    c.execute('INSERT INTO inventory_ledger(transaction_id,order_id,delivered,damaged,missing) VALUES (?,?,?,?,?)',
              (tx,row['order_id'],row['delivered'],row['damaged'],row['missing']))
    c.execute('UPDATE deliveries SET status=? WHERE order_id=?', (status,row['order_id']))
    c.execute("UPDATE delivery_drafts SET status='COMMITTED',transaction_id=?,updated_at=CURRENT_TIMESTAMP WHERE draft_id=?", (tx,row['draft_id']))
    _audit(c,row['order_id'],actor,'TRANSACTION_COMMITTED',transaction_id=tx,version=row['version'])
    return _result(_draft(c,row['draft_id']))


def confirm_delivery_draft(draft_id: str, version: int) -> dict:
    """Call ONLY after the driver explicitly confirms the exact spoken read-back of this draft version. Commits routine deliveries; queues exceptions for supervisor."""
    initialize_database()
    with db() as c:
        row = _draft(c,draft_id)
        if not row or type(version) is not int or row['version'] != version:
            return _error('Draft not found or version changed; retrieve and read back the current draft.')
        if row['status'] in ('PENDING_APPROVAL','COMMITTED'):
            return _result(row)
        if row['status'] != 'DRAFT':
            return _error('Draft cannot be confirmed.', status=row['status'])
        check = _validate(c,row['order_id'],row['delivered'],row['damaged'],row['missing'])
        if not check['success']:
            return check
        _audit(c,row['order_id'],'driver_agent','DRIVER_CONFIRMED',draft_id=draft_id,version=version)
        if row['damaged'] or row['missing']:
            c.execute("UPDATE delivery_drafts SET status='PENDING_APPROVAL',updated_at=CURRENT_TIMESTAMP WHERE draft_id=?", (draft_id,))
            _audit(c,row['order_id'],'driver_agent','SUPERVISOR_APPROVAL_REQUESTED',draft_id=draft_id,version=version)
            return _result(_draft(c,draft_id))
        return _commit(c,row,'driver_agent')


def withdraw_delivery_draft(draft_id: str, version: int) -> dict:
    """Withdraw an uncommitted proposal after a user cancellation or unclear correction. No commit or reversal."""
    initialize_database()
    with db() as c:
        row = _draft(c, draft_id)
        if not row or type(version) is not int or row['version'] != version:
            return _error('Stale or unknown draft.')
        if row['status'] not in ('DRAFT','PENDING_APPROVAL'):
            return _error('Draft is not open for withdrawal.', status=row['status'])
        c.execute("UPDATE delivery_drafts SET status='SUPERSEDED',updated_at=CURRENT_TIMESTAMP WHERE draft_id=?", (draft_id,))
        _audit(c,row['order_id'],'driver_agent','DRAFT_WITHDRAWN',draft_id=draft_id,version=version)
        return _result(_draft(c,draft_id))


def get_delivery_status(order_id: str) -> dict:
    """Retrieve the latest persisted draft and transaction status; use after supervisor review."""
    initialize_database()
    with db() as c:
        order = _order(c,_order_id(order_id))
        if not order:
            return _error('Delivery order not found.')
        row = c.execute('SELECT * FROM delivery_drafts WHERE order_id=? ORDER BY rowid DESC LIMIT 1', (order['order_id'],)).fetchone()
        return {'success': True, 'order':dict(order), 'draft':dict(row) if row else None}


def supervisor_decision(draft_id: str, version: int, approve: bool) -> dict:
    """Server-side only. NOT registered as a tool on the driver agent."""
    initialize_database()
    with db() as c:
        row = _draft(c,draft_id)
        if not row or type(version) is not int or row['version'] != version:
            return _error('Stale or unknown draft; refresh the dashboard.')
        if row['status'] != 'PENDING_APPROVAL':
            return _error('Draft is no longer pending approval.', status=row['status'])
        if not approve:
            c.execute("UPDATE delivery_drafts SET status='REJECTED',updated_at=CURRENT_TIMESTAMP WHERE draft_id=?", (draft_id,))
            _audit(c,row['order_id'],'supervisor','SUPERVISOR_REJECTED',draft_id=draft_id,version=version)
            return _result(_draft(c,draft_id))
        check = _validate(c,row['order_id'],row['delivered'],row['damaged'],row['missing'])
        if not check['success']:
            return check
        _audit(c,row['order_id'],'supervisor','SUPERVISOR_APPROVED',draft_id=draft_id,version=version)
        return _commit(c,row,'supervisor')


def dashboard_snapshot():
    initialize_database()
    with db() as c:
        return {key:[dict(r) for r in c.execute(query)] for key,query in {
            'orders':'SELECT * FROM deliveries ORDER BY order_id',
            'drafts':"SELECT * FROM delivery_drafts ORDER BY rowid DESC",
            'ledger':'SELECT * FROM inventory_ledger ORDER BY rowid DESC',
            'events':'SELECT * FROM workflow_audit ORDER BY event_id DESC LIMIT 100'
        }.items()}
