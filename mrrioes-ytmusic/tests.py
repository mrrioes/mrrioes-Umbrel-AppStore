import io, json, tempfile, threading, unittest, zipfile, tarfile, sys, os
from pathlib import Path
from unittest.mock import patch, Mock
from http.client import HTTPConnection
from hooks import worker as w
from ui import web

OLD=('v1.2.5','a'*40)
BUNDLED=('v1.2.6','b'*40)
NEWER=('v1.2.10','c'*40)

class Tests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.state=dict(enabled=True,force=False,release=OLD,latest=OLD,next=10**11,log=[])
        root=patch.object(w,'ROOT',self.root)
        root.start()
        self.addCleanup(root.stop)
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
            version.return_value=OLD[0]
            w.tick(s,None)
            self.assertEqual(docker.call_count,1)
            target.return_value='b'
            version.return_value=''
            w.tick(s,None)
            self.assertEqual(change.call_count,2)
            version.return_value=OLD[0]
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
        with patch.object(w,'target',return_value='a'),patch.object(w,'installed',return_value=OLD[0]),patch.object(w,'latest',return_value=['v1.2.10','b'*40]),patch.object(w,'change') as change,patch.object(w,'docker'):
            w.tick(s,'check')
            change.assert_not_called()
            w.tick(s,'update')
            change.assert_called_once_with('a',s['latest'])
    def test_bundled_pin(self):
        env={'YTMUSIC_BUNDLED_TAG':BUNDLED[0],'YTMUSIC_BUNDLED_COMMIT':BUNDLED[1]}
        with patch.dict(os.environ,env):
            self.assertEqual(w.bundled_release(),BUNDLED)
            with patch.dict(os.environ,{'YTMUSIC_BUNDLED_TAG':'dev'}):
                with self.assertRaises(ValueError):
                    w.bundled_release()
        self.assertEqual(w.load_state(BUNDLED)['release'],BUNDLED)

    def test_native_update_managed(self):
        w.save(self.state)
        s=w.load_state(BUNDLED)
        self.assertEqual(s['release'],BUNDLED)
        with patch.object(w,'target',return_value='a'),patch.object(w,'installed',side_effect=[OLD[0],BUNDLED[0]]),patch.object(w,'change') as change,patch.object(w,'docker') as docker:
            w.tick(s,None)
            w.tick(s,None)
            change.assert_called_once_with('a',BUNDLED)
            docker.assert_called_once_with('POST','/containers/a/restart?t=20')

    def test_native_update_no_downgrade_or_reenable(self):
        self.state.update(release=NEWER,latest=NEWER)
        w.save(self.state)
        s=w.load_state(BUNDLED)
        self.assertEqual(s,self.load_dict())
        with patch.object(w,'target',return_value='a'),patch.object(w,'installed',return_value=NEWER[0]),patch.object(w,'change') as change,patch.object(w,'docker') as docker:
            w.tick(s,None)
            change.assert_not_called()
            docker.assert_not_called()
        self.state.update(enabled=False,release=OLD,latest=OLD)
        w.save(self.state)
        s=w.load_state(BUNDLED)
        self.assertFalse(s['enabled'])
        self.assertEqual(tuple(s['release']),OLD)
        self.assertEqual(s['latest'],BUNDLED)
        with patch.object(w,'target',return_value='a'),patch.object(w,'installed',return_value=''),patch.object(w,'change') as change,patch.object(w,'docker') as docker:
            w.tick(s,None)
            change.assert_not_called()
            docker.assert_not_called()

    def load_dict(self):
        return json.loads((self.root/'state.json').read_text())

    def test_native_update_foreign_provider(self):
        w.save(self.state)
        s=w.load_state(BUNDLED)
        with patch.object(w,'target',return_value='a'),patch.object(w,'installed',return_value='foreign'),patch.object(w,'change') as change,patch.object(w,'docker') as docker:
            w.tick(s,None)
            change.assert_not_called()
            docker.assert_not_called()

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
            w.change('a',OLD)
            w.change('a',OLD)
            self.assertEqual((base/w.DOMAIN/'.umbrel-version').read_text(),OLD[0])
            w.change('a',None)
            self.assertFalse((base/w.DOMAIN).exists())
        with zipfile.ZipFile(result,'a') as f:
            f.writestr('repo/ytmusic_free/../../oops','x')
        with self.assertRaises(ValueError):
            w.archive(result.getvalue(),'v1','stage')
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
