from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import secrets, pathlib, json, time
TOKEN=secrets.token_hex(24)
STATUS=pathlib.Path('/status/status.json')
QUEUE=pathlib.Path('/commands')
PAGE=pathlib.Path(__file__).with_name('index.html').read_text(encoding='utf8').replace('TOKEN_VALUE',TOKEN).encode()

class UI(BaseHTTPRequestHandler):
    def send(self,code,content=b'',mime='application/json'):
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'unsafe-inline'; script-src 'nonce-"+TOKEN+"'; frame-ancestors 'self'; base-uri 'none'")
        self.send_header('Content-Length',str(len(content)))
        self.end_headers()
        self.wfile.write(content)
    def do_GET(self):
        path=self.path.split('?')[0]
        if path=='/':
            return self.send(200,PAGE,'text/html; charset=utf-8')
        if path=='/status':
            if not STATUS.exists():
                return self.send(200,b'{}')
            state=json.loads(STATUS.read_text())
            state['stale']=time.time()-state['time']>360
            return self.send(200,json.dumps(state).encode())
        self.send(404)
    def do_POST(self):
        if self.headers.get('X-Action-Key')!=TOKEN:
            return self.send(403)
        if self.path not in ('/install','/remove','/check','/update','/dt-install','/dt-remove'):
            return self.send(404)
        try:
            (QUEUE/self.path[1:]).touch(exist_ok=False)
        except FileExistsError:
            return self.send(409)
        except OSError:
            return self.send(503)
        self.send(202)

if __name__=='__main__':
    ThreadingHTTPServer(('0.0.0.0',8080),UI).serve_forever()
