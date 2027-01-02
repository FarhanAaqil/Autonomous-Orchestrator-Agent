const {test} = require('node:test');
const assert = require('node:assert/strict');
const {apiOrigin, healthy, internal, external} = require('./endpoint');
test('one configured origin without embedded credentials', () => {
  assert.equal(apiOrigin(), 'http://127.0.0.1:8080');
  assert.equal(apiOrigin('http://localhost:8081'), 'http://localhost:8081');
  for (const url of ['http://example.com','https://user:secret@example.com','file:///tmp','https://example.com/path']) assert.throws(() => apiOrigin(url));
});
test('health identifies this service rather than any successful HTTP response', () => {
  assert.equal(healthy({status:'ok',version:'1.0.0'}), false);
  assert.equal(healthy({service:'toji-orchestrator',status:'ok',version:'1.0.0'}), true);
});
test('navigation and external targets stay within their allowlists', () => {
  assert.equal(internal('http://127.0.0.1:8080/ui','http://127.0.0.1:8080'),true);
  assert.equal(internal('https://evil.example','http://127.0.0.1:8080'),false);
  for (const url of ['javascript:alert(1)','file:///tmp','https://github.com.evil.example/FarhanAaqil/orchestrator_agent']) assert.equal(external(url),false);
});

test('only accept account exports created by the workspace', () => {
  const origin = 'http://localhost:8080';
  const {accountExport} = require('./endpoint');
  const item = {getURL:()=> 'blob:' + origin + '/id',getMimeType:()=> 'application/json',getFilename:()=> 'toji-account.json'};
  assert.equal(accountExport(item, origin), true);
  const report = {...item,getMimeType:()=> 'text/markdown',getFilename:()=> 'toji-response.md'};
  assert.equal(accountExport(report,origin),true);
  assert.equal(accountExport(report,origin+'1'),false);
  assert.equal(accountExport({...report,getFilename:()=> 'toji-response.exe'},origin),false);
  assert.equal(external('https://github.com/FarhanAaqil/Autonomous-Orchestrator-Agent/pull/35'),true);
  assert.equal(external('https://github.com/login/oauth/authorize'),false);
  assert.equal(accountExport(item, origin+'1'), false);
  assert.equal(accountExport({...item,getFilename:()=> 'other.exe'}, origin), false);
});
test('browser handoff requires the expected authorization endpoint and PKCE', () => {
  const {authorizationTarget} = require('./endpoint');
  const url = 'https://github.com/login/oauth/authorize?state=s&client_id=c&redirect_uri=https://fixture.example&code_challenge=x&code_challenge_method=S256';
  assert.equal(authorizationTarget(url), true);
  assert.equal(authorizationTarget(url.replace('github.com','github.com.example')), false);
  assert.equal(authorizationTarget(url.replace('S256','plain')), false);
});

test('only the expected local browser return completes sign-in', () => {
  const {validate,receive} = require('./handoff');
  const state = 's'.repeat(43);
  const url = 'https://github.com/login/oauth/authorize?response_type=code&state='+state+'&client_id=c&redirect_uri=http://127.0.0.1:42357/toji/callback&code_challenge=x&code_challenge_method=S256';
  assert.equal(validate(url),state);
  assert.throws(()=>validate(url.replace('127.0.0.1','example.com')));
  const request = {headers:{host:'127.0.0.1:42357'},method:'GET',url:'/toji/callback?state='+state+'&code=ok'};
  assert.deepEqual(receive(request,state),{state,code:'ok'});
  assert.equal(receive(request,'different'),null);
  assert.equal(receive({...request,headers:{host:'example.com'}},state),null);
  assert.deepEqual(receive({...request,url:request.url+'&code=duplicate'},state),{cancelled:true});
});
