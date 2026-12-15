import ipaddress
import http.client, io, json, os, re, secrets, socket, tarfile, time, urllib.request, zipfile
from pathlib import Path, PurePosixPath

ROOT = Path('/state')
OUT = Path('/status')
IN = Path('/commands')
REPO = 'sproft/ytmusic-free-provider'
API = 'https://api.github.com/repos/' + REPO
FIRST = ('v1.2.5','c790dd5ef2d00e98d7e19a5a810f01f47c8178d6')
DOMAIN = 'ytmusic_free'
ACTIONS = ('remove','install','update','check','dt-install','dt-remove')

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
def installed(cid,domain=DOMAIN):
    return run(cid, BASE.replace(DOMAIN,domain)+"""print(mark.read_text() if mark.is_file() and (p/'__init__.py').is_file() and (p/'manifest.json').is_file() else ('foreign' if p.exists() and not mark.exists() else ''))""")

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
    if not re.fullmatch(r'v\d+\.\d+\.\d+',tag) or rel['prerelease'] or rel['draft']:
        raise ValueError('Unbekanntes Releaseformat')
    sha=json.loads(fetch(API+'/commits/'+tag))['sha']
    if not re.fullmatch('[0-9a-f]{40}',sha):
        raise ValueError('Ungültiger Commit')
    return [tag,sha]

def archive(raw,tag,stage,domain=DOMAIN,addr=""):
    files={}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for item in z.infolist():
            parts=PurePosixPath(item.filename).parts
            if item.is_dir():
                continue
            if domain==DT:
                if len(parts)!=2 or parts[1] not in {'__init__.py','manifest.json','client.py','icon.svg','LICENSE'}:
                    continue
            elif len(parts)<3 or parts[1]!=DOMAIN:
                continue
            if '..' in parts or '\\' in item.filename or item.file_size>3000000 or len(files)>100:
                raise ValueError('Ungültiges Archiv')
            name=parts[1] if domain==DT else '/'.join(parts[2:])
            files[name]=z.read(item)
            if sum(map(len,files.values()))>8000000:
                raise ValueError('Provider zu groß')
    if json.loads(files['manifest.json'])['domain']!=domain or not files['__init__.py']:
        raise ValueError('Falscher Provider')
    if domain==DT:
        adapt(files)
        files['.umbrel-ip']=str(ipaddress.IPv4Address(addr)).encode()
    files['.umbrel-version']=tag.encode()
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode='w') as tar:
        for name,data in files.items():
            entry=tarfile.TarInfo(stage+'/'+name)
            entry.size=len(data)
            entry.mode=0o644
            tar.addfile(entry,io.BytesIO(data))
    return buf.getvalue()

def change(cid,release,domain=DOMAIN,addr=''):
    repo=DT_REPO if domain==DT else REPO
    code=BASE.replace(DOMAIN,domain)+"""assert not p.is_symlink() and (not p.exists() or mark.is_file())
"""
    if release:
        tag,sha=release
        cache=ROOT/(sha+'.zip')
        stage='mafree-'+secrets.token_hex(12)
        raw=cache.read_bytes() if cache.exists() else fetch('https://codeload.github.com/'+repo+'/zip/'+sha)
        payload=archive(raw,tag,stage,domain,addr)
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
    for mod in new.glob('*.py'):
        compile(mod.read_bytes(), mod.name, 'exec')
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

def save(s):
    atomic(ROOT/'state.json',json.dumps(s).encode())


DT = 'downtify'
DT_REPO = 'maestrocanello67/downtify-music-provider'
DT_SHA = '9c332bd80e1ff5c81cb843bc2606044ccb6f49b1'
DT_VERSION = DT_SHA[:9] + '-u1'

def endpoint(cid):
    """Match the two official Umbrel mounts, then locate the private service."""
    items = docker('GET','/containers/json')
    ma = next((c for c in items if c.get('Id') == cid), {})
    candidates = []
    for c in items:
        labels = c.get('Labels') or {}
        if (labels.get('com.docker.compose.project') == DT
                and labels.get('com.docker.compose.service') == DT
                and re.fullmatch(r'ghcr.io/henriquesebastiao/downtify(?:[:@].+)?',c['Image'])):
            candidates.append(c)
    if len(candidates) != 1:
        return '', 'Warte auf die offizielle Downtify-App'
    dt = candidates[0]
    def source(c, dest):
        return next((m['Source'].rstrip('/') for m in c.get('Mounts',[])
                     if m['Destination'].rstrip('/') == dest and m['Type']=='bind'), '')
    parent = source(ma,'/media')
    if not parent or source(dt,'/downloads') != parent+'/downtify':
        return '', 'Der gemeinsame Ordner /media/downtify fehlt'
    networks = dt.get('NetworkSettings',{}).get('Networks',{})
    for network in networks.values():
        if network.get('IPAddress'):
            ip = ipaddress.IPv4Address(network['IPAddress'])
            if ip.is_private and not ip.is_loopback and not ip.is_link_local:
                return str(ip), 'Gemeinsamer Ordner erkannt'
    return '', 'Downtify hat keine interne IPv4-Adresse'

def replace_once(data,old,new):
    if data.count(old)!=1:
        raise ValueError('Provider-Schnittstelle geändert')
    return data.replace(old,new)

def adapt(files):
    """Keep the upstream default URL as an alias for the detected container."""
    src = files['__init__.py'].decode()
    src = replace_once(src,'default_value="/downtify-downloads"','default_value="/media/downtify"')
    src = replace_once(src,'return os.path.join(self._library_path, relative_path)', '''root = Path(self._library_path).resolve()
        target = (root / relative_path).resolve()
        if not target.is_relative_to(root):
            raise DowntifyError("Invalid media path")
        return str(target)''')
    client = replace_once(files['client.py'].decode(),'self._base_url = base_url.rstrip("/")',
        '''self._configured_url = base_url.rstrip("/")

    @property
    def _base_url(self):
        if self._configured_url != "http://downtify:8000":
            return self._configured_url
        from pathlib import Path
        from ipaddress import IPv4Address
        try:
            addr = IPv4Address(Path(__file__).with_name(".umbrel-ip").read_text().strip())
        except (OSError, ValueError) as exc:
            raise DowntifyError("Downtify unavailable on Umbrel") from exc
        return f"http://{addr}:8000"''')
    files['__init__.py']=src.encode()
    files['client.py']=client.encode()

def refresh_address(cid,addr):
    # The address is validated as IPv4. Only touch our own marked installation.
    run(cid, BASE.replace('ytmusic_free', DT)+f"""
assert not p.is_symlink() and mark.is_file() and mark.read_text()=={DT_VERSION!r}
dest=p/'.umbrel-ip'
if dest.is_symlink(): raise RuntimeError()
if not dest.exists() or dest.read_text()!={addr!r}:
    import tempfile
    with tempfile.NamedTemporaryFile(dir=p,delete=False,mode='w') as f:
        f.write({addr!r})
    os.chmod(f.name,0o644)
    os.replace(f.name,dest)
""")

def handle_dt(cid,s):
    d=s['dt']
    current=installed(cid,DT)
    d['version']=current
    if current=='foreign':
        d['message']='Fremde Installation bleibt erhalten'
        return
    if not d['enabled']:
        if current:
            change(cid,None,DT)
            s['restart']=cid
            log(s,'Downtify-Provider entfernt')
        d.update(version='',message='Aus')
        return
    addr,msg=endpoint(cid)
    if not addr:
        if current==DT_VERSION:
            refresh_address(cid,'')
        d['message']=msg
        return
    if current!=DT_VERSION or d['force']:
        change(cid,(DT_VERSION,DT_SHA),DT,addr)
        s['restart']=cid
        d.update(version=DT_VERSION,force=False)
        log(s,'Downtify-Provider installiert')
        save(s)
    else:
        refresh_address(cid,addr)
    d['message']='Installiert · '+msg

def tick(s,action):
    dt=s.setdefault('dt',dict(enabled=False,force=False,version='',message='Aus'))
    if action in ('dt-install','dt-remove'):
        dt['enabled']=dt['force']=action=='dt-install'
        dt['pending']=True
    if dt['enabled']:
        dt['message']='Warte auf Music Assistant'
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
            s['message']='Provider installiert' if want else 'Wiederherstellung deaktiviert'
        if dt['enabled'] or dt['version'] or dt.get('pending'):
            try:
                handle_dt(cid,s)
                dt['pending']=False
            except Exception as exc:
                dt['message']='Fehler · '+str(exc)[:100]
                if not s['log'] or dt['message'] not in s['log'][0]:
                    log(s,'Downtify · '+dt['message'])
        if s.get('restart')==cid:
            docker('POST','/containers/'+cid+'/restart?t=20')
            log(s,'Music Assistant neu gestartet')
            s['restart']=''
            if current!='foreign':
                s.update(message='Music Assistant startet …',version=want)
    if action=='check' or time.time()>=s['next']:
        try:
            s['latest']=latest()
            s['next']=time.time()+86400
            log(s,'GitHub geprüft · '+s['latest'][0])
        except Exception as e:
            s['next']=time.time()+3600
            log(s,'Updateprüfung fehlgeschlagen · '+type(e).__name__)

        if dt['enabled']:
            try:
                head=json.loads(fetch('https://api.github.com/repos/'+DT_REPO+'/commits/main'))['sha']
                dt['available']=head!=DT_SHA
            except Exception:
                log(s,'Downtify · Updateprüfung fehlgeschlagen')

def main():
    os.chmod(IN,0o733)
    path=ROOT/'state.json'
    s=json.loads(path.read_text()) if path.exists() else dict(enabled=True,force=False,
        release=FIRST,latest=FIRST,next=0,log=[],connected=False,version='')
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
