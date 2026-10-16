// 실제 로컬 앱에서 새 요청별 검색/판단 보류/근거 구절 UI를 무료 데모로 확인한다.
const path=require('path');
const assert=require('assert/strict');
const {chromium}=require(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'msedge'});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1100}});
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.goto('http://127.0.0.1:8000',{waitUntil:'networkidle'});
  assert(await page.locator('#bedrock-option').isDisabled());
  await page.locator('#prompt').fill('데모전자 계약 뉴스를 정리해줘.');
  const responsePromise=page.waitForResponse(r=>r.url().endsWith('/reports')&&r.request().method()==='POST');
  await page.locator('#generate').click();
  const response=await responsePromise;const data=await response.json();assert.equal(response.status(),201);
  await page.waitForFunction(()=>document.getElementById('status').textContent.includes('완성했습니다'));
  assert.deepEqual(data.report.retrieval.topics,['계약']);
  assert.deepEqual(data.report.events[0].source_ids,['D1','N1','N3']);
  const host=page.locator('#report');
  assert((await host.textContent()).includes('잠정 사건 묶음'));
  await page.locator('.claim-evidence').first().locator('summary').click();
  assert(await page.locator('.claim-evidence').first().locator('blockquote').first().isVisible());
  const quoted=await page.locator('.claim-evidence').first().locator('blockquote').first().textContent();
  assert(data.report.sources.some(s=>s.content.includes(quoted)||s.title.includes(quoted)));
  await page.screenshot({path:'outputs/research_upgrade_20261007/app_contract.png',fullPage:true});
  await page.locator('#new-request').click();
  await page.locator('#prompt').fill('데모전자 소송 뉴스를 정리해줘.');
  const absentPromise=page.waitForResponse(r=>r.url().endsWith('/reports')&&r.request().method()==='POST');
  await page.locator('#generate').click();const absent=await (await absentPromise).json();
  await page.waitForFunction(()=>document.getElementById('status').textContent.includes('판단을 보류'));
  assert.equal(absent.report.retrieval.status,'abstained');
  assert.equal(absent.report.execution.llm_calls,0);assert.equal(absent.report.execution.paid_llm_calls,0);
  assert((await page.locator('.retrieval-status').textContent()).includes('소송'));
  assert(await page.locator('#downloads').isVisible());
  await page.screenshot({path:'outputs/research_upgrade_20261007/app_abstained.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
  await page.screenshot({path:'outputs/research_upgrade_20261007/app_mobile.png',fullPage:true});
  assert.deepEqual(errors,[]);
  console.log('2단계 브라우저 검증 성공: 계약 검색/출처 보존/근거 구절/소송 판단 보류/모델 0회/모바일');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
