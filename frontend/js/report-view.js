/* Render structured reports with DOM text nodes; no model HTML is executed. */
(() => {
 let sequence=0;
 const node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=String(text);if(cls)n.className=cls;return n;};
 const fmt=value=>{if(value===null||value===undefined)return '미확보';const [whole,decimal]=String(value).split('.');return whole.replace(/\B(?=(\d{3})+(?!\d))/g,',')+(decimal?'.'+decimal:'');};
 const safeURL=value=>{try{const u=new URL(value);return ['https:','http:'].includes(u.protocol)?u.href:null;}catch{return null;}};
 const statuses={running:'리포트 생성 중',unknown:'생성 완료 여부 확인 필요',failed:'리포트 생성 실패',not_connected:'리포트 서비스 미연결',needs_input:'추가 정보 필요',partial:'일부 자료 부족',ok:'리포트 결과'};
 function refs(ids,target,links){for(const id of ids||[]){if(!links.has(id))continue;const a=node('a','['+links.get(id).number+']','report-ref');a.href='#'+links.get(id).anchor;target.append(a);}}
 function table(headers,rows,caption){const wrap=node('div',undefined,'report-table-wrap'),t=node('table',undefined,'report-table');t.append(node('caption',caption));const head=node('thead'),hr=node('tr');headers.forEach(x=>hr.append(node('th',x)));head.append(hr);t.append(head);const body=node('tbody');rows.forEach(cells=>{const tr=node('tr');cells.forEach((value,i)=>{const cell=node(i===0?'th':'td');if(i===0)cell.scope='row';if(value instanceof Node)cell.append(value);else cell.textContent=value;tr.append(cell);});body.append(tr);});t.append(body);wrap.append(t);return wrap;}
 function chart(rows,metric,basis,links){
  const card=node('article',undefined,'report-chart-card');card.append(node('h5',metric));
  const values=rows.map(r=>r.values?.find(v=>v.metric===metric)),numbers=values.map(v=>v&&Number.isFinite(Number(v.value))?Number(v.value):null);
  if(numbers.every(v=>v===null)){card.append(node('p','자료 미확보','report-muted'));return card;}
  const peak=Math.max(...numbers.filter(v=>v!==null).map(Math.abs),0),factor=peak>=10000?10000:1,unit=factor===10000?'조원':'억원';
  const normalized=numbers.map(v=>v===null?null:v/factor),low=Math.min(0,...normalized.filter(v=>v!==null)),high=Math.max(0,...normalized.filter(v=>v!==null));
  const min=low,max=high===low?high+1:high,W=420,H=210,L=65,R=18,T=25,B=38;
  const x=i=>L+(W-L-R)*(rows.length===1?.5:i/(rows.length-1)),y=v=>T+(H-T-B)*(max-v)/(max-min);
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.setAttribute('role','img');svg.setAttribute('aria-label',`${basis} ${metric} 연간 추이. 단위 ${unit}. 상세 값은 아래 표에서 확인하세요.`);
  const shape=(tag,attrs,text)=>{const n=document.createElementNS(svg.namespaceURI,tag);Object.entries(attrs).forEach(([k,v])=>n.setAttribute(k,v));if(text!==undefined)n.textContent=text;svg.append(n);return n;};
  shape('text',{x:L,y:15,'font-size':11,fill:'#657080'},unit);
  for(let i=0;i<4;i++){const v=min+(max-min)*i/3;shape('line',{x1:L,y1:y(v),x2:W-R,y2:y(v),stroke:'#e7ecf2'});shape('text',{x:L-7,y:y(v)+4,'text-anchor':'end','font-size':10,fill:'#657080'},new Intl.NumberFormat('ko-KR',{maximumFractionDigits:2}).format(v));}
  shape('line',{x1:L,y1:y(0),x2:W-R,y2:y(0),stroke:'#8492a4','stroke-dasharray':'4 3'});
  let d='',open=false;normalized.forEach((v,i)=>{if(v===null){open=false;return;}d+=(open?'L':'M')+x(i)+' '+y(v)+' ';open=true;});
  shape('path',{d,fill:'none',stroke:'#235f94','stroke-width':2.5});
  normalized.forEach((v,i)=>{shape('text',{x:x(i),y:H-12,'text-anchor':'middle','font-size':10,fill:'#657080'},rows[i].year);if(v!==null){const c=shape('circle',{cx:x(i),cy:y(v),r:4,fill:'#235f94'});const title=document.createElementNS(svg.namespaceURI,'title');title.textContent=rows[i].year+'년 '+fmt(values[i].value)+'억원';c.append(title);}});
  card.append(svg);
  const detail=node('details');detail.append(node('summary','수치·출처 확인'));
  detail.append(table(['연도','값 · 억원'],rows.map((r,i)=>{const cell=node('span',fmt(values[i]?.value));refs(values[i]?.source_ids,cell,links);return [r.year,cell];}),basis+' '+metric+' 연간 실적'));
  card.append(detail);return card;
 }
 function markdown(result){const r=result.report;if(!r)return result.answer||'리포트 없음';const clean=v=>String(v??'').replace(/\|/g,'\\|').replace(/\r?\n/g,' ');let lines=[`# ${clean(r.company_name)} 리포트`,'',`기준일: ${r.as_of}`,'',result.publication?.message||''];
  for(const [key,title] of [['summary','핵심 요약'],['issues','주요 이슈'],['positives','긍정 요인'],['risks','위험 요인']]){if(r[key]?.length)lines.push('',`## ${title}`,...r[key].map(c=>'- '+c.text+' ['+(c.source_ids||[]).join(', ')+']'));}
  if(r.financial_history?.length){lines.push('','## 연간 실적 · 단위 억원','| 연도·기준 | 매출액 | 영업이익 | 당기순이익 |','|---|---:|---:|---:|');for(const row of r.financial_history)lines.push('| '+row.year+' '+row.basis+' | '+['매출액','영업이익','당기순이익'].map(m=>{const v=row.values.find(v=>v.metric===m);return v?clean(v.value)+' ['+(v.source_ids||[]).join(', ')+']':'미확보';}).join(' | ')+' |');}
  if(r.financials?.length){lines.push('','## 정기보고서 실적 비교','| 항목·기간·기준·단위 | 당기 | 전년 |','|---|---:|---:|');for(const v of r.financials)lines.push('| '+[v.metric,v.year+' Q'+v.quarter,v.basis,v.period,v.unit].map(clean).join(' · ')+' | '+clean(v.current)+' | '+(v.previous===null?'미확보':clean(v.previous))+' |');}
  if(r.indicators?.length){lines.push('','## 재무 지표');for(const v of r.indicators)lines.push('- '+clean(v.metric)+': '+clean(v.value)+clean(v.unit)+' ['+(v.source_ids||[]).join(', ')+']');}
  if(r.market_data?.length){lines.push('','## 시장 자료');for(const v of r.market_data)lines.push('- '+clean(v.metric)+': '+clean(v.value)+clean(v.unit)+' · 관측 '+v.observed_at+' ['+(v.source_ids||[]).join(', ')+']');}
  for(const [key,title] of [['limitations','자료 한계'],['watch_items','다음에 확인할 사항']])if(r[key]?.length)lines.push('',`## ${title}`,...r[key].map(v=>'- '+v));
  lines.push('','## 출처');for(const s of r.sources||[]){const url=safeURL(s.url);lines.push('- '+clean(s.source_id)+': '+clean(s.title)+(url?' — '+url:''));}return lines.join('\n')+'\n';
 }
 function download(result,format){const payload=format==='json'?JSON.stringify({run_id:result.run_id,publication:result.publication,report:result.report},null,2):markdown(result);const url=URL.createObjectURL(new Blob([payload],{type:format==='json'?'application/json;charset=utf-8':'text/markdown;charset=utf-8'}));const a=node('a');a.href=url;a.download='report-'+String(result.report.company_code||'company').replace(/[^a-zA-Z0-9_-]/g,'')+'-'+result.report.as_of+'.'+(format==='json'?'json':'md');document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
 function render(result){const host=node('section',undefined,'report-result');host.dataset.status=result.status||'ok';host.append(node('h3',statuses[result.status]||'리포트 결과'));
  if(!result.report){const p=node('p',result.answer||result.publication?.message||'자료를 확인하지 못했습니다.','report-notice');if(result.status==='running')p.classList.add('report-pending');host.append(p);return host;}
  const r=result.report,links=new Map((r.sources||[]).map((s,i)=>[s.source_id,{number:i+1,anchor:'report-'+sequence+'-source-'+i}]));sequence++;
  host.append(node('h4',r.company_name+' · 기업 리포트'),node('p','기준일 '+r.as_of,'report-muted'));
  if(result.publication?.message)host.append(node('p',result.publication.message,'report-notice'));
  const section=(title)=>{const s=node('section',undefined,'report-section');s.append(node('h4',title));host.append(s);return s;};
  for(const [key,title] of [['summary','핵심 요약'],['issues','주요 이슈'],['positives','긍정 요인'],['risks','위험 요인']])if(r[key]?.length){const s=section(title);for(const c of r[key]){if(c.heading)s.append(node('h5',c.heading));const p=node('p',c.text);refs(c.source_ids,p,links);s.append(p);}}
  const history=section('최근 5년 연간 실적');history.append(node('p','항목별 축은 서로 다릅니다. 빈 구간은 미확보이며 0으로 채우지 않습니다.','report-muted'));
  if(!r.financial_history?.length)history.append(node('p','연간 실적 자료를 확보하지 못했습니다.','report-muted'));
  for(const basis of [...new Set((r.financial_history||[]).map(row=>row.basis))]){history.append(node('h5',basis+' 기준'));const grid=node('div',undefined,'report-chart-grid');const rows=r.financial_history.filter(row=>row.basis===basis).sort((a,b)=>a.year-b.year);for(const metric of ['매출액','영업이익','당기순이익'])grid.append(chart(rows,metric,basis,links));history.append(grid);}
  if(r.financials?.length){const s=section('정기보고서 기준 실적 비교');s.append(table(['항목·기간·기준','당기','전년 동기'],r.financials.map(v=>{const label=node('span',`${v.metric} · ${v.year} Q${v.quarter} · ${v.basis} / ${v.period} (${v.unit})`);refs(v.source_ids,label,links);return [label,fmt(v.current),fmt(v.previous)];}),'실적 비교'))};
  if(r.indicators?.length){const s=section('확인된 재무 지표');s.append(table(['항목·기간·기준','값'],r.indicators.map(v=>{const label=node('span',`${v.metric} · ${v.year} Q${v.quarter} · ${v.basis} / ${v.period}`);refs(v.source_ids,label,links);return [label,fmt(v.value)+(v.unit||'')];}),'재무 지표'))};
  if(r.market_data?.length){const s=section('시장 자료');s.append(table(['항목','값','관측 시각'],r.market_data.map(v=>{const label=node('span',v.metric);refs(v.source_ids,label,links);return [label,fmt(v.value)+v.unit,v.observed_at];}),'선행 Agent가 전달한 시장 자료'))};
  for(const [key,title] of [['limitations','자료 한계'],['watch_items','다음에 확인할 사항']])if(r[key]?.length){const s=section(title),ul=node('ul');r[key].forEach(v=>ul.append(node('li',v)));s.append(ul);}
  const sources=section('출처');for(const [i,s] of (r.sources||[]).entries()){const p=node('p');p.id=links.get(s.source_id).anchor;const url=safeURL(s.url);if(url){const a=node('a','['+(i+1)+'] '+s.title);a.href=url;a.target='_blank';a.rel='noopener noreferrer';p.append(a);}else p.textContent='['+(i+1)+'] '+s.title;sources.append(p);}
  const downloads=node('div',undefined,'report-downloads');for(const [format,label] of [['md','Markdown 다운로드'],['json','JSON 다운로드']]){const b=node('button',label);b.type='button';b.onclick=()=>download(result,format);downloads.append(b);}host.append(downloads);return host;
 }
 let activeDialog=null;
 function preview(result){
  if(!result.report)return render(result);
  const r=result.report,host=node('section',undefined,'report-preview');
  host.dataset.status=result.status||'ok';
  host.append(node('h3',r.company_name+' · 기업 리포트'),node('p','기준일 '+r.as_of,'report-muted'));
  if(result.publication?.message)host.append(node('p',result.publication.message,'report-notice'));
  const open=node('button','리포트 보기','report-open');open.type='button';open.setAttribute('aria-haspopup','dialog');
  open.onclick=()=>{
   if(activeDialog)activeDialog.close();
   const dialog=node('dialog',undefined,'report-dialog'),head=node('header',undefined,'report-dialog-header');
   const title=node('h2',r.company_name+' · 기업 리포트');title.id='report-dialog-title-'+sequence++;
   dialog.setAttribute('aria-labelledby',title.id);
   const close=node('button','닫기','report-close');close.type='button';close.autofocus=true;
   close.onclick=()=>dialog.close();head.append(title,close);
   const body=node('div',undefined,'report-dialog-body');body.append(render(result));dialog.append(head,body);
   dialog.addEventListener('click',event=>{if(event.target!==dialog)return;const rect=dialog.getBoundingClientRect();if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)dialog.close();});
   dialog.addEventListener('close',()=>{dialog.remove();if(activeDialog===dialog){activeDialog=null;document.body.classList.remove('report-modal-open');}if(open.isConnected)open.focus();},{once:true});
   document.body.append(dialog);activeDialog=dialog;document.body.classList.add('report-modal-open');dialog.showModal();
  };
  host.append(open);return host;
 }
 window.ReportUI={render:preview,markdown};
})();
