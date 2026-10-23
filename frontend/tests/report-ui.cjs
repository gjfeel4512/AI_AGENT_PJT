const assert=require('assert/strict');
const fs=require('fs');const path=require('path');const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..'),out=path.resolve(root,'../../.qa-ui-reports');fs.mkdirSync(out,{recursive:true});
const history=Array.from({length:5},(_,i)=>({year:2021+i,basis:'연결',unit:'억원',values:[
 {metric:'매출액',value:String(10000+i*1000),source_ids:['S1']},
 ...(i===2?[]:[{metric:'영업이익',value:String(i===0?-5:i===1?0:20),source_ids:['S1']}]),
 {metric:'당기순이익',value:String(4+i),source_ids:['S1']}]}));
const fixture={answer:'리포트 생성 완료',finished:true,sources:[],messages:[{question:'삼성전자 리포트 생성',answer:'리포트 생성 완료'}],reports:[{
 task_id:'r1',status:'ok',run_id:'offline-run',publication:{message:'확인한 자료에 기반한 리포트입니다.'},report:{
 company_name:'삼성전자',company_code:'005930',as_of:'2026-10-22',
 summary:[{text:'실적과 주요 이슈를 확인했습니다. <img src=x onerror="window.pwned=true">',source_ids:['S1']}],
 issues:[{text:'새 제품의 공급 추이를 확인합니다.',source_ids:['S1']}],positives:[],risks:[{text:'수익성 변화에 유의합니다.',source_ids:['S1']}],
 financial_history:history,financials:[{metric:'영업이익',year:2025,quarter:4,basis:'연결',period:'누적',unit:'억원',current:'20',previous:'0',source_ids:['S1']}],
 indicators:[{metric:'영업이익률',year:2025,quarter:4,basis:'연결',period:'누적',value:'2',unit:'%',source_ids:['S1']}],
 market_data:[{metric:'현재가',value:'70000',unit:'원',observed_at:'2026-10-22T14:00:00+09:00',source_ids:['S2']}],
 limitations:['일부 연도의 영업이익을 확보하지 못했습니다.'],watch_items:['다음 실적을 확인합니다.'],sources:[
 {source_id:'S1',title:'삼성전자 사업보고서',url:'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260315000001'},
 {source_id:'S2',title:'시장 자료',url:'https://openapi.koreainvestment.com/'},
 {source_id:'BAD',title:'잘못된 주소',url:'javascript:alert(1)'}]}}]};
(async()=>{const browser=await chromium.launch({headless:true,channel:'msedge'});try{
 const context=await browser.newContext({viewport:{width:1280,height:1000},acceptDownloads:true});const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
 let mode='success',requests=[];await page.route('http://report-ui.test/**',async route=>{const req=route.request(),u=new URL(req.url());
  if(u.pathname==='/ask'){const body=req.postDataJSON();requests.push(body);await new Promise(r=>setTimeout(r,650));
   if(mode==='network'){await route.abort('failed');return;}
   if(mode==='pending'){await route.fulfill({json:{...fixture,answer:'리포트 생성 중',finished:false,reports:[{status:'running',request_id:body.request_id,run_id:'offline-run',answer:'서버에서 생성 중입니다.'}]}});return;}
   if(mode==='normal'){await route.fulfill({json:{answer:'현재가 응답',finished:true,sources:[],messages:[],reports:[]}});return;}
   if(mode==='failed'){await route.fulfill({json:{...fixture,reports:[{status:'failed',answer:'자료 조회에 실패했습니다.'}]}});return;}
   await route.fulfill({json:fixture});return;}
  let name=u.pathname.replace(/^\/ui\//,'');if(!name||name==='index.html')name='index.html';const file=path.resolve(root,name);assert(file.startsWith(root+path.sep));
  await route.fulfill({body:fs.readFileSync(file),contentType:file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':'text/html'});
 });
 await page.goto('http://report-ui.test/ui/');await page.locator('#input').fill('삼성전자 리포트 생성');await page.locator('#form').evaluate(f=>f.requestSubmit());
 await page.locator('.report-loading').waitFor();assert.equal(await page.locator('[aria-busy=true]').count(),1);
 await page.locator('.report-preview[data-status=ok]').waitFor();
 assert.equal(await page.locator('#messages .report-chart-card').count(),0);
 await page.locator('dialog.report-dialog').waitFor({state:'detached'});assert.equal(await page.locator('dialog.report-dialog').count(),0);
 const beforeOpen=requests.length;
 await page.getByRole('button',{name:'리포트 보기',exact:true}).click();
 await page.getByRole('dialog',{name:'삼성전자 · 기업 리포트'}).waitFor();
 assert.equal(await page.locator('.report-chart-card svg').count(),3);
 assert.equal(requests.length,beforeOpen);
 await page.keyboard.press('Escape');
 await page.locator('dialog.report-dialog').waitFor({state:'detached'});assert.equal(await page.locator('dialog.report-dialog').count(),0);
 assert.equal(await page.evaluate(()=>document.activeElement.textContent),'리포트 보기');
 assert.equal(await page.locator('body.report-modal-open').count(),0);
 await page.getByRole('button',{name:'리포트 보기',exact:true}).click();
 assert.equal(requests.length,1);assert.match(requests[0].request_id,/^[A-Za-z0-9_-]{8,100}$/);
 assert.equal(await page.locator('.report-result img').count(),0);assert.equal(await page.locator('a[href^="javascript:"]').count(),0);
 assert.equal(await page.evaluate(()=>window.pwned),undefined);
 const d=await page.locator('.report-chart-card').nth(1).locator('svg path').getAttribute('d');assert.equal((d.match(/M/g)||[]).length,2);
 await page.locator('.report-chart-card').nth(1).locator('summary').click();assert.match(await page.locator('.report-chart-card').nth(1).innerText(),/미확보/);
 assert.match(await page.locator('.report-result').innerText(),/70,000원/);
 for(const [label,extension] of [['JSON 다운로드','json'],['Markdown 다운로드','md']]){
  const promise=page.waitForEvent('download');await page.getByRole('button',{name:label,exact:true}).click();const download=await promise;assert(download.suggestedFilename().endsWith('.'+extension));
  const file=path.join(out,'report.'+extension);await download.saveAs(file);const text=fs.readFileSync(file,'utf8');assert(text.includes('S1')&&text.includes('70000'));
  if(extension==='json')assert.equal(JSON.parse(text).report.financial_history.length,5);
 }
 await page.locator('#messages').evaluate(el=>{el.style.scrollBehavior='auto';el.scrollTop=0;});await page.screenshot({path:path.join(out,'desktop.png'),fullPage:true});
 await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.locator('.report-chart-card').first().scrollIntoViewIfNeeded();await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true});
 // Restore a previous report with its charts, not only its answer string.
  await page.getByRole('button',{name:'닫기',exact:true}).click();
 await page.locator('dialog.report-dialog').waitFor({state:'detached'});assert.equal(await page.locator('dialog.report-dialog').count(),0);
 await page.reload();await page.locator('#menu').click();await page.locator('.history-item').first().click();
 assert.equal(await page.locator('#messages .report-chart-card').count(),0);
 await page.getByRole('button',{name:'리포트 보기',exact:true}).click();
 assert.equal(await page.locator('.report-chart-card svg').count(),3);
 await page.getByRole('button',{name:'닫기',exact:true}).click();
 // A pending result can be explicitly checked with the identical request ID.
 mode='pending';await page.locator('#input').fill('같은 기업 리포트 생성');await page.locator('#form').evaluate(f=>f.requestSubmit());await page.locator('.check-report').last().waitFor();const pendingId=requests.at(-1).request_id;
 mode='success';await page.locator('.check-report').last().click();await page.waitForFunction(()=>!document.querySelector('.report-loading'));assert.equal(requests.at(-1).request_id,pendingId);
 // Ordinary text answers are unchanged.
 mode='normal';await page.locator('#input').fill('현재가 알려줘');await page.locator('#form').evaluate(f=>f.requestSubmit());await page.getByText('현재가 응답',{exact:true}).waitFor();
 // A network error offers same-key recovery, never automatic retries.
 mode='network';const before=requests.length;await page.locator('#input').fill('복구 리포트');await page.locator('#form').evaluate(f=>f.requestSubmit());await page.locator('.check-report').last().waitFor();assert.equal(requests.length,before+1);const recoveryId=requests.at(-1).request_id;
 mode='success';await page.locator('.check-report').last().click();await page.waitForFunction(()=>!document.querySelector('.report-loading'));assert.equal(requests.at(-1).request_id,recoveryId);
 await page.evaluate(()=>askAgent('이력 길이 확인',Array.from({length:25},()=>({question:'질문',answer:'답변'})),'history-limit-0001'));assert.equal(requests.at(-1).history.length,20);
 assert.deepEqual(errors,[]);console.log('PASS: loading, charts/gaps/zero/loss, safe text/links, mobile, downloads, history, same-ID recovery and ordinary answers');
 console.log('Screenshots:',out);
 }finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
