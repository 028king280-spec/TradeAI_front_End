// Isolated browser fixtures: never used by production services or ML training.
const { chromium } = require('playwright');
const { spawn } = require('node:child_process');
const assert = require('node:assert/strict');
const server = spawn(process.execPath, ['node_modules/next/dist/bin/next', 'start', '-H', '127.0.0.1', '-p', '3102'], { stdio: 'pipe' });
const analysis = {symbol:'RELIANCE', companyName:'Fixture company', currentPrice:100, dataStatus:'LIVE', dataTimestamp:'2026-12-01T10:00:00+05:30', trend:'Bullish', expectedHigh:{min:105,max:110},expectedLow:{min:90,max:95},technicalIndicators:{rsi:{name:'RSI',currentValue:55,signal:'Bullish',interpretation:'Fixture'}},chartData:{'1D':[]},supportResistance:[],aiInsights:{explanation:'Fixture analysis'},outlookChanges:{risks:[]}};
(async () => {
 let browser;
 try {
  await new Promise((resolve,reject)=>{const t=setTimeout(()=>reject(Error('Server timeout')),30000);server.stdout.on('data',b=>{if(b.toString().includes('Ready')){clearTimeout(t);resolve();}});server.on('exit',c=>reject(Error('Server exited '+c)));});
  browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {}),args:['--no-sandbox']});
  const page=await browser.newPage(); const calls=[]; const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/**',async route=>{const u=route.request().url();calls.push(u);let data={};
   if(u.includes('/analysis')) data=analysis;
   else if(u.includes('/stock-sentiment/')) data={symbol:'RELIANCE',totalArticles:0,articles:[],priceMetrics:{currentPrice:100,dataStatus:'MARKET_CLOSED',priceLabel:'Last Verified Close',originalQuoteTimestamp:'2026-11-30T15:30:00+05:30',quoteSource:'Fixture source'}};
   else if(u.includes('/index-focus')) data={items:[{symbol:'TCS',companyName:'Fixture TCS',available:true,changePercent:-1,dataStatus:'LIVE'}]};
   else if(u.includes('/intraday/top-stocks')) data={stocks:[{symbol:'RELIANCE',companyName:'Fixture company',sentiment:'BULLISH',articlesCount:2}]};
   else if(u.includes('/stocks/search')) data=[{symbol:'RELIANCE',companyName:'Fixture company',currentPrice:100,changePercent:0}];
   await route.fulfill({json:{success:true,data}});
  });
  await page.goto('http://127.0.0.1:3102/stocks/RELIANCE');
  await page.getByRole('heading',{name:'News sentiment & headlines'}).waitFor();
  assert(page.url().includes('/stocks?symbol=RELIANCE'));
  assert.equal(await page.getByText('Last Verified Close',{exact:true}).count(),1);
  assert.equal(calls.filter(u=>u.includes('/analysis')).length,1,'one analysis request');
  assert.equal(calls.filter(u=>u.includes('/stock-sentiment/')).length,1,'one sentiment request');
  assert.equal(calls.filter(u=>u.includes('intraday-scanner')).length,0,'scanner not mounted');
  await page.getByRole('button',{name:'Refresh stock'}).click();
  await page.getByRole('heading',{name:'News sentiment & headlines'}).waitFor();
  assert.equal(calls.filter(u=>u.includes('/analysis')).length,2,'explicit refresh');
  await page.goto('http://127.0.0.1:3102/search?q=REL');
  await page.getByRole('textbox',{name:'Find a stock'}).waitFor();
  assert(page.url().includes('/stocks?q=REL'));
  await page.goto('http://127.0.0.1:3102/ai-insights?symbol=TCS');
  await page.getByRole('heading',{name:'News sentiment & headlines'}).waitFor();
  assert(page.url().includes('/stocks?symbol=TCS'));
  const before=page.url();
  await page.getByRole('button',{name:/RELIANCE Fixture company/}).click();
  await page.getByRole('heading',{name:'RELIANCE',exact:true}).waitFor();
  assert.equal(page.url(),before,'stock selection stays on the same page');
  assert.equal(await page.getByRole('navigation',{name:'Stock workspace views'}).count(),0);
  await page.setViewportSize({width:390,height:844});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),'mobile overflow');
  assert.deepEqual(errors,[]);
  console.log('PASS: legacy routes, single requests, EOD label, refresh, query preservation, mobile width, no runtime errors');
 } finally {if(browser)await browser.close();server.kill('SIGTERM');}
})().catch(e=>{console.error(e);process.exitCode=1;});
