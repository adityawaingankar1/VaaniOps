import os, secrets, subprocess, sys, time, urllib.request
import uvicorn
for key in ('VAANIOPS_DRIVER_API_TOKEN','VAANIOPS_SUPERVISOR_API_TOKEN'):
    os.environ[key]=secrets.token_urlsafe(32)
# Initialize only fictional data; never copy local SQLite or Zoho records.
from vaaniops_agent import tools
# Model import does not invoke inference.
tools.initialize_database()
with tools.db() as c:
    c.executemany('INSERT OR IGNORE INTO deliveries VALUES (?,?,?,?)',[(f'D-{i}',f'Demo customer {i}',10,'OUT_FOR_DELIVERY') for i in range(5001,5037)])
proc=subprocess.Popen([sys.executable,'-m','uvicorn','integration_api:app','--host','127.0.0.1','--port','8082'])
try:
    for _ in range(100):
        if proc.poll() is not None: raise RuntimeError('Internal API stopped')
        try:
            with urllib.request.urlopen('http://127.0.0.1:8082/health',timeout=1) as r: break
        except OSError: time.sleep(.2)
    else: raise RuntimeError('Internal API did not start')
    uvicorn.run('hosted:app',host='0.0.0.0',port=int(os.environ.get('PORT','8080')),workers=1)
finally:
    proc.terminate()
