const { spawn } = require('node:child_process');
const assert = require('node:assert/strict');
const server = spawn(process.execPath, ['node_modules/next/dist/bin/next', 'start', '-H', '127.0.0.1', '-p', '3103'], { stdio: 'pipe' });
server.stderr.on('data', b => process.stderr.write(b));
server.stdout.on('data', b => process.stdout.write(b));
(async () => {
 try {
  await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('Server timeout')),30000);server.stdout.on('data',b=>{if(b.toString().includes('Ready')){clearTimeout(timer);resolve();}});server.on('exit',code=>reject(Error(`Server exited ${code}`)));});
  for(const [path,location] of [['/search?q=REL','/stocks?q=REL'],['/stocks/RELIANCE','/stocks?symbol=RELIANCE'],['/ai-insights?symbol=TCS','/stocks?symbol=TCS']]) {
    const response=await fetch(`http://127.0.0.1:3103${path}`,{redirect:'manual'});
    const body=await response.text();
    assert(response.status===307 || (response.status===200 && body.includes(location)),`${path}: redirect failed ${response.status}`);
    if(response.status===307) assert.equal(response.headers.get('location'),location);
  }
  const workspace=await fetch('http://127.0.0.1:3103/stocks');
  assert.equal(workspace.status,200);
  assert((await workspace.text()).includes('Loading stocks'), 'stock page suspense fallback is rendered');
  console.log('PASS: 3 legacy route redirects and unified workspace server rendering');
 } finally {server.kill('SIGTERM');}
})().catch(e=>{console.error(e);process.exitCode=1;});
