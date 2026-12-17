import http.client, io, json, os, re, secrets, socket, tarfile, time, urllib.request, zipfile
from pathlib import Path, PurePosixPath

ROOT = Path('/state')
OUT = Path('/status')
IN = Path('/commands')
REPO = 'sproft/ytmusic-free-provider'
API = 'https://api.github.com/repos/' + REPO
TAG = r'v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)'
SHA = r'[0-9a-f]{40}'
DOMAIN = 'ytmusic_free'
ACTIONS = ('remove','install','update','check')

class Engine(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(75)
        self.sock.connect('/var/run/docker.sock')

def docker(method, path, body=None):
    con = Engine('localhost')
    binary = isinstance(body,bytes)
    try:
        con.request(method,path,body if binary or body is None else json.dumps(body),
                    {'Content-Type':'application/x-tar' if binary else 'application/json'})
        r = con.getresponse()
        data = r.read()
        if r.status >= 300:
            raise RuntimeError('Docker HTTP ' + str(r.status))
        if r.getheader('Content-Type','').startswith('application/json') and data:
            return json.loads(data)
        return data
    finally:
        con.close()

def target():
    found = []
    for c in docker('GET','/containers/json'):
        labels = c.get('Labels') or {}
        if (labels.get('com.docker.compose.project') == 'music-assistant'
            and labels.get('com.docker.compose.service') == 'web'
            and re.fullmatch(r'ghcr.io/music-assistant/server(?:[:@].+)?',c['Image'])
            and re.fullmatch('[a-f0-9]{64}',c['Id'])):
            found.append(c['Id'])
    return found[0] if len(found)==1 else None

def run(cid,code):
    obj = docker('POST','/containers/'+cid+'/exec',dict(AttachStdout=True,
        AttachStderr=True,Tty=True,User='0:0',Cmd=['/app/venv/bin/python','-I','-c',code]))
    path = '/exec/'+obj['Id']
    out = docker('POST',path+'/start',dict(Detach=False,Tty=True))
    if docker('GET',path+'/json')['ExitCode'] != 0:
        raise RuntimeError('Provider-Dateien im MA-Container prüfen')
    return out.decode().strip()

BASE = """import sysconfig, pathlib, shutil, os
base=pathlib.Path(sysconfig.get_path('purelib'))/'music_assistant'/'providers'
assert base.is_dir()
p=base/'ytmusic_free'
mark=p/'.umbrel-version'
"""
def installed(cid):
    return run(cid, BASE+"""print(mark.read_text() if mark.is_file() and (p/'__init__.py').is_file() and (p/'manifest.json').is_file() else ('foreign' if p.exists() and not mark.exists() else ''))""")

def fetch(url,limit=12000000):
    req=urllib.request.Request(url,headers={'User-Agent':'mrrioes-ytmusic'})
    with urllib.request.urlopen(req,timeout=25) as response:
        data=response.read(limit+1)
        if len(data)>limit:
            raise ValueError('Download zu groß')
        return data

def latest():
    rel=json.loads(fetch(API+'/releases/latest'))
    tag=rel['tag_name']
    if not re.fullmatch(TAG,tag) or rel['prerelease'] or rel['draft']:
        raise ValueError('Unbekanntes Releaseformat')
    sha=json.loads(fetch(API+'/commits/'+tag))['sha']
    if not re.fullmatch(SHA,sha):
        raise ValueError('Ungültiger Commit')
    return [tag,sha]

def archive(raw,tag,stage):
    files={}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for item in z.infolist():
            parts=PurePosixPath(item.filename).parts
            if len(parts)<3 or parts[1]!=DOMAIN or item.is_dir():
                continue
            if '..' in parts or '\\' in item.filename or item.file_size>3000000 or len(files)>100:
                raise ValueError('Ungültiges Archiv')
            name='/'.join(parts[2:])
            files[name]=z.read(item)
            if sum(map(len,files.values()))>8000000:
                raise ValueError('Provider zu groß')
    if json.loads(files['manifest.json'])['domain']!=DOMAIN or not files['__init__.py']:
        raise ValueError('Falscher Provider')
    files['.umbrel-version']=tag.encode()
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode='w') as tar:
        for name,data in files.items():
            entry=tarfile.TarInfo(stage+'/'+name)
            entry.size=len(data)
            entry.mode=0o644
            tar.addfile(entry,io.BytesIO(data))
    return buf.getvalue()

def change(cid,release):
    code=BASE+"""assert not p.is_symlink() and (not p.exists() or mark.is_file())
"""
    if release:
        tag,sha=release
        cache=ROOT/(sha+'.zip')
        stage='mafree-'+secrets.token_hex(12)
        raw=cache.read_bytes() if cache.exists() else fetch('https://codeload.github.com/'+REPO+'/zip/'+sha)
        payload=archive(raw,tag,stage)
        if not cache.exists():
            atomic(cache,raw)
        docker('PUT','/containers/'+cid+'/archive?path=/tmp',payload)
        code+=f"""src=pathlib.Path('/tmp/{stage}')
import tempfile
with tempfile.TemporaryDirectory(dir=base) as tmp:
    new=pathlib.Path(tmp)/'new'
    old=pathlib.Path(tmp)/'old'
    shutil.copytree(src,new)
    shutil.rmtree(src)
    compile((new/'__init__.py').read_bytes(), 'provider', 'exec')
    if p.exists(): p.rename(old)
    try: new.rename(p)
    except Exception:
        if old.exists(): old.rename(p)
        raise
"""
    else:
        code+='if p.exists(): shutil.rmtree(p)\n'
    run(cid,code)

def atomic(path,data):
    temp=path.with_suffix('.tmp')
    temp.write_bytes(data)
    temp.replace(path)

def log(s,msg):
    s['log']=([time.strftime('%d.%m. %H:%M')+' · '+msg]+s['log'])[:40]

def newer(a,b):
    return tuple(map(int,a[1:].split('.')))>tuple(map(int,b[1:].split('.')))

def bundled_release():
    tag=os.environ['YTMUSIC_BUNDLED_TAG']
    sha=os.environ['YTMUSIC_BUNDLED_COMMIT']
    if not re.fullmatch(TAG,tag) or not re.fullmatch(SHA,sha):
        raise ValueError('Ungültige gebündelte Provider-Version')
    return (tag,sha)

def load_state(bundled):
    path=ROOT/'state.json'
    if not path.exists():
        return dict(enabled=True,force=False,release=bundled,latest=bundled,next=0,
                    log=[],connected=False,version='')
    s=json.loads(path.read_text())
    # A new bundled version is only shipped when the user installs an Umbrel
    # app update. Keep disabled installs disabled, and never downgrade anyone
    # who already chose a newer release via this app's web UI.
    if s['enabled'] and newer(bundled[0],s['release'][0]):
        s['release']=bundled
    if newer(bundled[0],s['latest'][0]):
        s['latest']=bundled
    return s

def save(s):
    atomic(ROOT/'state.json',json.dumps(s).encode())

def tick(s,action):
    if action=='remove':
        s.update(enabled=False,force=False)
    if action=='install':
        s.update(enabled=True,force=True)
    if action=='update' and s['enabled'] and newer(s['latest'][0],s['release'][0]):
        s.update(release=s['latest'],force=True)
    save(s)
    cid=target()
    s.update(connected=bool(cid),version='',message='Warte auf die offizielle Music-Assistant-App')
    if cid:
        current=installed(cid)
        s['version']=current
        if current=='foreign':
            s['message']='Fremde Installation erkannt. Keine Änderung.'
        else:
            want=s['release'][0] if s['enabled'] else ''
            if current!=want or s['force']:
                change(cid,s['release'] if want else None)
                s.update(force=False,restart=cid)
                save(s)
            if s.get('restart')==cid:
                docker('POST','/containers/'+cid+'/restart?t=20')
                log(s,('Installiert '+want if want else 'Provider entfernt')+' · MA neu gestartet')
                s.update(restart='',message='Music Assistant startet …',version=want)
            else:
                s['message']='Provider installiert' if want else 'Wiederherstellung deaktiviert'
    if action=='check' or time.time()>=s['next']:
        try:
            found=latest()
            if newer(found[0],s['latest'][0]):
                s['latest']=found
            s['next']=time.time()+86400
            log(s,'GitHub geprüft · '+found[0])
        except Exception as e:
            s['next']=time.time()+3600
            log(s,'Updateprüfung fehlgeschlagen · '+type(e).__name__)

def main():
    os.chmod(IN,0o733)
    s=load_state(bundled_release())
    due=0
    while True:
        action=next((a for a in ACTIONS if (IN/a).is_file()),None)
        if action or time.time()>=due:
            if action:
                (IN/action).unlink()
                log(s,'Auftrag · '+action)
            try:
                tick(s,action)
                due=time.time()+60
            except Exception as e:
                s['message']='Fehler · '+(str(e) if isinstance(e,RuntimeError) else type(e).__name__)
                if not s['log'] or s['message'] not in s['log'][0]:
                    log(s,s['message'])
                due=time.time()+300
            s['update']=newer(s['latest'][0],s['release'][0])
            s['time']=time.time()
            save(s)
            atomic(OUT/'status.json',json.dumps(s).encode())
        time.sleep(2)

if __name__=='__main__':
    main()
