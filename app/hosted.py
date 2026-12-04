"""Password-gated, temporary-data showcase. No Zoho adapter or credentials."""
import hashlib, hmac, os
from urllib.parse import parse_qs
from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, PlainTextResponse
from starlette.datastructures import Headers
from driver_console import app as inner
import supervisor

PASSWORD = os.environ['VAANIOPS_DEMO_PASSWORD']
if len(PASSWORD) < 24:
    raise RuntimeError('Demo password must be at least 24 characters')
COOKIE = hmac.new(PASSWORD.encode(), b'vaaniops-demo-cookie-v1', hashlib.sha256).hexdigest()
NAME = 'vaaniops_demo'
inner.mount('/supervisor', supervisor.app)

@inner.get('/login')
async def login_page():
    return HTMLResponse('''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>VaaniOps | Judge access</title><style>body{background:#f1f5f9;font:16px system-ui;color:#102b47;max-width:460px;margin:12vh auto;padding:24px}main{background:white;border-radius:16px;padding:28px;border:1px solid #dce5ee}input,button{width:100%;box-sizing:border-box;padding:12px;font:inherit;margin-top:12px;border:1px solid #aac0d0;border-radius:8px}button{background:#087c79;color:white;border:0}p{line-height:1.5}</style><main><h1>VaaniOps</h1><p>Voice to verified action. Private judging demo using fictional shipment records.</p><form method="post" action="/login"><label>Demo access password<input type="password" name="password" required autocomplete="current-password" maxlength="200"></label><button>Open prototype</button></form><p>Use the credentials supplied separately by the project team. No real shipment or Zoho writes are enabled.</p></main>''', headers={'Cache-Control':'no-store'})

@inner.post('/login')
async def login(request: Request):
    if request.headers.get('origin') != 'https://' + request.headers.get('host',''):
        return PlainTextResponse('Invalid origin',403)
    if request.headers.get('content-type','').split(';')[0] != 'application/x-www-form-urlencoded':
        return PlainTextResponse('Invalid request',415)
    if not request.headers.get('content-length','').isdigit() or int(request.headers['content-length']) > 1024:
        return PlainTextResponse('Invalid request size',400)
    fields = parse_qs((await request.body()).decode('utf-8'), max_num_fields=4)
    if not hmac.compare_digest(fields.get('password',[''])[0].encode(), PASSWORD.encode()):
        return PlainTextResponse('Incorrect demo password. Return to /login.',401)
    response=RedirectResponse('/',303)
    response.set_cookie(NAME,COOKIE,max_age=86400,secure=True,httponly=True,samesite='strict')
    return response

@inner.get('/logout')
async def logout():
    r=RedirectResponse('/login',303); r.delete_cookie(NAME,secure=True,httponly=True,samesite='strict'); return r

class Gate:
    def __init__(self, app): self.inner=app
    async def __call__(self, scope, receive, send):
        if scope['type'] not in ('http','websocket'):
            return await self.inner(scope,receive,send)
        if scope['type']=='http' and scope['path']=='/login':
            return await self.inner(scope,receive,send)
        headers=Headers(scope=scope)
        # Cookie is a high-entropy bearer derived from the separate demo secret.
        from http.cookies import SimpleCookie
        try:
            cookies=SimpleCookie(); cookies.load(headers.get('cookie',''))
            supplied=cookies[NAME].value if NAME in cookies else ''
        except Exception: supplied=''
        if not hmac.compare_digest(supplied.encode(),COOKIE.encode()):
            if scope['type']=='websocket':
                return await send({'type':'websocket.close','code':1008})
            return await RedirectResponse('/login',303)(scope,receive,send)
        return await self.inner(scope,receive,send)

app=Gate(inner)
