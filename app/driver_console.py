"""Local-only native audio console for the existing Phase 3 ADK agent."""
import asyncio
import logging
import os
import re
import struct
import uuid
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / '.env', override=False)
log = logging.getLogger('vaaniops.live')
app = FastAPI(title='VaaniOps Driver Console', docs_url=None, redoc_url=None)
app.mount('/assets', StaticFiles(directory=BASE/'driver_ui'), name='assets')
# Local-only demonstration. Restrict cross-origin browser access.
ORIGINS = {'http://127.0.0.1:8080', 'http://localhost:8080'}
active = False
AUDIO_PROTOCOL = 'pcm-binary-v1'
from order_guard import normalize, make_tools, GUARD_PROMPT


def event_frames(event):
    """Serialize metadata without inline blobs; forward native PCM as binary frames.

    Frame layout: uint32 little-endian sample rate, then signed LE PCM16 mono.
    Metadata precedes audio so interruption events are handled first.
    """
    parts = getattr(getattr(event, 'content', None), 'parts', None) or []
    excluded = {'content': {'parts': {'__all__': {'inline_data'}}}}
    metadata = event.model_dump_json(exclude_none=True, by_alias=True, exclude=excluded)
    audio_frames = []
    if not getattr(event, 'interrupted', False):
        for part in parts:
            blob = getattr(part, 'inline_data', None)
            mime = getattr(blob, 'mime_type', '') or ''
            if not mime.startswith('audio/pcm'):
                continue
            data = getattr(blob, 'data', None)
            if not isinstance(data, (bytes, bytearray, memoryview)) or not data or len(data) % 2:
                raise ValueError('Unexpected PCM16 audio payload')
            match = re.search(r'rate=(\d+)', mime)
            rate = int(match.group(1)) if match else 24000
            if not 8000 <= rate <= 96000:
                raise ValueError('Unexpected PCM sample rate')
            audio_frames.append(struct.pack('<I', rate) + bytes(data))
    return metadata, audio_frames

@app.get('/')
def index():
    return FileResponse(BASE/'driver_ui'/'index.html', headers={'Cache-Control':'no-store'})

@app.get('/health')
def health():
    return {'status':'ok', 'mode':'local demo', 'driver_token_configured':bool(os.getenv('VAANIOPS_DRIVER_API_TOKEN')), 'audio_protocol':AUDIO_PROTOCOL, 'order_guard':'session-lock-v1'}

@app.get('/api/order/{order_id}')
def lookup(order_id: str, request: Request):
    if request.headers.get('sec-fetch-site') == 'cross-site':
        raise HTTPException(403, 'Local console only')
    if not re.fullmatch(r'D-?\d{3,8}', order_id.upper()):
        raise HTTPException(400, 'Enter an order ID such as D-2001')
    from vaaniops_agent.api_tools import get_delivery_status
    return get_delivery_status(order_id)

@app.websocket('/voice')
async def voice(ws: WebSocket):
    global active
    if ws.headers.get('origin') != 'https://' + ws.headers.get('host', '') or active:
        await ws.close(code=1008)
        return
    selected = ws.query_params.get('order_id', '').strip()
    if selected and not normalize(selected):
        await ws.close(code=1008)
        return
    active = True
    tasks = []
    queue = None
    service = None
    session_id = uuid.uuid4().hex
    try:
        await ws.accept()
        if not os.getenv('VAANIOPS_DRIVER_API_TOKEN'):
            raise RuntimeError('Driver token not configured')
        from google.adk.runners import Runner
        from google.adk.agents.run_config import RunConfig
        from google.adk.agents.live_request_queue import LiveRequestQueue
        from google.adk.sessions import InMemorySessionService
        from google.genai import types
        from google.adk.agents import Agent
        from vaaniops_agent.prompts import SYSTEM_INSTRUCTION
        from vaaniops_agent import api_tools
        root_agent = Agent(name="vaaniops_agent", model="gemini-3.8-live",
                           description="Real-time multilingual logistics workflow agent.",
                           instruction=SYSTEM_INSTRUCTION + GUARD_PROMPT + '\nThis hosted demo uses fictional local records only. Never claim a Zoho or external update.',
                           tools=make_tools(api_tools, selected))
        service = InMemorySessionService()
        await service.create_session(app_name='vaaniops', user_id='local-driver', session_id=session_id)
        runner = Runner(app_name='vaaniops', agent=root_agent, session_service=service)
        queue = LiveRequestQueue()
        config_kwargs = dict(response_modalities=['AUDIO'], input_audio_transcription=types.AudioTranscriptionConfig(), output_audio_transcription=types.AudioTranscriptionConfig())
        # Phase 3 uses synchronous HTTP tools. Keep those off the live event loop
        # where the installed ADK exposes its supported thread-pool option.
        try:
            from google.adk.agents.run_config import ToolThreadPoolConfig
            if 'tool_thread_pool_config' in RunConfig.model_fields:
                config_kwargs['tool_thread_pool_config'] = ToolThreadPoolConfig(max_workers=1)
        except ImportError:
            log.warning('ADK tool thread-pool configuration unavailable')
        config = RunConfig(**config_kwargs)
        async def receive():
            while True:
                data = await ws.receive()
                if data['type'] == 'websocket.disconnect':
                    return
                if data.get('bytes') is not None:
                    audio = data['bytes']
                    if 0 < len(audio) <= 16000 and len(audio) % 2 == 0:
                        queue.send_realtime(types.Blob(data=audio, mime_type='audio/pcm;rate=16000'))
                        await asyncio.sleep(0)
                # No text or arbitrary tool-call endpoint is exposed.
        async def send():
            async for event in runner.run_live(user_id='local-driver', session_id=session_id, live_request_queue=queue, run_config=config):
                metadata, audio_frames = event_frames(event)
                await ws.send_text(metadata)
                for frame in audio_frames:
                    await ws.send_bytes(frame)
                await asyncio.sleep(0)
        await ws.send_json({'console':'ready','session':session_id,'audio_protocol':AUDIO_PROTOCOL, 'order_guard':'session-lock-v1', 'selected_order':normalize(selected)})
        tasks = [asyncio.create_task(receive()), asyncio.create_task(send())]
        done, _ = await asyncio.wait(tasks, timeout=180, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        log.exception('Live session failed')
        try:
            await ws.send_json({'console':'error','message':f'Live session ended ({type(exc).__name__}). Check the server terminal; verify transaction status before retrying.'})
        except Exception:
            pass
    finally:
        if queue is not None:
            queue.close()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        active = False
        try:
            await ws.close()
        except Exception:
            pass
