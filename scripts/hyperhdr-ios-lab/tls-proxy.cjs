// Laboratory reproduction of the transport in Umbrel's LAN HTTPS ingress.
const https = require('node:https');
const fs = require('node:fs');
const {createProxyMiddleware} = require('http-proxy-middleware');
const options = {key: fs.readFileSync(process.env.TEST_KEY), cert: fs.readFileSync(process.env.TEST_CERT)};
for (const [front, back] of [[18443, 18090], [18444, 18091]]) {
  const proxy = createProxyMiddleware({target: 'http://127.0.0.1:' + back, ws: false,
    changeOrigin: false, agent: false, xfwd: false, headers: {'x-forwarded-proto': 'https'}});
  const server = https.createServer(options, (req, res) => proxy(req, res, () => {
    res.statusCode = 502;
    res.end();
  }));
  server.on('upgrade', (req, socket, head) => proxy.upgrade(req, socket, head));
  server.listen(front, '127.0.0.1');
}
