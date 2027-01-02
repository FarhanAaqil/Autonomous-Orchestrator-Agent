'use strict';
function apiOrigin(value = 'http://127.0.0.1:8080') {
  const url = new URL(value);
  if (url.username || url.password || url.search || url.hash || url.pathname !== '/') throw new Error('Use a plain API origin without credentials, query or path.');
  if (!(url.protocol === 'https:' || (url.protocol === 'http:' && ['127.0.0.1','localhost','[::1]'].includes(url.hostname)))) throw new Error('Use HTTPS, or HTTP on loopback for local development.');
  return url.origin;
}
function healthy(body) {return body?.service === 'toji-orchestrator' && body.status === 'ok' && typeof body.version === 'string' && /^\d+\.\d+\.\d+/.test(body.version);}
function internal(target, origin) {try {return new URL(target).origin === origin;} catch {return false;}}
function external(target) {try {const u = new URL(target);const root = '/FarhanAaqil/orchestrator_agent';return u.protocol === 'https:' && !u.username && !u.password && !u.port && (
  (u.hostname === 'github.com' && (u.pathname === root || u.pathname.startsWith(root + '/') ||
    /^\/[\w-]+\/[\w.-]+(?:\/(?:pull|issues|actions|commit|blob|tree)(?:\/|$)|$)/.test(u.pathname))) ||
  (u.hostname === 'arxiv.org' && /^\/(abs|pdf)\//.test(u.pathname)) ||
  (u.hostname === 'calendar.google.com' && u.pathname.startsWith('/calendar/')) ||
  (u.hostname === 'drive.google.com' && /^\/(file|drive)\//.test(u.pathname)) ||
  (u.hostname === 'docs.google.com' && /^\/(document|spreadsheets|presentation)\/d\//.test(u.pathname))
);} catch {return false;}}
function accountExport(item, origin) {
  const url = item.getURL();
  return url.startsWith('blob:' + origin + '/') && (
    (item.getMimeType() === 'application/json' && item.getFilename() === 'toji-account.json') ||
    (item.getMimeType() === 'text/markdown' && item.getFilename() === 'toji-response.md'));
}
function authorizationTarget(value) {
  try {
    const url = new URL(value);
    const endpoint = url.origin + url.pathname;
    return ['https://github.com/login/oauth/authorize','https://accounts.google.com/o/oauth2/v2/auth'].includes(endpoint)
      && !url.username && !url.password && !url.hash
      && url.searchParams.get('code_challenge_method') === 'S256'
      && ['state','client_id','redirect_uri','code_challenge'].every(name => url.searchParams.get(name));
  } catch {return false;}
}
module.exports = {accountExport, authorizationTarget, apiOrigin, healthy, internal, external};
