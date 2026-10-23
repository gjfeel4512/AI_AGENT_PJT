
const input=document.getElementById('input'),send=document.getElementById('send'),messages=document.getElementById('messages');
const clearInput=document.getElementById('clear-input');
function updateInputControls(){clearInput.hidden=!input.value.length;}
input.addEventListener('input',updateInputControls);
clearInput.addEventListener('click',()=>{input.value='';input.style.height='38px';send.hidden=true;updateInputControls();input.focus();});
// Keep the mobile keyboard open while clearing the draft.
clearInput.addEventListener('pointerdown',e=>e.preventDefault());
// crypto.randomUUID()는 보안 컨텍스트(HTTPS 또는 localhost)에서만 있다 - 지금 ALB가
// 평문 HTTP라 없어서 TypeError로 submit 핸들러 전체가 멈추던 문제. 대화 구분용 ID일
// 뿐이라 암호학적 보안은 필요 없어서 간단한 대체 생성기로 충분하다.
function makeId(){return crypto.randomUUID?crypto.randomUUID():'id-'+Date.now()+'-'+Math.random().toString(16).slice(2);}
let slide=0,busy=false;
const back=document.getElementById('back');
const menu=document.getElementById('menu'),historyDialog=document.getElementById('history');
let conversations=[],activeConversation=null;
try{const saved=JSON.parse(localStorage.getItem('investment-live-chat-history-v1')||'[]');if(Array.isArray(saved))conversations=saved.filter(c=>typeof c.id==='string'&&typeof c.title==='string'&&Array.isArray(c.messages)).map(c=>({...c,history:Array.isArray(c.history)?c.history:[]}));}catch{}
function saveHistory(){try{localStorage.setItem('investment-live-chat-history-v1',JSON.stringify(conversations));}catch{}}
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
 activeConversation=c;messages.replaceChildren();c.messages.forEach(m=>renderMessage(m));if(c.pending)renderMessage({role:'assistant',text:'화면을 닫기 전 요청의 완료 여부를 확인하지 못했습니다.',error:true,request:c.pending});
 closeHistory(true);menu.hidden=true;document.getElementById('home').hidden=true;messages.hidden=false;back.hidden=false;input.placeholder='이어서 물어보세요';bottom();
 };const row=document.createElement('div');row.className='history-row';const remove=document.createElement('button');remove.className='delete-history';remove.setAttribute('aria-label',`${c.title} 대화 삭제`);remove.title='대화 삭제';remove.innerHTML='<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v7m4-7v7" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>';remove.onclick=()=>{conversations=conversations.filter(item=>item.id!==c.id);if(activeConversation?.id===c.id)activeConversation=null;saveHistory();renderHistory();const next=document.querySelector('.delete-history');(next||document.getElementById('close-history')).focus();};row.append(button,remove);list.append(row);});
}
menu.addEventListener('click',()=>{if(document.getElementById('home').hidden)return;renderHistory();openHistory();});
document.getElementById('close-history').onclick=()=>closeHistory();
historyDialog.addEventListener('click',e=>{if(e.target===historyDialog&&e.clientX>historyDialog.getBoundingClientRect().right)closeHistory();});

back.addEventListener('click',()=>{
  input.blur();
  activeConversation=null;
  menu.hidden=false;
  messages.hidden=true;
  back.hidden=true;
  document.getElementById('home').hidden=false;
  input.placeholder='투자 에이전트에게 물어보세요';
  messages.scrollTop=0;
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
function bottom(){messages.scrollTop=messages.scrollHeight;document.getElementById('new-message').hidden=true;}

function renderMessage(message,target){
 const el=target||append(message.role==='user'?'user':'assistant','');
 el.className=message.role==='user'?'user':'assistant';
 el.replaceChildren();
 const text=document.createElement('div');text.className='answer-text';text.textContent=message.text;el.append(text);
 if(message.error)el.classList.add('error');
 if(message.finished===false){const warning=document.createElement('p');warning.className='answer-warning';warning.textContent='처리 상태를 확인해야 합니다. 아래 안내를 확인해 주세요.';el.append(warning);}
 const sources=document.createElement('div');sources.className='sources';
 for(const source of message.sources||[]){if(typeof source.url!=='string')continue;let url;try{url=new URL(source.url);}catch{continue;}if(!['https:','http:'].includes(url.protocol))continue;const link=document.createElement('a');link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';link.textContent=source.report||source.title||url.hostname;sources.append(link);}
 if(sources.childElementCount)el.append(sources);
 for(const report of message.reports||[])el.append(ReportUI.render(report));
 if(message.request&&(message.error||(message.reports||[]).some(r=>['running','unknown'].includes(r.status)))){
  const check=document.createElement('button');check.className='check-report';check.textContent='같은 요청으로 결과 확인';check.type='button';
  check.onclick=()=>{if(!busy&&activeConversation)completeRequest(activeConversation,message.request,el,message);};el.append(check);
 }

 return el;
}
const newMessage=document.getElementById('new-message');
newMessage.onclick=bottom;
messages.addEventListener('scroll',()=>{if(messages.scrollHeight-messages.scrollTop-messages.clientHeight<80)newMessage.hidden=true;});
async function completeRequest(conversation,request,pending,oldMessage){
 busy=true;send.disabled=true;pending.className='assistant typing report-loading';pending.textContent='자료 조회 및 분석 중';pending.setAttribute('aria-busy','true');
 const started=Date.now(),timer=setInterval(()=>{pending.textContent='자료 조회 및 분석 중 · '+Math.floor((Date.now()-started)/1000)+'초';},1000);
 let answer;
 try{const data=await askAgent(request.question,request.history,request.id);answer={role:'assistant',text:data.answer,sources:data.sources,finished:data.finished,reports:data.reports||[],request};if(data.finished)conversation.history=data.messages;}
 catch(error){answer={role:'assistant',text:error.message+' 실행 결과가 불명확하면 아래 버튼으로 같은 요청을 확인하세요.',error:true,request};}
 finally{clearInterval(timer);}
 const follow=messages.scrollHeight-messages.scrollTop-messages.clientHeight<100;
 renderMessage(answer,pending);pending.removeAttribute('aria-busy');
 if(oldMessage){const i=conversation.messages.indexOf(oldMessage);if(i>=0)conversation.messages[i]=answer;else conversation.messages.push(answer);}else conversation.messages.push(answer);
 conversation.pending=null;saveHistory();busy=false;send.disabled=false;send.hidden=!input.value.trim();
 if(!messages.hidden){if(follow)bottom();else newMessage.hidden=false;}
}
document.getElementById('form').addEventListener('submit',async event=>{
 event.preventDefault();const question=input.value.trim();if(!question||busy)return;
 if(!activeConversation){activeConversation={id:makeId(),title:question,created:Date.now(),messages:[],history:[]};conversations.push(activeConversation);messages.replaceChildren();}
 const conversation=activeConversation;
 const user={role:'user',text:question};conversation.messages.push(user);renderMessage(user);
 const request={id:makeId(),question,history:conversation.history.slice(-20)};conversation.pending=request;saveHistory();
 menu.hidden=true;closeHistory(true);document.getElementById('home').hidden=true;messages.hidden=false;back.hidden=false;
 input.value='';input.style.height='38px';send.hidden=true;updateInputControls();input.placeholder='이어서 질문을 입력하세요';
 const pending=append('assistant','');bottom();await completeRequest(conversation,request,pending);
});
function updateViewport(){const viewport=window.visualViewport;document.documentElement.style.setProperty('--app-height',`${viewport?viewport.height:window.innerHeight}px`);document.documentElement.style.setProperty('--keyboard-inset','0px');}
window.visualViewport?.addEventListener('resize',updateViewport);window.addEventListener('resize',()=>{updateViewport();setSlide(slide);});
back.addEventListener('click',()=>{newMessage.hidden=true;});

// 메인 화면 지수 캐러셀(코스피/코스닥/코스피200) - fetchIndices()가 실패해도 빈 배열을 돌려주므로
// 카드는 그대로 "미연결" placeholder를 유지한다(index.html과 index_quotes.py 둘 다 같은 3개 순서).
async function loadIndices(){
 const cards=document.querySelectorAll('#track .card');
 const items=await fetchIndices();
 items.forEach((item,i)=>{
  const card=cards[i];if(!card||!item||item.error)return;
  const value=Number(item.value),change=Number(item.change),rate=Number(item.change_rate);
  if(!Number.isFinite(value)||!Number.isFinite(change)||!Number.isFinite(rate))return;
  const valueEl=card.querySelector('.value'),changeEl=card.querySelector('.change');
  valueEl.textContent=value.toLocaleString('ko-KR',{minimumFractionDigits:2,maximumFractionDigits:2});
  const sign=change>0?'+':'';
  changeEl.textContent=`${sign}${change.toFixed(2)} (${sign}${rate.toFixed(2)}%)`;
  changeEl.classList.toggle('up',change>0);changeEl.classList.toggle('down',change<0);
 });
}

updateViewport();setSlide(0);loadIndices();
if(location.hash==='#history'){renderHistory();openHistory();}
