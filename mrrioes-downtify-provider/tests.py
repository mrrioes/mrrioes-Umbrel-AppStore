import io, json, tempfile, threading, unittest, zipfile, tarfile, sys, os
from pathlib import Path
from unittest.mock import patch, Mock
from http.client import HTTPConnection
import worker as w
from ui import web

class Tests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.state=dict(enabled=True,force=False,latest='',next=10**11,log=[])
        w.ROOT=self.root
    def test_select(self):
        item=dict(Id='a'*64,Labels={'com.docker.compose.project':'music-assistant','com.docker.compose.service':'web'},Image='ghcr.io/music-assistant/server:2.10.16@sha256:a')
        with patch.object(w,'docker',return_value=[item]) as docker:
            self.assertEqual(w.target(),item['Id'])
            docker.return_value=[item,item]
            self.assertIsNone(w.target())
            docker.return_value=[dict(item,Image='other')]
            self.assertIsNone(w.target())
    def test_shared_folder_and_private_service(self):
        ma=dict(Id='a',Mounts=[dict(Type='bind',Source='/store/downloads',Destination='/media')])
        dt=dict(Id='d',Image='ghcr.io/henriquesebastiao/downtify:3.15.0',
                Labels={'com.docker.compose.project':'downtify','com.docker.compose.service':'downtify'},
                Mounts=[dict(Type='bind',Source='/store/downloads/downtify',Destination='/downloads')],
                NetworkSettings={'Networks':{'umbrel':{'IPAddress':'172.20.2.3'}}})
        with patch.object(w,'docker',return_value=[ma,dt]):
            self.assertEqual(w.endpoint('a')[0],'172.20.2.3')
            dt['Mounts'][0]['Source']='/other'
            self.assertFalse(w.endpoint('a')[0])

    def test_lifecycle(self):
        s=self.state
        with patch.object(w,'target',return_value='ma'), patch.object(w,'installed') as version, \
                patch.object(w,'endpoint',return_value=('172.20.1.3','ready')) as ip, \
                patch.object(w,'change') as change, patch.object(w,'refresh_address') as refresh, \
                patch.object(w,'docker') as docker:
            version.side_effect=['',w.DT_VERSION,w.DT_VERSION,'','foreign']
            w.tick(s,None)
            change.assert_called_once_with('ma',(w.DT_VERSION,w.DT_SHA),'172.20.1.3')
            ip.return_value=('172.20.1.9','ready')
            w.tick(s,None)
            refresh.assert_called_once_with('ma','172.20.1.9')
            self.assertEqual(docker.call_count,1)
            w.tick(s,'remove')
            change.assert_called_with('ma',None)
            w.tick(s,None)
            self.assertFalse(s['enabled'])
            w.tick(s,'install')
            self.assertEqual(change.call_count,2)
            self.assertEqual(s['version'],'foreign')

    def test_separate_removal(self):
        base=self.root/'music_assistant'/'providers'
        dt=base/'downtify'
        dt.mkdir(parents=True)
        other=base/'ytmusic_free'
        other.mkdir()
        (other/'__init__.py').write_text('unchanged')
        song=self.root/'media'/'downtify'/'song.mp3'
        song.parent.mkdir(parents=True)
        song.write_bytes(b'unchanged')
        def run(cid,code):
            exec(code,{})
        with patch.object(w,'run',run),patch('sysconfig.get_path',return_value=str(self.root)):
            with self.assertRaises(AssertionError):
                w.change('ma',None)
            (dt/'.mrrioes-downtify-version').write_text(w.DT_VERSION)
            w.change('ma',None)
        self.assertFalse(dt.exists())
        self.assertEqual((other/'__init__.py').read_text(),'unchanged')
        self.assertEqual(song.read_bytes(),b'unchanged')

    def test_real_downtify_source(self):
        # Optional integration fixture: provide a checkout of DT_SHA via the environment.
        if not os.environ.get('DOWNTIFY_FIXTURE'):
            self.skipTest('Set DOWNTIFY_FIXTURE to a provider checkout')
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as archive:
            for name in ('__init__.py','manifest.json','client.py'):
                archive.write(Path(os.environ['DOWNTIFY_FIXTURE'])/name,'repo/'+name)
        data=w.archive(buf.getvalue(),w.DT_VERSION,'stage','172.20.1.3')
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            archive.extractall(self.root,filter='data')
        import ast
        folder=self.root/'stage'
        for file in folder.glob('*.py'):
            compile(file.read_bytes(),file.name,'exec')
        tree=ast.parse((folder/'client.py').read_bytes())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='DowntifyClient')
        cls.body=[n for n in cls.body if getattr(n,'name','') in ('__init__','_base_url')]
        env={'__file__':str(folder/'client.py'),'DowntifyError':RuntimeError}
        exec('from __future__ import annotations\n'+ast.unparse(cls),env)
        client=env['DowntifyClient'](None,'http://downtify:8000')
        self.assertEqual(client._base_url,'http://172.20.1.3:8000')
        (folder/'.umbrel-ip').write_text('172.21.1.7')
        self.assertEqual(client._base_url,'http://172.21.1.7:8000')
        (folder/'.umbrel-ip').write_text('')
        with self.assertRaises(RuntimeError):
            _=client._base_url

    def test_ui(self):
        web.QUEUE=self.root
        server=web.ThreadingHTTPServer(('127.0.0.1',0),web.UI)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            for method,path,key,status in [('GET','/',False,200),('POST','/remove',False,403),('POST','/other',True,404),('POST','/check',True,202)]:
                con=HTTPConnection(*server.server_address)
                con.request(method,path,headers={'X-Action-Key':web.TOKEN} if key else {})
                r=con.getresponse()
                self.assertEqual(r.status,status)
                r.read()
                con.close()
            self.assertTrue((self.root/'check').exists())
        finally:
            server.shutdown()
            server.server_close()
if __name__=='__main__':
    unittest.main()
