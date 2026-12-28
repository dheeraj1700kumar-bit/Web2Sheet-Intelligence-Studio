"""Free-only, opt-in Web2Sheet provider gateway. Standard-library implementation.

No network use on import. Only fixed endpoints; never reads arbitrary URLs or
runs model-proposed tools. All outputs are unverified drafts. No keys in logs.
"""
import base64
import contextlib
import ctypes
import dataclasses
import hashlib
import http.client
import json
import os
import sqlite3
import tempfile
import time
import urllib.request
import urllib.error
from pathlib import Path

VERSION = 'gateway-v1'
MODELS = {
    'free_router': ('openrouter', 'openrouter/free', False),
    'gemma4': ('openrouter', 'google/gemma-4-31b-it:free', False),
    'glm': ('openrouter', 'z-ai/glm-5.3:free', False),
    'nemotron': ('openrouter', 'nvidia/nemotron-3-ultra-550b-a55b:free', False),
    'helium': ('google', 'gemini-helium', True),
    'flash': ('google', 'gemini-3.5-flash-lite', True),
}
ROUTES = {
    'strategy': ('free_router', 'glm', 'flash', 'nemotron', 'helium', 'gemma4'),
    'bulk': ('flash', 'free_router', 'glm', 'helium', 'gemma4'),
    'planning': ('free_router', 'glm', 'flash', 'nemotron', 'gemma4'),
    'vision': ('flash', 'helium'),
}
URLS = {
    'openrouter': 'https://openrouter.ai/api/v1/chat/completions',
    'openrouter_decisions': 'https://openrouter.ai/api/v1/decisions',
    'google': 'https://generativelanguage.googleapis.com/v1beta/interactions',
}
# Conservative app-local ceilings, not entitlements or remote billing caps.
LIMITS = {'openrouter': (10, 40), 'google': (5, 20)}
MAX_RESPONSE = 2 * 1024 * 1024
MAX_IMAGE = 2 * 1024 * 1024

class GatewayError(RuntimeError):
    """Safe, human-facing error message (never raw upstream response)."""

class ProviderError(GatewayError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)

@dataclasses.dataclass
class Result:
    model: str
    provider: str
    text: str
    cached: bool = False
    elapsed_ms: int = 0
    attempts: int = 0

def home():
    custom = os.environ.get('W2S_AI_HOME')
    return Path(custom).expanduser().resolve() if custom else Path(os.environ.get('LOCALAPPDATA', str(Path.home() / '.local' / 'share'))) / 'Web2Sheet Studio' / 'ai_gateway'

def defaults():
    return {'openrouter_key': '', 'google_key': '', 'google_unbilled': False,
            'public_text': False, 'public_media': False, 'local_fallback': False, 'allow_free_router': False}

def _dpapi(raw, decrypt=False):
    """Same-Windows-user encrypted credentials, not cross-machine portable."""
    if os.name != 'nt':
        raise GatewayError('Credential setup is available on the Windows installation.')
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_ubyte))]
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    inp = Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    out = Blob()
    pointer = ctypes.POINTER(Blob)
    if decrypt:
        func = crypt.CryptUnprotectData
        func.argtypes = [pointer, ctypes.c_void_p, pointer, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, pointer]
        args = (ctypes.byref(inp), None, None, None, None, 1, ctypes.byref(out))
    else:
        func = crypt.CryptProtectData
        func.argtypes = [pointer, wintypes.LPCWSTR, pointer, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, pointer]
        args = (ctypes.byref(inp), 'Web2Sheet AI provider credentials', None, None, None, 1, ctypes.byref(out))
    func.restype = wintypes.BOOL
    if not func(*args):
        raise GatewayError('Could not access encrypted provider settings for this Windows user.')
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))

def settings(root=None):
    path = (Path(root) if root else home()) / 'settings.dpapi'
    if not path.exists():
        return defaults()
    try:
        data = json.loads(_dpapi(path.read_bytes(), decrypt=True))
        return {k: data.get(k, v) for k, v in defaults().items()}
    except Exception:
        raise GatewayError('AI provider settings could not be opened. Reconfigure from the Windows AI setup shortcut.') from None

def save_settings(cfg, root=None):
    folder = Path(root) if root else home()
    folder.mkdir(parents=True, exist_ok=True)
    out = defaults()
    for k, v in out.items():
        supplied = cfg.get(k, v)
        if isinstance(v, bool):
            if type(supplied) is not bool:
                raise GatewayError('Invalid provider option.')
        else:
            if not isinstance(supplied, str) or len(supplied) > 512 or any(ord(c) < 33 or ord(c) > 126 for c in supplied):
                raise GatewayError('The API key must be pasted as a single uninterrupted string.')
        out[k] = supplied
    if out['google_key'] and not out['google_unbilled']:
        raise GatewayError('Google requires a confirmed unbilled Free Tier project.')
    if out['public_media'] and not out['google_key']:
        raise GatewayError('Cloud vision requires a Google key and the free-project confirmation.')
    data = _dpapi(json.dumps(out).encode())
    fd, name = tempfile.mkstemp(dir=folder, prefix='.settings-')
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
        os.replace(name, folder / 'settings.dpapi')
    finally:
        Path(name).unlink(missing_ok=True)

def configured(cfg, provider):
    return bool(cfg['openrouter_key']) if provider == 'openrouter' else bool(cfg['google_key'] and cfg['google_unbilled'])

def public_status():
    try:
        cfg = settings()
        return {'openrouter_configured': configured(cfg, 'openrouter'),
                'google_configured': configured(cfg, 'google'),
                'public_text_enabled': bool(cfg['public_text']),
                'public_media_enabled': bool(cfg['public_media']),
                'local_fallback_enabled': bool(cfg['local_fallback']),
                'note': 'Configured does not mean a successful live test. Open the AI Provider Setup shortcut.'}
    except GatewayError:
        return {'note': 'Provider settings unavailable; open AI Provider Setup.'}

def vision_mode(cloud_authorized=False):
    cfg = settings()
    if cloud_authorized:
        if cfg['public_media'] and configured(cfg, 'google'):
            return 'cloud'
        raise GatewayError('Cloud vision is disabled or Google is not set up. Open AI Provider Setup.')
    if cfg['local_fallback']:
        return 'local'
    raise GatewayError('Visual AI is not enabled for this input. Open AI Provider Setup; cloud requires separate permission or use optional local Ollama.')

def image_mime(data):
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return 'image/webp'
    raise GatewayError('Use an approved PNG, JPEG or WebP image.')

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def request_json(provider, payload, key, timeout):
    headers = {'Content-Type': 'application/json', 'Accept': 'application/json'}
    if provider == 'google':
        headers['x-goog-api-key'] = key
    elif provider in ('openrouter','openrouter_decisions'):
        headers['Authorization'] = 'Bearer ' + key
    else:
        raise GatewayError('Unknown provider blocked.')
    req = urllib.request.Request(URLS[provider], data=json.dumps(payload, ensure_ascii=False).encode(), headers=headers, method='POST')
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as res:
            data = res.read(MAX_RESPONSE + 1)
            if len(data) > MAX_RESPONSE:
                raise ProviderError('invalid', 'Response exceeded safe size.')
            answer = json.loads(data)
            if not isinstance(answer, dict):
                raise ValueError('Not an object')
            return answer
    except urllib.error.HTTPError as exc:
        # Never read, format or retain upstream error bodies or URLs.
        code = exc.code
        labels = {401:'Key rejected',403:'Permission or regional access denied',404:'Model not available',
                  503:'Provider temporarily unavailable',
                  402:'Credit/payment required',429:'Provider quota or capacity reached'}
        raise ProviderError(code, labels.get(code, 'Provider HTTP error ' + str(code))) from None
    except (TimeoutError, OSError, urllib.error.URLError, http.client.HTTPException):
        raise ProviderError('timeout', 'Network unavailable or provider timed out.') from None
    except (ValueError, TypeError):
        raise ProviderError('invalid', 'Provider response was invalid.') from None

class Gateway:
    def __init__(self, root=None, cfg=None, transport=request_json):
        self.root = Path(root) if root else home()
        self.cfg = settings(self.root) if cfg is None else {**defaults(), **cfg}
        self.transport = transport
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / 'usage_cache.sqlite'
        with self.connect() as c:
            c.execute('PRAGMA journal_mode=WAL')
            c.executescript('''
              CREATE TABLE IF NOT EXISTS calls(provider TEXT NOT NULL, ts REAL NOT NULL);
              CREATE INDEX IF NOT EXISTS call_window ON calls(provider,ts);
              CREATE TABLE IF NOT EXISTS cooldown(provider TEXT PRIMARY KEY, until_ts REAL NOT NULL);
              CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, model TEXT NOT NULL, provider TEXT NOT NULL,
                  response TEXT NOT NULL, ts REAL NOT NULL);
            ''')

    @contextlib.contextmanager
    def connect(self):
        c = sqlite3.connect(self.db, timeout=10)
        try:
            with c:
                yield c
        finally:
            c.close()

    def reserve(self, provider, model=None):
        now = time.time()
        minute, day = LIMITS[provider]
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('DELETE FROM calls WHERE ts<?', (now-86400,))
            c.execute('DELETE FROM cooldown WHERE until_ts<=?', (now,))
            cool = c.execute('SELECT max(until_ts) FROM cooldown WHERE provider IN (?,?)',
                             (provider, self.model_scope(provider,model))).fetchone()
            if cool and cool[0] is not None and cool[0] > now:
                return False
            n = c.execute('SELECT count(*) FROM calls WHERE provider=? AND ts>?', (provider, now-60)).fetchone()[0]
            total = c.execute('SELECT count(*) FROM calls WHERE provider=?', (provider,)).fetchone()[0]
            if n >= minute or total >= day:
                return False
            c.execute('INSERT INTO calls VALUES (?,?)', (provider, now))
        return True

    @staticmethod
    def model_scope(provider,model):
        return 'model:'+provider+':'+str(model)

    def cooldown(self, provider, model=None, seconds=120):
        scope=self.model_scope(provider,model) if model else provider
        with self.connect() as c:
            c.execute('INSERT INTO cooldown VALUES (?,?) ON CONFLICT(provider) DO UPDATE SET until_ts=max(until_ts,excluded.until_ts)',
                      (scope, time.time()+seconds))

    def wait_reason(self,provider,model):
        now=time.time()
        with self.connect() as c:
            cool=c.execute('SELECT max(until_ts) FROM cooldown WHERE provider IN (?,?)',
                           (provider,self.model_scope(provider,model))).fetchone()[0]
            if cool is not None and cool>now:
                return f'cooldown: wait {int(cool-now)+1}s before retrying this model/provider'
            return 'local usage cap reached; wait for the rolling window to reset'

    def usage(self):
        with self.connect() as c:
            return {p: {'requests_24h': c.execute('SELECT count(*) FROM calls WHERE provider=? AND ts>?',(p,time.time()-86400)).fetchone()[0],
                        'local_cap_24h': LIMITS[p][1]} for p in LIMITS}

    def get_cache(self, key):
        with self.connect() as c:
            r = c.execute('SELECT model,provider,response FROM cache WHERE key=?', (key,)).fetchone()
            if r:
                c.execute('UPDATE cache SET ts=? WHERE key=?', (time.time(),key))
                return Result(r[0],r[1],r[2],cached=True)
        return None

    def remember(self, key, result):
        with self.connect() as c:
            c.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?,?,?)',(key,result.model,result.provider,result.text,time.time()))
            c.execute('DELETE FROM cache WHERE key IN (SELECT key FROM cache ORDER BY ts DESC LIMIT -1 OFFSET 1000)')

    def complete(self, task, system, prompt, *, image=None, public_approved=False,
                 override_model=None, cache=True, validate=None, max_tokens=3000, max_attempts=3):
        if task not in ROUTES:
            raise GatewayError('Unknown task type.')
        if not public_approved:
            raise GatewayError('Cloud transmission was not approved for this exact input.')
        if not self.cfg['public_media' if image is not None else 'public_text']:
            raise GatewayError('Cloud processing is disabled. Open AI Provider Setup.')
        if image is not None and task != 'vision':
            raise GatewayError('Media may only use the dedicated vision route.')
        if task == 'vision' and image is None:
            raise GatewayError('Vision requires an approved image.')
        if image is not None and (not isinstance(image,bytes) or not 0 < len(image) <= MAX_IMAGE):
            raise GatewayError('Cloud image limit: 2 MB. Resize a permitted image.')
        mime = image_mime(image) if image else None
        if len(system)+len(prompt)>45000:
            raise GatewayError('Input exceeds the local batch limit; reduce the evidence batch.')
        if override_model is not None and override_model not in MODELS:
            raise GatewayError('Only the approved free model list is allowed.')
        order = (override_model,) if override_model else ROUTES[task]
        started = time.monotonic()
        errors = []
        skip = set()
        attempts = 0
        max_tokens = max(64,min(int(max_tokens),4096))
        max_attempts=max(1,min(int(max_attempts),3))
        # Search cached results among eligible routes before consuming any API requests.
        eligible = []
        for alias in order:
            provider,model,vision = MODELS[alias]
            if alias=='free_router' and not self.cfg.get('allow_free_router',False):
                continue
            if not configured(self.cfg,provider) or (image is not None and not vision):
                continue
            digest = hashlib.sha256(json.dumps([VERSION,task,provider,model,system,prompt,
                hashlib.sha256(image).hexdigest() if image else None,max_tokens],ensure_ascii=False).encode()).hexdigest()
            eligible.append((provider,model,digest))
            if cache:
                saved=self.get_cache(digest)
                if saved and (validate is None or validate(saved.text)):
                    return saved
        for provider,model,digest in eligible:
            if attempts>=max_attempts or time.monotonic()-started>=45*max_attempts:
                break
            if provider in skip:
                continue
            if not self.reserve(provider,model):
                errors.append(model+': not attempted — '+self.wait_reason(provider,model))
                continue
            attempts += 1
            try:
                used_model=model
                timeout = max(1,min(45,45*max_attempts-(time.monotonic()-started)))
                if provider == 'openrouter':
                    if (not model.endswith(':free') and model!='openrouter/free') or image is not None:
                        raise GatewayError('Paid or media route blocked.')
                    payload = {'model':model,'messages':[{'role':'system','content':system},{'role':'user','content':prompt}],
                               'stream':False,'max_tokens':max_tokens,
                               'provider':{'max_price':{'prompt':0,'completion':0,'request':0,'image':0}},
                               }
                    if model not in ('openrouter/free','google/gemma-4-31b-it:free'):
                        payload['reasoning']={'effort':'low','exclude':True}
                    response=self.transport(provider,payload,self.cfg['openrouter_key'],timeout)
                    if response.get('error'):
                        code=response['error'].get('code','invalid') if isinstance(response['error'],dict) else 'invalid'
                        raise ProviderError(code,'Provider returned an error.')
                    choice=response.get('choices',[{}])[0]
                    if choice.get('finish_reason') != 'stop':
                        raise ProviderError('incomplete','Model output incomplete or filtered.')
                    answer=choice.get('message',{}).get('content')
                    if model=='openrouter/free':
                        used_model=response.get('model','')
                        if (not isinstance(used_model,str) or len(used_model)>160 or not used_model.endswith(':free') or not all(ch.isascii() and (ch.isalnum() or ch in '/_.:-') for ch in used_model)):
                            raise ProviderError('invalid','Free router did not identify a free model; response discarded.')
                else:
                    if not self.cfg['google_unbilled']:
                        raise GatewayError('Unbilled Google project confirmation required.')
                    content=[{'type':'text','text':prompt}]
                    if image:
                        content.append({'type':'image','mime_type':mime,'data':base64.b64encode(image).decode()})
                    payload={'model':model,'input':content,'system_instruction':system,'store':False,
                             'generation_config':{'thinking_level':'low','max_output_tokens':max_tokens}}
                    response=self.transport(provider,payload,self.cfg['google_key'],timeout)
                    if response.get('status')!='completed':
                        raise ProviderError('incomplete','Model output incomplete or filtered.')
                    answer='\n'.join(part['text'] for step in response.get('steps',[]) if step.get('type')=='model_output'
                                     for part in step.get('content',[]) if part.get('type')=='text' and isinstance(part.get('text'),str))
                if not isinstance(answer,str) or not answer.strip() or len(answer)>24000:
                    raise ProviderError('invalid','Model returned empty or oversized text.')
                answer=answer.strip()
                if validate and not validate(answer):
                    raise ProviderError('invalid','Model response failed the requested output validation.')
                result=Result(used_model,provider,answer,elapsed_ms=int((time.monotonic()-started)*1000),attempts=attempts)
                if cache:
                    self.remember(digest,result)
                return result
            except ProviderError as exc:
                errors.append(model+': '+str(exc))
                if str(exc.code) in ('401','402','403','429'):
                    skip.add(provider)
                    if str(exc.code)=='429':
                        self.cooldown(provider)
                elif str(exc.code) in ('timeout','500','502','503','504'):
                    self.cooldown(provider,model)
                elif str(exc.code)=='404':
                    self.cooldown(provider,model,seconds=600)
            except (KeyError, TypeError, IndexError, AttributeError):
                errors.append(model+': invalid response shape')
        detail='; '.join(errors) if errors else 'No approved, configured model is available.'
        raise GatewayError('No free AI result. '+detail+'. Saved evidence is unchanged.')
