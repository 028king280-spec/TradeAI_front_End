const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('typescript');
const { NextRequest } = require('next/server');
const root = path.resolve(__dirname, '..');
function load(relative) {
  const filename = path.join(root, relative);
  const mod = new Module(filename, module);
  mod.filename = filename;
  mod.paths = Module._nodeModulePaths(path.dirname(filename));
  const originalRequire = mod.require.bind(mod);
  mod.require = (name) => name.startsWith('@/') ? load(`src/${name.slice(2)}.ts`) : originalRequire(name);
  mod._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
  }).outputText, filename);
  return mod.exports;
}

async function main() {
  const auth = load('src/lib/auth/guardianChatAuth.ts');
  const login = load('src/app/api/guardian/chat/login/route.ts');
  const proxy = load('src/app/api/guardian/chat/[...path]/route.ts');
  const key = 'isolated-test-secret';
  const originalKey = process.env.OPERATOR_SECRET_KEY;
  const originalFetch = global.fetch;
  const request = (keyValue, origin = 'http://localhost:3000') => new NextRequest('http://localhost:3000/api/guardian/chat/login', {
    method: 'POST', headers: { origin, 'content-type': 'application/json' }, body: JSON.stringify({ operatorKey: keyValue }),
  });
  try {
    process.env.OPERATOR_SECRET_KEY = key;
    assert.equal((await login.POST(request('wrong'))).status, 401);
    assert.equal((await login.POST(request(key, 'https://attacker.test'))).status, 403);
    const response = await login.POST(request(key));
    assert.equal(response.status, 200);
    const cookie = response.cookies.get(auth.CHAT_COOKIE).value;
    assert.match(response.headers.get('set-cookie'), /HttpOnly/i);
    assert.ok(!JSON.stringify(await response.json()).includes(key));
    assert.ok(auth.validChatSession(cookie, key));
    assert.ok(!auth.validChatSession(`${cookie}x`, key));
    assert.ok(!auth.validChatSession(auth.issueChatSession(key, 0), key));
    const context = { params: Promise.resolve({ path: ['sessions'] }) };
    let calls = 0;
    global.fetch = async (_url, options) => {
      calls++;
      assert.equal(options.headers['X-AIVOLVE-AUTH-TOKEN'], key);
      return new Response(JSON.stringify({ sessions: [] }), { status: 200 });
    };
    const url = 'http://localhost:3000/api/guardian/chat/sessions';
    assert.equal((await proxy.GET(new NextRequest(url), context)).status, 401);
    assert.equal(calls, 0);
    const headers = { cookie: `${auth.CHAT_COOKIE}=${cookie}` };
    assert.equal((await proxy.GET(new NextRequest(url, { headers }), context)).status, 200);
    assert.equal(calls, 1);
    global.fetch = async () => { throw new Error('offline'); };
    assert.equal((await proxy.GET(new NextRequest(url, { headers }), context)).status, 503);
    delete process.env.OPERATOR_SECRET_KEY;
    assert.equal((await login.POST(request(key))).status, 503);
    console.log('Guardian login/proxy checks passed: credentials, origin, cookie, expiry, tamper, authorization, backend outage and missing configuration.');
  } finally {
    global.fetch = originalFetch;
    if (originalKey === undefined) delete process.env.OPERATOR_SECRET_KEY;
    else process.env.OPERATOR_SECRET_KEY = originalKey;
  }
}
main().catch((error) => { console.error(error); process.exitCode = 1; });
