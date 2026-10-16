'use strict';
const $ = id => document.getElementById(id);
const focusNames = {financials:'실적', issues:'주요 이슈', positives:'긍정 요인', risks:'위험 요인'};
let requestKey = null, fingerprint = null, busy = false, lastRun = null;
let pendingRequest = null;
try { lastRun = localStorage.getItem('research-last-run'); } catch {}
try { pendingRequest = JSON.parse(localStorage.getItem('research-request'));
 if(pendingRequest?.key && pendingRequest?.payload && pendingRequest.fingerprint===JSON.stringify(pendingRequest.payload)){
  requestKey=pendingRequest.key;fingerprint=pendingRequest.fingerprint;
 }else pendingRequest=null;
} catch {pendingRequest=null;}
$('as-of').value = todayKST();
function persistRequest(value){localStorage.setItem('research-request',JSON.stringify(value));pendingRequest=value;}
function clearResult(){ $('report').hidden=true;$('report').replaceChildren();$('downloads').hidden=true;for(const format of ['md','json'])$('download-'+format).removeAttribute('href');$('empty').hidden=false; }
function todayKST(){return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());}
function status(text,error=false){$('status').textContent=text;$('status').dataset.error=String(error);$('status').dataset.busy=String(busy);}
function completionMessage(){return '확인된 자료를 정리했습니다.';}
function el(tag,text,cls){const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;}
function number(value){if(value===null||value===undefined)return '자료 부족';const parts=String(value).split('.');parts[0]=parts[0].replace(/\B(?=(\d{3})+(?!\d))/g,',');return parts.join('.');}
function remember(id){lastRun=id;try{localStorage.setItem('research-last-run',id);}catch{}$('restore').hidden=false;}
function setBusy(value){busy=value;for(const node of document.querySelectorAll('#request-form input,#request-form select,#request-form textarea,#request-form button,#example,#restore'))node.disabled=value;$('status').dataset.busy=String(value);}
function render(data){
 const host=$('report'),report=data.report,pub=data.publication;host.replaceChildren();host.hidden=false;$('empty').hidden=true;
 if(data.run_id)remember(data.run_id);
 if(!report){host.append(el('h2',pub?.title||'리포트 준비 중'),el('p',pub?.message||'자료를 확인하고 있습니다.'));$('downloads').hidden=true;return;}
 host.append(el('h2',report.company_name+' '+pub.title));
 host.append(el('span',data.example?'저장된 결과':pub.kind==='analysis'?'기업 분석':'확인된 재무자료','badge'));
 host.append(el('p','기준일 '+report.as_of,'report-meta'));
 if(data.example)host.append(el('p','과거 기준일에 생성한 결과입니다.','report-meta'));
 const indices=new Map(report.sources.map((source,i)=>[source.source_id,i+1]));
 function refs(ids,node){for(const id of ids){const a=el('a','['+indices.get(id)+']','source-ref');a.href='#source-'+indices.get(id);node.append(a);}}
 function section(title){const block=el('section',undefined,'report-section');block.append(el('h3',title));host.append(block);return block;}
 for(const [key,title] of [['summary','핵심 요약'],['issues','주요 이슈'],['positives','긍정 요인'],['risks','위험 요인']]){
  if(!report[key]?.length)continue;
  const block=section(title);block.id='section-'+key;
  for(const claim of report[key]){const item=el('div',undefined,'claim');if(claim.heading)item.append(el('h4',claim.heading));item.append(el('small',claim.kind==='interpretation'?'사업 영향 분석':'공시에서 확인한 사실'),el('p',claim.text));refs(claim.source_ids,item);block.append(item);}
 }
 if(report.financials.length){
  const block=section('정기보고서 기준 실적 · 전년 동기 비교'),wrap=el('div',undefined,'table-wrap'),table=el('table'),thead=el('thead'),head=el('tr');
  for(const label of ['항목 / 기간·기준','당기','전년 동기','증감률'])head.append(el('th',label));thead.append(head);table.append(thead);const body=el('tbody');
  for(const f of report.financials){const row=el('tr'),label=el('td',`${f.metric} · ${f.year} Q${f.quarter} · ${f.basis} / ${f.period} (${f.unit})`);refs(f.source_ids,label);let change=f.yoy_percent===null?'비교값 미확보':number(f.yoy_percent)+'%';if(Number(f.previous)<0&&Number(f.current)>0&&f.metric==='영업이익')change='흑자 전환';if(Number(f.previous)>0&&Number(f.current)<0&&f.metric==='영업이익')change='적자 전환';row.append(label,el('td',number(f.current)),el('td',number(f.previous)),el('td',change));body.append(row);}
  table.append(body);wrap.append(table);block.append(wrap);
 }
 if(report.indicators.length){
  const block=section('확인된 재무 지표'),wrap=el('div',undefined,'table-wrap'),table=el('table'),thead=el('thead'),head=el('tr');
  block.append(el('p','손익·현금흐름은 누적 금액, 차입금은 기말 잔액입니다. 유형자산 취득 현금지출은 전체 설비투자와 다를 수 있습니다.','report-meta'));
  for(const label of ['지표 / 기간·기준','값','전년 동기 비교'])head.append(el('th',label));thead.append(head);table.append(thead);const body=el('tbody');
  const latestPeriod=Math.max(...report.indicators.map(i=>i.year*10+i.quarter));
  for(const i of report.indicators.filter(i=>i.year*10+i.quarter===latestPeriod)){const row=el('tr'),label=el('td',`${i.metric} · ${i.year} Q${i.quarter} · ${i.basis} / ${i.period}`);refs(i.source_ids,label);row.append(label,el('td',number(i.value)+i.unit),el('td',i.yoy_percent!==null?number(i.yoy_percent)+'%':i.unit==='%'&&i.comparison_note.includes('%p')?i.comparison_note:'—'));body.append(row);}
  table.append(body);wrap.append(table);block.append(wrap);
  const previous=report.indicators.filter(i=>i.year*10+i.quarter!==latestPeriod);
  if(previous.length){const detail=el('details'),list=el('ul');detail.append(el('summary','이전 보고기간 지표 보기'));for(const i of previous){const item=el('li',`${i.year} Q${i.quarter} · ${i.basis} / ${i.period} · ${i.metric}: ${number(i.value)}${i.unit}`);refs(i.source_ids,item);list.append(item);}detail.append(list);block.append(detail);}
 }
 for(const [key,title] of [['limitations','분석 범위와 자료 한계'],['watch_items','다음에 확인할 변화']]){if(!report[key]?.length)continue;const block=section(title),list=el('ul');for(const text of report[key])list.append(el('li',text));block.append(list);}
 const sources=section('자료 출처');for(const [i,source] of report.sources.entries()){const item=el('div',undefined,'source');item.id='source-'+(i+1);const url=new URL(source.url);const link=el('a','['+(i+1)+'] '+source.title);if(['http:','https:'].includes(url.protocol)){link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';}item.append(link,el('p','공개 '+source.published_at.slice(0,10)));sources.append(item);}
 $('downloads').hidden=!data.run_id;if(data.run_id){for(const format of ['md','json'])$('download-'+format).href='/customer/reports/'+encodeURIComponent(data.run_id)+'/download/'+format;}
}

const messages={execution_timeout:'실행 시간 제한을 넘었습니다. 자동 재시도하지 않습니다.',limit_exceeded:'설정된 실행 한도를 넘었습니다.',execution_failed:'실행에 실패했습니다. 서버 설정과 자료 연결을 확인해 주세요.',invalid_report:'자료 또는 리포트를 검증할 수 없습니다.',storage_unavailable:'결과를 저장할 수 없습니다.'};
function errorText(data){if(typeof data.detail==='string')return data.detail;if(Array.isArray(data.detail))return '입력 항목을 확인해 주세요.';return messages[data.detail?.error_code]||'요청을 완료하지 못했습니다. 같은 요청 키를 유지한 상태에서 결과를 확인해 주세요.';}
async function restore(){if(!lastRun)return;setBusy(true);try{const res=await fetch('/customer/reports/'+encodeURIComponent(lastRun));const data=await res.json();if(!res.ok)throw Error(errorText(data));if(data.report){render(data);status(data.publication.message);}else {render(data);status(data.publication.message,data.status!=='running');}}catch(e){status(e.message,true);}finally{setBusy(false);}}
$('restore').hidden=!lastRun;$('restore').addEventListener('click',restore);
$('new-request').addEventListener('click',()=>{try{localStorage.removeItem('research-request');}catch{status('요청 기록을 지울 수 없습니다. 브라우저 저장 기능을 확인해 주세요.',true);return;}requestKey=null;fingerprint=null;pendingRequest=null;clearResult();$('prompt').value='';$('company').value='';status('기업과 질문을 입력해 새 리포트를 만들 수 있습니다.');});
$('request-form').addEventListener('submit',async event=>{
 event.preventDefault();if(busy)return;
 const payload={company:$('company').value,as_of:$('as-of').value,mode:'live',prompt:$('prompt').value,focus:[...document.querySelectorAll('.focuses input:checked')].map(n=>n.value),news_days:Number($('news-days').value),disclosure_days:Number($('disclosure-days').value),writer:$('writer').value};
 const next=JSON.stringify(payload);
 try{
  const saved=JSON.parse(localStorage.getItem('research-request'));
  if(saved?.key && saved.fingerprint===JSON.stringify(saved.payload) && (saved.fingerprint===next||saved.state==='pending')){
   pendingRequest=saved;requestKey=saved.key;fingerprint=saved.fingerprint;
  }
 }catch{clearResult();status('요청 기록을 읽을 수 없습니다. 브라우저 저장 기능을 확인해 주세요. 실행하지 않았습니다.',true);return;}
 if(pendingRequest?.state==='pending' && next!==fingerprint){status('이전 요청의 완료 여부가 불명확합니다. 기존 입력으로 결과를 확인하거나 새 요청 버튼을 눌러 주세요.',true);return;}
 if(next!==fingerprint||!requestKey){requestKey=crypto.randomUUID();fingerprint=next;}
 try{persistRequest({key:requestKey,fingerprint,payload,state:'pending'});}catch{clearResult();status('중복 실행 방지를 위한 요청 기록을 저장할 수 없습니다. 브라우저 저장 기능을 확인해 주세요. 실행하지 않았습니다.',true);return;}
 clearResult();setBusy(true);status('리포트를 만드는 중입니다. 연결이 끊겨도 같은 요청으로 결과를 확인할 수 있습니다.');
 try{
  const res=await fetch('/customer/reports',{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':requestKey},body:next});
  const data=await res.json();const id=data.run_id||data.detail?.run_id;
  if(id)remember(id);
  persistRequest({...pendingRequest,state:res.status===202?'pending':res.ok?'completed':'failed',run_id:id||null});
  if(res.status===202){status('접수된 요청입니다. 마지막 실행 결과 불러오기로 상태를 확인해 주세요.');return;}
  if(!res.ok)throw Error(errorText(data));
  render(data);status(data.publication.message);
 }catch(e){status(pendingRequest?.state==='pending'?'응답을 확인할 수 없습니다. 요청 기록을 보존했습니다. 같은 입력으로 생성 버튼을 누르면 기존 요청의 결과를 확인합니다. 자동 재시도 없음.':e.message,true);}
 finally{setBusy(false);}
});
if(pendingRequest?.state==='pending' && pendingRequest.payload.mode==='live'){
 const p=pendingRequest.payload;
 for(const [id,key] of [['company','company'],['as-of','as_of'],['prompt','prompt'],['news-days','news_days'],['disclosure-days','disclosure_days'],['writer','writer']])$(id).value=p[key];
 for(const input of document.querySelectorAll('.focuses input'))input.checked=(p.focus||[]).includes(input.value);
 if(pendingRequest.state==='pending')status('완료 여부를 확인하지 못한 요청을 복원했습니다. 같은 입력으로 생성 버튼을 눌러 결과를 확인해 주세요.');
}
$('example').addEventListener('click',async()=>{if(busy)return;setBusy(true);try{const res=await fetch('/customer/examples/final');if(!res.ok)throw Error('예제 결과를 읽을 수 없습니다.');const data=await res.json();render(data);status(data.publication.message);}catch(e){status(e.message,true);}finally{setBusy(false);}});
const linkedRun=new URLSearchParams(location.search).get('run');
if(linkedRun&&/^[0-9a-f]{32}$/.test(linkedRun)){lastRun=linkedRun;restore();}
fetch('/health').then(r=>r.json()).then(data=>{if(data.paid_execution_enabled){$('bedrock-option').disabled=false;$('bedrock-option').textContent='Bedrock AI 분석 · 편집 검토 포함';$('writer-note').textContent='작성·검토·보완·재검토에 유료 호출 최대 4회. 보완은 최대 1회이며 실패 자동 재시도 없음. 설정된 예산이 작으면 검토/보완이 제한됩니다.';}}).catch(()=>status('서버 연결을 확인해 주세요.',true));
