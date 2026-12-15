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
        self.state=dict(enabled=True,force=False,release=w.FIRST,latest=w.FIRST,next=10**11,log=[])
        w.ROOT=self.root
    def test_select(self):
        item=dict(Id='a'*64,Labels={'com.docker.compose.project':'music-assistant','com.docker.compose.service':'web'},Image='ghcr.io/music-assistant/server:2.10.16@sha256:a')
        with patch.object(w,'docker',return_value=[item]) as docker:
            self.assertEqual(w.target(),item['Id'])
            docker.return_value=[item,item]
            self.assertIsNone(w.target())
            docker.return_value=[dict(item,Image='other')]
            self.assertIsNone(w.target())
    def test_lifecycle(self):
        s=self.state
        with patch.object(w,'target',return_value='a') as target, patch.object(w,'installed',return_value='') as version, patch.object(w,'change') as change, patch.object(w,'docker') as docker:
            w.tick(s,None)
            version.return_value=w.FIRST[0]
            w.tick(s,None)
            self.assertEqual(docker.call_count,1)
            target.return_value='b'
            version.return_value=''
            w.tick(s,None)
            self.assertEqual(change.call_count,2)
            version.return_value=w.FIRST[0]
            w.tick(s,'remove')
            change.assert_called_with('b',None)
            version.return_value=''
            w.tick(s,None)
            self.assertEqual(change.call_count,3)
            version.return_value='foreign'
            w.tick(s,'install')
            self.assertEqual(change.call_count,3)
    def test_update(self):
        s=self.state
        with patch.object(w,'target',return_value='a'),patch.object(w,'installed',return_value=w.FIRST[0]),patch.object(w,'latest',return_value=['v1.2.10','b'*40]),patch.object(w,'change') as change,patch.object(w,'docker'):
            w.tick(s,'check')
            change.assert_not_called()
            w.tick(s,'update')
            change.assert_called_once_with('a',s['latest'])
    def test_files(self):
        result=io.BytesIO()
        with zipfile.ZipFile(result,'w') as f:
            f.writestr('repo/ytmusic_free/__init__.py','x=1')
            f.writestr('repo/ytmusic_free/manifest.json','{"domain":"ytmusic_free"}')
        base=self.root/'music_assistant'/'providers'
        base.mkdir(parents=True)
        def upload(method,path,data):
            with tarfile.open(fileobj=io.BytesIO(data)) as tar:
                tar.extractall(self.root,filter='data')
        def run(cid,code):
            exec(code.replace('/tmp/',self.root.as_posix()+'/'),{})
        with patch.object(w,'fetch',return_value=result.getvalue()),patch.object(w,'docker',upload),patch.object(w,'run',run),patch('sysconfig.get_path',return_value=str(self.root)):
            w.change('a',w.FIRST)
            w.change('a',w.FIRST)
            self.assertEqual((base/w.DOMAIN/'.umbrel-version').read_text(),w.FIRST[0])
            w.change('a',None)
            self.assertFalse((base/w.DOMAIN).exists())
        with zipfile.ZipFile(result,'a') as f:
            f.writestr('repo/ytmusic_free/../../oops','x')
        with self.assertRaises(ValueError):
            w.archive(result.getvalue(),'v1','stage')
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

    def test_independent_providers_and_address_rotation(self):
        s=self.state
        with patch.object(w,'target',return_value='ma'), patch.object(w,'installed') as version, \
                patch.object(w,'endpoint',return_value=('172.20.1.3','ready')) as ip, \
                patch.object(w,'change') as change, patch.object(w,'refresh_address') as refresh, \
                patch.object(w,'docker') as docker:
            version.side_effect=[w.FIRST[0],'',w.FIRST[0],w.DT_VERSION,w.FIRST[0],w.DT_VERSION]
            w.tick(s,'dt-install')
            change.assert_called_once_with('ma',(w.DT_VERSION,w.DT_SHA),w.DT,'172.20.1.3')
            ip.return_value=('172.20.1.9','ready')
            w.tick(s,None)
            refresh.assert_called_once_with('ma','172.20.1.9')
            self.assertEqual(docker.call_count,1)
            w.tick(s,'dt-remove')
            change.assert_called_with('ma',None,w.DT)
            self.assertFalse(s['dt']['enabled'])
            self.assertEqual(s['version'],w.FIRST[0])
            self.assertTrue(s['enabled'])

    def test_rebuild_once_and_preserve_foreign(self):
        s=self.state
        with patch.object(w,'target',return_value='ma'), patch.object(w,'installed') as version, \
                patch.object(w,'endpoint',return_value=('172.20.1.3','ready')), \
                patch.object(w,'change') as change, patch.object(w,'docker') as docker:
            version.side_effect=['','',w.FIRST[0],'foreign']
            w.tick(s,'dt-install')
            self.assertEqual(change.call_count,2)
            docker.assert_called_once_with('POST','/containers/ma/restart?t=20')
            w.tick(s,'dt-remove')
            self.assertEqual(change.call_count,2)
            self.assertEqual(s['dt']['version'],'foreign')

    def test_real_downtify_source(self):
        # Optional integration fixture: provide a checkout of DT_SHA via the environment.
        if not os.environ.get('DOWNTIFY_FIXTURE'):
            self.skipTest('Set DOWNTIFY_FIXTURE to a provider checkout')
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as archive:
            for name in ('__init__.py','manifest.json','client.py'):
                archive.write(Path(os.environ['DOWNTIFY_FIXTURE'])/name,'repo/'+name)
        data=w.archive(buf.getvalue(),w.DT_VERSION,'stage',w.DT,'172.20.1.3')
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
