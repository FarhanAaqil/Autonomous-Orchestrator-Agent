'use strict';
const http = require('node:http');
const {authorizationTarget} = require('./endpoint');
const host = '127.0.0.1';
const port = 42357;
const callback = 'http://' + host + ':' + port + '/toji/callback';

function validate(value) {
  if (!authorizationTarget(value)) throw new Error('Unexpected sign-in address.');
  const url = new URL(value);
  const query = url.searchParams;
  const state = query.get('state');
  if (query.get('redirect_uri') !== callback || !/^[\w-]{43}$/.test(state)
      || query.get('response_type') !== 'code'
      || [...query.keys()].some(k => query.getAll(k).length !== 1)) {
    throw new Error('Unexpected sign-in request.');
  }
  return state;
}

function receive(request, state) {
  if (request.method !== 'GET' || request.headers.host !== host + ':' + port ||
      !request.url.startsWith('/toji/callback?')) return null;
  const params = new URL(request.url,callback).searchParams;
  if (params.getAll('state').length !== 1 || params.get('state') !== state) return null;
  const codes = params.getAll('code');
  if (params.has('error') || codes.length !== 1 || !codes[0] || codes[0].length > 4096) return {cancelled:true};
  return {code:codes[0],state};
}

function handoff(value, open, signal) {
  const state = validate(value);
  return new Promise((resolve,reject) => {
    const server = http.createServer({maxHeaderSize:8192,headersTimeout:10000},(req,res) => {
      const result = receive(req,state);
      res.writeHead(result ? 200 : 400,{'Content-Type':'text/plain; charset=utf-8','Cache-Control':'no-store',
        'Referrer-Policy':'no-referrer','Content-Security-Policy':"default-src 'none'",Connection:'close'});
      if (!result) return res.end('Invalid or expired return address.');
      res.end(result.cancelled ? 'Sign-in cancelled.' : 'Return to Toji to finish connecting your account.');
      finish(result);
    });
    const abort = () => finish({cancelled:true});
    const timer = setTimeout(abort, 5*60*1000);
    function finish(result) {
      clearTimeout(timer);
      signal.removeEventListener('abort',abort);
      server.close();
      if (result) resolve(result);
      else reject(new Error('Unable to open provider sign-in. Check your browser and local callback port.'));
    }
    signal.addEventListener('abort',abort,{once:true});
    server.on('error',() => finish(null));
    server.listen(port,host,() => {
      if (signal.aborted) return abort();
      open(value).catch(() => finish(null));
    });
  });
}
module.exports = {validate, receive, handoff};
