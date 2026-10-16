// 무료 데모만 사용: 완료 응답 유실→새로고침, 실패 시 이전 결과 제거, 저장 실패 시 실행 차단.
const path = require('path');
const assert = require('assert/strict');
const {chromium} = require(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
(async()=>{
 const browser = await chromium.launch({headless:true,channel:'msedge'});
 try{
  const context = await browser.newContext();
  const page = await context.newPage();
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:8000',{waitUntil:'networkidle'});
  const responses=[],keys=[];
  let loseResponse=true;
  await page.route('**/reports',async route=>{
   keys.push(route.request().headers()['idempotency-key']);
   const response=await route.fetch();responses.push(await response.json());
   if(loseResponse){loseResponse=false;await route.abort('failed');}
   else await route.fulfill({response});
  });
  await page.locator('#generate').click();
  await page.waitForFunction(()=>document.getElementById('status').textContent.includes('요청 기록을 보존'));
  assert(await page.locator('#report').isHidden());
  await page.reload({waitUntil:'networkidle'});
  assert((await page.locator('#status').textContent()).includes('완료 여부'));
  await page.locator('#generate').click();
  await page.waitForFunction(()=>document.getElementById('status').textContent.includes('중복 실행 없음'));
  assert.equal(keys.length,2);assert.equal(keys[0],keys[1]);
  assert.equal(responses[0].run_id,responses[1].run_id);assert(responses[1].reused);
  assert(await page.locator('#downloads').isVisible());
  // 별도 탭도 브라우저에 저장된 입력/키로 같은 실행을 조회한다.
  const second=await context.newPage();
  await second.goto('http://127.0.0.1:8000',{waitUntil:'networkidle'});
  await second.locator('#generate').click();
  await second.waitForFunction(()=>document.getElementById('status').textContent.includes('중복 실행 없음'));
  assert((await second.locator('#download-json').getAttribute('href')).includes(responses[0].run_id));
  await page.locator('#prompt').fill('삼성전자 실적 정리해줘.');
  await page.locator('#generate').click();
  await page.waitForFunction(()=>document.getElementById('status').dataset.error==='true');
  assert(await page.locator('#report').isHidden());assert(await page.locator('#downloads').isHidden());
  assert.equal(await page.locator('#download-json').getAttribute('href'),null);
  await page.locator('#new-request').click();
  await page.locator('#prompt').fill('위험 요인은 빼고 실적만 정리해줘.');
  for(const checkbox of await page.locator('.focuses input').all())await checkbox.uncheck();
  await page.locator('#generate').click();
  await page.waitForFunction(()=>document.getElementById('status').textContent.includes('완성했습니다'));
  const last=responses.at(-1);assert.deepEqual(last.plan.focus,['financials']);
  assert.equal(last.report.analysis_status.risks,'not_requested');
  await page.locator('#new-request').click();
  await page.evaluate(()=>{Storage.prototype.setItem=()=>{throw new Error('storage unavailable');};});
  const count=keys.length;
  await page.locator('#generate').click();
  await page.waitForFunction(()=>document.getElementById('status').textContent.includes('실행하지 않았습니다'));
  assert.equal(keys.length,count);assert(await page.locator('#report').isHidden());
  assert.deepEqual(errors,[]);
  console.log('브라우저 회귀 검증 성공: 응답 유실·새로고침·새 탭 같은 실행 재사용, 실패 후 이전 결과 제거, 제외 요청, 저장 불가 시 실행 차단');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
