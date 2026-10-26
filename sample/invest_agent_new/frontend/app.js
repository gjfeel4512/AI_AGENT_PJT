
const input=document.getElementById('input'),send=document.getElementById('send'),messages=document.getElementById('messages');
const clearInput=document.getElementById('clear-input');
function updateInputControls(){clearInput.hidden=!input.value.length;}
input.addEventListener('input',updateInputControls);
clearInput.addEventListener('click',()=>{input.value='';input.style.height='38px';send.hidden=true;updateInputControls();input.focus();});
// Keep the mobile keyboard open while clearing the draft.
clearInput.addEventListener('pointerdown',e=>e.preventDefault());
let slide=0,busy=false;
const back=document.getElementById('back');
const menu=document.getElementById('menu'),historyDialog=document.getElementById('history');
let conversations=[],activeConversation=null;
try{const saved=JSON.parse(localStorage.getItem('investment-chat-history')||'[]');if(Array.isArray(saved))conversations=saved.filter(c=>typeof c.id==='string'&&typeof c.title==='string'&&Array.isArray(c.messages));}catch{}
function saveHistory(){try{localStorage.setItem('investment-chat-history',JSON.stringify(conversations));}catch{}}
let historyCloseTimer;
function openHistory(){
 clearTimeout(historyCloseTimer);
 if(!historyDialog.open)historyDialog.showModal();
 historyDialog.classList.remove('is-open');
 void historyDialog.offsetWidth;
 historyDialog.classList.add('is-open');
}
function closeHistory(immediate=false){
 clearTimeout(historyCloseTimer);
 historyDialog.classList.remove('is-open');
 if(immediate||window.matchMedia('(prefers-reduced-motion: reduce)').matches){historyDialog.close();return;}
 historyCloseTimer=setTimeout(()=>historyDialog.close(),320);
}
historyDialog.addEventListener('cancel',e=>{e.preventDefault();closeHistory();});
function renderHistory(){
 const list=document.getElementById('history-list');list.replaceChildren();
 if(!conversations.length){const empty=document.createElement('p');empty.className='history-empty';empty.textContent='아직 대화가 없어요. 메인에서 첫 질문을 입력해 보세요.';list.append(empty);}
 conversations.slice().reverse().forEach(c=>{const button=document.createElement('button');button.className='history-item';const title=document.createElement('span');title.className='history-title';title.textContent=c.title;const date=document.createElement('span');date.className='history-date';date.textContent=new Date(c.created).toLocaleString('ko-KR');button.append(title,date);button.onclick=()=>{
 if(busy)return;
 if(document.body.dataset.page==='main'){location.href='chat.html?id='+encodeURIComponent(c.id);return;}
 activeConversation=c;messages.replaceChildren();c.messages.forEach(m=>{const el=append(m.role==='user'?'user':'assistant',m.text||'');if(m.ranking)el.innerHTML=rankingMarkup;else if(m.finance)el.innerHTML=financeMarkup;else if(m.comparison)el.innerHTML=comparisonMarkup;else if(m.stock)el.innerHTML=stockMarkup;});
 closeHistory(true);menu.hidden=true;document.getElementById('home').hidden=true;messages.hidden=false;back.hidden=false;input.placeholder='이어서 물어보세요';bottom();
 };const row=document.createElement('div');row.className='history-row';const remove=document.createElement('button');remove.className='delete-history';remove.setAttribute('aria-label',`${c.title} 대화 삭제`);remove.title='대화 삭제';remove.innerHTML='<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v7m4-7v7" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>';remove.onclick=()=>{conversations=conversations.filter(item=>item.id!==c.id);if(activeConversation?.id===c.id)activeConversation=null;saveHistory();renderHistory();const next=document.querySelector('.delete-history');(next||document.getElementById('close-history')).focus();};row.append(button,remove);list.append(row);});
}
menu.addEventListener('click',()=>{if(document.getElementById('home').hidden)return;renderHistory();openHistory();});
document.getElementById('close-history').onclick=()=>closeHistory();
historyDialog.addEventListener('click',e=>{if(e.target===historyDialog&&e.clientX>historyDialog.getBoundingClientRect().right)closeHistory();});

back.addEventListener('click',()=>{
 if(document.body.dataset.page==='chat'){location.href='index.html';return;}
  input.blur();
  activeConversation=null;
  menu.hidden=false;
  messages.hidden=true;
  back.hidden=true;
  document.getElementById('home').hidden=false;
  input.placeholder='투자 에이전트에게 물어보세요';
  window.scrollTo({top:0,behavior:'instant'});
  setSlide(slide);
});
function setSlide(next){slide=(next+3)%3;const track=document.getElementById('track');const card=track.querySelector('.card');const step=card.getBoundingClientRect().width+parseFloat(getComputedStyle(track).gap);const offset=Math.min(slide*step,Math.max(0,track.scrollWidth-carousel.clientWidth));track.style.transform=`translateX(-${offset}px)`;document.querySelectorAll('.dot').forEach((d,i)=>d.classList.toggle('active',i===slide));document.querySelectorAll('.card').forEach((c,i)=>c.removeAttribute('aria-hidden'));document.getElementById('slide-label').textContent=`좌우로 넘겨 지수를 확인하세요 · ${slide+1} / 3`;}
const carousel=document.getElementById('carousel');let startX=0,startY=0;
carousel.addEventListener('pointerdown',e=>{startX=e.clientX;startY=e.clientY;carousel.setPointerCapture(e.pointerId)});
carousel.addEventListener('pointerup',e=>{const dx=e.clientX-startX,dy=e.clientY-startY;if(Math.abs(dx)>40&&Math.abs(dx)>Math.abs(dy))setSlide(slide+(dx<0?1:-1));});
carousel.addEventListener('keydown',e=>{if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();setSlide(slide+(e.key==='ArrowRight'?1:-1))}});
input.addEventListener('input',()=>{send.hidden=!input.value.trim();input.style.height='38px';input.style.height=Math.min(140,input.scrollHeight)+'px'});
input.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();document.getElementById('form').requestSubmit()}});
function append(role,text){const el=document.createElement('div');el.className=role;el.textContent=text;messages.append(el);return el;}
function bottom(){window.scrollTo({top:document.body.scrollHeight,behavior:'smooth'})}
const stockMarkup='<h2>삼성전자 <span style="color:#888;font-weight:400">005930 · KOSPI</span></h2><p class="date">화면 확인용 예시 시세 · 실시간 데이터 아님</p><div class="price"><strong>235,500원</strong><span>+3,500원 (+1.51%)</span></div><p>삼성전자의 현재가를 요청하셨습니다. 실제 연결 시 에이전트가 조회한 시세와 기준 시각을 이곳에 표시합니다.</p><p>전일 종가 <b>232,000원</b>을 기준으로 한 예시입니다. <span class="badge">출처 표시 영역</span></p><p class="demo-note">프로토타입의 모든 가격과 응답은 예시입니다.</p>';
const comparisonDates=['2026-10-22','2026-10-21','2026-10-20','2026-10-19','2026-10-16'];
const comparisonMarkup='<h2 class="comparison-heading">삼성전자와 하이닉스의 주가추이를 알려드립니다</h2><div class="comparison-shell"><div class="comparison-scroll" tabindex="0" role="region" aria-label="삼성전자와 SK하이닉스 주가 비교 표."><table class="comparison-table"><caption>주가 추이 비교 · 예시 데이터</caption><thead><tr><th scope="col">날짜</th><th scope="col">삼성전자</th><th scope="col">SK하이닉스</th></tr></thead><tbody>'+comparisonDates.map((date,i)=>{const up=i%2===0;const movement=up?'up':'down';const sign=up?'+':'-';const arrow=up?'▲':'▼';return `<tr><th scope="row">${date}</th><td><span class="stock-number">300,000</span><span class="movement ${movement}">(${arrow} 50,000 ${sign}16.67%)</span></td><td><span class="stock-number">1,500,000</span><span class="movement ${movement}">(${arrow} 50,000 ${sign}3.33%)</span></td></tr>`;}).join('')+'</tbody></table></div><div class="comparison-foot">단위: 원 · 첨부 이미지의 수치를 사용한 화면 예시이며 실제 시세가 아닙니다.</div></div>';
// UI sample only; replace these amounts with verified backend data later.
const financeSample=[{label:'매출액',a:3000000,b:1800000},{label:'영업이익',a:450000,b:600000},{label:'순이익',a:360000,b:480000}];
const formatAmount=value=>value.toLocaleString('ko-KR');
const financeMarkup='<h2 class="comparison-heading">삼성전자와 SK하이닉스의 2025년 재무제표를 비교해드립니다</h2><div class="comparison-shell"><div class="comparison-scroll" role="region" aria-label="2025년 재무제표 비교 예시"><table class="comparison-table finance-table"><caption>2025년 재무제표 비교 · 예시 데이터 · 단위: 억 원</caption><thead><tr><th scope="col">항목</th><th scope="col">삼성전자(A)</th><th scope="col">SK하이닉스(B)</th><th scope="col">A−B</th></tr></thead><tbody>'+financeSample.map(row=>{const difference=row.a-row.b;return `<tr><th scope="row">${row.label}</th><td>${formatAmount(row.a)}</td><td>${formatAmount(row.b)}</td><td>${difference>0?'+':''}${formatAmount(difference)}</td></tr>`;}).join('')+'</tbody></table></div><div class="comparison-foot">화면 확인용 가상 수치이며 실제 2025년 실적이 아닙니다. A−B는 삼성전자에서 SK하이닉스를 뺀 금액입니다.</div></div>';
const topGainers=[['엠에스바이오',13850,6050,77.56],['에이전트AI',2140,493,29.93],['비나텍',117500,22800,24.08],['엘리스',97100,17200,21.53],['유니켐',7860,1200,18.02]];
const rankingMarkup='<h2 class="comparison-heading">오늘의 상승률 상위 종목입니다</h2><div class="comparison-shell"><table class="comparison-table gainers-table"><caption>상승률 TOP 5 · 예시 데이터 · 단위: 원</caption><thead><tr><th scope="col">종목명</th><th scope="col">현재가</th><th scope="col">대비</th><th scope="col">등락률</th></tr></thead><tbody>'+topGainers.map(([name,price,change,rate])=>`<tr><th scope="row">${name}</th><td>${price.toLocaleString('ko-KR')}</td><td>▲${change.toLocaleString('ko-KR')}</td><td>${rate.toFixed(2)}%</td></tr>`).join('')+'</tbody></table><div class="comparison-foot">화면 확인용 예시이며 실시간 시세가 아닙니다.</div></div><a class="ranking-link" href="ranking.html">상승률 상위화면 이동 →</a>';
// Backend connection point: replace this function with the agent API call.
async function getAgentResponse(question){await new Promise(r=>setTimeout(r,850));if(/오늘/.test(question)&&/가장.*많이.*오른|상승률.*상위/.test(question))return {type:'ranking'};if(/삼성/.test(question)&&/하이닉스/.test(question)&&/2025/.test(question)&&/재무제표|매출액|영업이익|순이익/.test(question))return {type:'finance'};if(/삼성/.test(question)&&/하이닉스/.test(question)&&/표/.test(question))return {type:'comparison'};if(/삼성/.test(question))return {type:'stock'};return {type:'text',text:`“${question}”에 대한 응답이 이곳에 표시됩니다.\n\n에이전트가 전달하는 종목 정보, 시장 분석, 근거와 출처를 읽기 편하게 보여줄 수 있습니다. 현재는 화면 동작을 확인하기 위한 예시 응답입니다.`};}
document.getElementById('form').addEventListener('submit',async e=>{e.preventDefault();const question=input.value.trim();if(!question||busy)return;if(document.body.dataset.page==='main'){sessionStorage.setItem('pendingQuestion',question);location.href='chat.html';return;}busy=true;if(!activeConversation){activeConversation={id:String(Date.now()),title:question,created:Date.now(),messages:[]};conversations.push(activeConversation);history.replaceState(null,'','chat.html?id='+encodeURIComponent(activeConversation.id));messages.replaceChildren();}const conversation=activeConversation;conversation.messages.push({role:'user',text:question});saveHistory();menu.hidden=true;closeHistory(true);document.getElementById('home').hidden=true;messages.hidden=false;back.hidden=false;append('user',question);input.value='';updateInputControls();input.style.height='38px';send.hidden=true;send.disabled=true;input.placeholder='이어서 물어보세요';const response=append('assistant typing','응답을 준비하고 있어요');bottom();try{const data=await getAgentResponse(question);response.className='assistant';response.textContent='';if(data.type==='ranking'){response.innerHTML=rankingMarkup;}else if(data.type==='finance'){response.innerHTML=financeMarkup+detailLink('financial-comparison.html','재무제표 비교 화면 이동');}else if(data.type==='comparison'){response.innerHTML=comparisonMarkup+detailLink('price-trend.html','일자별 주가추이 화면 이동');}else if(data.type==='stock'){response.innerHTML=stockMarkup;}else{const p=document.createElement('p');p.style.whiteSpace='pre-wrap';p.textContent=data.text;response.append(p);}}catch{response.className='assistant';response.textContent='응답을 불러오지 못했어요. 다시 입력해 주세요.'}finally{conversation.messages.push({role:'assistant',ranking:!!response.querySelector('.gainers-table'),finance:!!response.querySelector('.finance-table'),comparison:!!response.querySelector('.comparison-table:not(.finance-table):not(.gainers-table)'),stock:!!response.querySelector('.price'),text:response.textContent});saveHistory();busy=false;send.disabled=false;send.hidden=!input.value.trim();if(!messages.hidden){bottom();input.focus()}}});
// Follow the visible viewport when a mobile keyboard overlays the layout viewport.
// Browsers that already resize the layout viewport naturally produce a zero inset.
const viewport=window.visualViewport;
let viewportFrame=0;
function updateKeyboardInset(){
  cancelAnimationFrame(viewportFrame);
  viewportFrame=requestAnimationFrame(()=>{
    const focused=document.activeElement===input;
    const inset=viewport&&focused
      ? Math.max(0,window.innerHeight-viewport.height-viewport.offsetTop):0;
    document.documentElement.style.setProperty('--keyboard-inset',`${inset}px`);
  });
}
if(viewport){viewport.addEventListener('resize',updateKeyboardInset);viewport.addEventListener('scroll',updateKeyboardInset);}
window.addEventListener('resize',updateKeyboardInset);
input.addEventListener('focus',updateKeyboardInset);
input.addEventListener('blur',updateKeyboardInset);
setSlide(0);window.addEventListener('resize',()=>setSlide(slide));
function openRequestedHistory(){if(location.hash==='#history'){renderHistory();openHistory();}}
window.addEventListener('hashchange',openRequestedHistory);
openRequestedHistory();

function detailLink(file,label){return `<a class="ranking-link" href="${file}">${label} →</a>`;}
const page=document.body.dataset.page;
if(page==='chat'){
 document.getElementById('home').hidden=true;menu.hidden=true;messages.hidden=false;back.hidden=false;
 const id=new URLSearchParams(location.search).get('id');
 const saved=conversations.find(c=>c.id===id);
 if(saved){activeConversation=saved;saved.messages.forEach(m=>{const el=append(m.role==='user'?'user':'assistant',m.text||'');if(m.ranking)el.innerHTML=rankingMarkup;else if(m.finance)el.innerHTML=financeMarkup+detailLink('financial-comparison.html','재무제표 비교 화면 이동');else if(m.comparison)el.innerHTML=comparisonMarkup+detailLink('price-trend.html','일자별 주가추이 화면 이동');else if(m.stock)el.innerHTML=stockMarkup;});}
 const pending=sessionStorage.getItem('pendingQuestion');
 if(pending){sessionStorage.removeItem('pendingQuestion');input.value=pending;document.getElementById('form').requestSubmit();}
 input.placeholder='이어서 물어보세요';
}
if(page==='price-trend'||page==='financial-comparison'){
 document.getElementById('home').hidden=true;menu.hidden=true;messages.hidden=false;back.hidden=true;document.querySelector('.composer-wrap').hidden=true;
 const nav=document.createElement('a');nav.className='detail-back';nav.href='chat.html';nav.textContent='← 채팅으로 돌아가기';nav.onclick=e=>{const ref=new URL(document.referrer||location.href);if(ref.pathname.endsWith('/chat.html')){e.preventDefault();history.back();}};messages.before(nav);
 const response=append('assistant','');response.innerHTML=page==='price-trend'?comparisonMarkup:financeMarkup;
}
