// 로컬 서버에 데모 요청만 보내는 브라우저 검증. 유료/외부 자료 호출 없음.
const path = require('path');
const assert = require('assert/strict');
const { chromium } = require('playwright');
process.chdir(path.resolve(__dirname, '..'));
require('fs').mkdirSync('outputs', {recursive: true});
(async () => {
  const browser = await chromium.launch({headless: true, channel:'msedge'});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:1100}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto('http://127.0.0.1:8000', {waitUntil:'networkidle'});
    assert(await page.locator('#bedrock-option').isDisabled());
    await page.screenshot({path:'outputs/app_home.png',fullPage:true});
    await page.locator('#generate').click();
    await page.waitForFunction(() => document.getElementById('status').textContent.includes('완성했습니다'));
    assert(await page.locator('#report').isVisible());
    assert((await page.locator('#report').textContent()).includes('위험 요인'));
    assert((await page.locator('#report').textContent()).includes('선택하지 않은 항목'));
    const downloadPromise = page.waitForEvent('download');
    await page.locator('#download-md').click();
    const download = await downloadPromise;
    assert(download.suggestedFilename().endsWith('.md'));
    await download.saveAs('outputs/app_demo_download.md');
    await page.screenshot({path:'outputs/app_report.png',fullPage:true});
    await page.locator('#generate').click();
    await page.waitForFunction(() => document.getElementById('status').textContent.includes('중복 실행 없음'));
    await page.reload({waitUntil:'networkidle'});
    await page.locator('#restore').click();
    await page.waitForFunction(() => document.getElementById('status').textContent.includes('추가 호출 없음'));
    await page.locator('#example').click();
    await page.waitForFunction(() => document.getElementById('status').textContent.includes('2026-10-06 AI'));
    assert((await page.locator('#report').textContent()).includes('저장된 AI 예제'));
    assert(await page.locator('#downloads').isHidden());
    await page.setViewportSize({width:390,height:844});
    await page.screenshot({path:'outputs/app_mobile.png',fullPage:true});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    assert.deepEqual(errors, []);
    console.log('브라우저 검증 성공: 무료 생성, 다운로드, 중복 재사용, 재열람, 저장 AI 예제, 모바일 표시');
  } finally { await browser.close(); }
})().catch(error => {console.error(error);process.exitCode=1;});
