"""Temporary LAN HTTPS bridge to the one existing loopback application."""
import asyncio
from contextlib import asynccontextmanager
import html
import ipaddress
import json
import secrets
from pathlib import Path
import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import FileResponse,HTMLResponse,JSONResponse,RedirectResponse,StreamingResponse
from starlette.routing import Route

ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/'work/lan-phone'
HOP={'host','connection','keep-alive','proxy-authenticate','proxy-authorization','te','trailer','transfer-encoding','upgrade'}

def apps(host,subnet,access):
    network=ipaddress.ip_network(subnet)
    def local(request):return ipaddress.ip_address(request.client.host) in network or ipaddress.ip_address(request.client.host).is_loopback
    def valid(value):return bool(value) and secrets.compare_digest(value,access)
    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(base_url='http://127.0.0.1:3002',trust_env=False,timeout=httpx.Timeout(300,connect=10)) as client:
            app.state.upstream=client;yield
    async def proxy(request:Request):
        if not local(request):return JSONResponse({'detail':'Local subnet only.'},403)
        if valid(request.query_params.get('access')):
            # Setup starts on HTTP, so the top-level HTTPS redirect is cross-site
            # under schemeful SameSite rules. Lax permits this safe navigation.
            response=RedirectResponse('/',status_code=303);response.set_cookie('rpg_lan',access,secure=True,httponly=True,samesite='lax',max_age=86400);response.headers['Referrer-Policy']='no-referrer';response.headers['Cache-Control']='no-store';return response
        if not valid(request.cookies.get('rpg_lan')):return HTMLResponse('Open the phone setup link supplied by the PC to enter this local session.',status_code=401)
        if request.url.path.startswith('/api/admin/'):return JSONResponse({'detail':'Use the PC launcher to manage the server.'},403)
        if request.url.path.startswith('/api/model-credentials'):return JSONResponse({'detail':'Change provider API keys on the PC using its local application address.'},403)
        headers={k:v for k,v in request.headers.items() if k.lower() not in HOP|{'cookie'}}
        headers['x-rpg-remote-client']='1'
        url=request.app.state.upstream.base_url.join(request.url.path).copy_with(query=request.url.query.encode())
        upstream=await request.app.state.upstream.send(request.app.state.upstream.build_request(request.method,url,headers=headers,content=request.stream()),stream=True)
        headers={k:v for k,v in upstream.headers.items() if k.lower() not in HOP}
        headers['Referrer-Policy']='no-referrer'
        return StreamingResponse(upstream.aiter_raw(),status_code=upstream.status_code,headers=headers,background=BackgroundTask(upstream.aclose))
    async def setup(request:Request):
        if not local(request) or not valid(request.path_params.get('access')):return HTMLResponse('Not found.',404)
        if request.path_params.get('file')=='rpg-phone-ca.cer':return FileResponse(STATE/'rpg-phone-ca.cer',media_type='application/x-x509-ca-cert',filename='RPG-Phone-Test.cer')
        app_url=f'https://{host}:3443/?access={access}';cert=f'/setup/{access}/rpg-phone-ca.cer'
        page=f'''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>TableTale phone setup</title><style>body{{font:17px system-ui;max-width:680px;margin:32px auto;padding:20px;background:#10201d;color:#eef0e1;line-height:1.55}}a{{color:#e4c985}}.button{{display:inline-block;padding:15px;background:#e4c985;color:#10201d;border-radius:8px;margin:10px 0}}li{{margin:12px 0}}</style></head><body><h1>TableTale on your phone</h1><p>Your PC handles transcription, speaker recognition and NPC voices locally. A selected cloud model may process permitted NPC text. The microphone uses this phone.</p><h2>1. Trust the phone-test certificate</h2><p>Phone browsers require trusted HTTPS to use the microphone. This certificate was created on your PC for this local test.</p><a class="button" href="{cert}">Download phone-test certificate</a><p><strong>iPhone:</strong> open this page in Safari. After downloading, open Settings → General → VPN &amp; Device Management, install RPG Platform Phone Test. Then Settings → General → About → Certificate Trust Settings → enable full trust for RPG Platform Phone Test.</p><p><strong>Android:</strong> download the certificate, then Settings → Security / Privacy → More security settings → Encryption &amp; credentials → Install a certificate → CA certificate. Menu names vary by phone; search Settings for “install certificate”.</p><h2>2. Open the app</h2><a class="button" href="{html.escape(app_url,quote=True)}">Open TableTale (HTTPS)</a><p>If a certificate warning remains, complete certificate trust before testing the microphone.</p><h2>3. Start voice</h2><ol><li>Choose your campaign, then press Play beside an NPC or open its card.</li><li>Allow microphone access. The NPC waits for you to set the scene.</li><li>Use Start conversation for automatic speaker handling, or a GM/player button to choose the speaker directly.</li><li>Use Pause to stop listening and playback; Resume continues the same conversation.</li><li>Configure text models in Settings → AI models; add cloud API keys on the PC. Set the campaign default from Campaigns → AI model, or an NPC override from Edit NPC → AI model.</li><li>Use headphones to reduce echo. NPC voice configuration is separate from the text model.</li></ol><p>Keep this PC running and your phone on the same Wi-Fi. This test certificate expires in a week; you can remove RPG Platform Phone Test from certificate settings when done.</p></body></html>'''
        return HTMLResponse(page,headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})
    return Starlette(routes=[Route('/{path:path}',proxy,methods=['GET','POST','PUT','PATCH','DELETE','HEAD','OPTIONS'])],lifespan=lifespan),Starlette(routes=[Route('/setup/{access}',setup),Route('/setup/{access}/{file}',setup)])

async def main():
    config=json.loads((STATE/'session.json').read_text('utf-8'));secure,bootstrap=apps(config['host'],config['subnet'],config['access'])
    servers=[uvicorn.Server(uvicorn.Config(secure,host=config['host'],port=3443,ssl_certfile=str(STATE/'server-cert.pem'),ssl_keyfile=str(STATE/'server-key.pem'),access_log=False)),uvicorn.Server(uvicorn.Config(bootstrap,host=config['host'],port=3080,access_log=False))]
    await asyncio.gather(*(s.serve() for s in servers))
if __name__=='__main__':asyncio.run(main())
