'use strict';
const $=s=>document.querySelector(s), modal=$('#modal');
const esc=v=>String(v??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const paths={home:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',list:'M4 4h16v16H4z M4 9h16M4 14h16M10 9v11',chart:'M4 3v17h17 M8 15l4-6 4 3 5-8',file:'M6 3h8l5 5v13H6z M14 3v6h5M9 13h7M9 17h6',bot:'M12 3c0 6-3 9-9 9 6 0 9 3 9 9 0-6 3-9 9-9-6 0-9-3-9-9ZM20 2v5M17.5 4.5h5',plus:'M12 5v14M5 12h14',up:'M12 20V4M5 11l7-7 7 7',arr:'M4 12h16m-6-6 6 6-6 6',down:'M5 9l7 7 7-7',upload:'M12 16V3M6 9l6-6 6 6M4 15v6h16v-6',db:'M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0v12a8 3 0 0 0 16 0V6 M4 12a8 3 0 0 0 16 0',check:'M4 12l5 5L20 6',clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2',close:'M6 6l12 12M6 18 18 6',save:'M12 3v13M6 10l6 6 6-6M4 16v5h16v-5',gear:'M3 6h5m4 0h9M3 17h9m4 0h5M8 4h4v4H8zM12 15h4v4h-4z',lock:'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3',wave:'M2 12h5l3-8 4 16 3-8h5',chat:'M3 4h18v13H9l-6 4zM7 9h10M7 13h6'};
const ic=(k,n=17)=>'<svg class="icon" width="'+n+'" height="'+n+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+paths[k]+'"/></svg>';
const btn=(id,label,cl='',icon='')=>`<button type="button" data-do="${id}" class="${cl}">${icon?ic(icon):''}${label}</button>`;
const num=(v,n=1)=>v==null?'—':v.toLocaleString('zh-CN',{maximumFractionDigits:n});
const wan=v=>v==null?'—':num(v/1e4,2), pct=v=>v==null?'—':num(v*100,1)+'%';
const time=t=>t?.slice(5,19).replace('T',' ')||'—';
let state,r,s,p,gs,active,page='home',mode='avg',sort='id',messages=[],provider='codex',draft='',selected=null,busy=false,asking=false;
let notifyTimer,attachData=true,connection=null;
function deepseekStatus(){
 const value=state.info.deepseek?.verified;
 return value===true?'DeepSeek 已连接':value===false?'DeepSeek 请求失败':'DeepSeek 待验证'
}
function connectionRow(){
 return '<div class="probeRow"><small>'+(connection===true?'已收到模型回复':connection===false?'上次连接失败':'连接待测')+'</small>'+btn('probe','测试对话','plain')+btn('local','本地统计','plain')+'</div>'
}
function toast(t){clearTimeout(notifyTimer);$('#toast').textContent=t;$('#toast').className='show';notifyTimer=setTimeout(()=>$('#toast').className='',4500)}
const serviceNotice='本机服务已断开。请保留输入，重新启动 AgentLab 后核对记录，勿重复提交。';
function showConnection(ok){
 const banner=$('#serviceBanner');
 if(ok && banner.hidden)return;
 banner.hidden=ok;
 banner.innerHTML=ok?'':serviceNotice+' '+btn('reconnect','重新连接');
}
async function health(){
 try{
  const res=await fetch('/health',{cache:'no-store',signal:AbortSignal.timeout(3500)});
  const live=await res.json();
  if(!res.ok||live.service!=='agent-lab')throw Error();
  showConnection(true);
  if(state && (state.info.localOnly!==live.localOnly||Boolean(state.info.deepseek)!==live.deepseek)){
   state.info.localOnly=live.localOnly;
   if(!live.deepseek)state.info.deepseek=null;
   if(live.localOnly||(provider==='deepseek'&&!live.deepseek)){provider='local';refreshChat()}
   toast('服务模式已变化，请核对未提交内容后刷新。')
  }
  if(state?.info.deepseek&&live.deepseek&&typeof live.verified==='boolean'){
   state.info.deepseek.verified=live.verified;
   if($('#deepseekStatus'))$('#deepseekStatus').textContent=deepseekStatus()
  }
  return true
 }catch{showConnection(false);return false}
}
async function request(action,data={}){
 let resp,v;
 try{
  resp=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-DM-Lab':'1'},body:JSON.stringify({action,id:state?.id,rev:state?.rev,...data}),signal:AbortSignal.timeout(action==='agent_probe'?195000:action==='ping'?85000:75000)});
  v=await resp.json()
 }catch(e){
  if(await health())throw Error(e.name==='TimeoutError'?'请求等待超时，服务仍在线。请先核对处理结果。':'连接中断，服务已恢复。请先核对处理结果。');
  throw Error(serviceNotice)
 }
 showConnection(true);
 if(!resp.ok)throw Error(v.error||'请求失败');return v;
}
function apply(v){
 if(state?.id!==v.id){pane='decision';messages=[];draft='';selected=null;page='home';sort='id';mode='avg';provider=v.info.localOnly?'local':v.info.deepseek?'deepseek':v.info.connection?.ok?'codex':'local';attachData=!v.info.deepseek;resetBench()}
 if(v.info.localOnly||(provider==='deepseek'&&!v.info.deepseek))provider='local';
 connection=v.info.connection?.ok??null;state=v;r=v.run;s=v.summary;p=v.plan;gs=r.groups;active=!r.archive&&gs.length&&!gs.at(-1).closed?gs.at(-1):null;
 localStorage.setItem('agentlab-last',String(v.id));render();
}
async function mutate(action,data={},msg='已保存'){
 if(busy)throw Error('正在保存，请稍候。');busy=true;
 try{const v=await request(action,data);modal.close();apply(v);toast(msg)}
 finally{busy=false}
}
function show(title,body,wide=false){
 modal.className=wide?'wide':'';
 modal.innerHTML=`<header><h2>${title}</h2>${btn('close','<span class="sr">关闭</span>','plain','close')}</header>`+body;
 if(!modal.open)modal.showModal();
 modal.scrollTop=0;
}
const form=(id,html,label)=>`<form id="${id}">${html}<div class="actions">${btn('close','取消')}<button class="primary">${label}</button></div></form>`;
const field=(label,name,value='',extra='',type='text')=>`<label>${label}<input type="${type}" name="${name}" value="${esc(value)}" required ${extra}></label>`;
const note=(title='备注（可选）',req=false)=>`<label>${title}<textarea name="note" rows="2" maxlength="500" ${req?'required':''}></textarea></label>`;
const tag=g=>`<span class="tag ${g.role==='参考'?'green':''}">${esc(g.role)}</span>`;
const pages={home:['指挥中心','home'],agent:['Agent 工作台','bot'],tools:['面形与优化','wave'],data:['测量记录','list'],review:['逐轮复盘','chart'],log:['决策日志','clock'],report:['分析报告','file'],debug:['调试日志','list']};
function render(){
 let chat=$('#question');if(chat&&Number(chat.dataset.run)===state.id)draft=chat.value;
 $('#app').innerHTML=`<nav>
 <div class="brand"><img src="/mark.svg" alt="">AgentLab</div>
 <div class="kicker">工作空间</div>
 ${Object.entries(pages).map(([id,[title,k]])=>btn('page:'+id,title,id===page?'on':'',k)).join('')}
 <div class="kicker">实验管理</div>${btn('import','导入快照','','upload')}${btn('export','备份数据','','db')}
 <div class="foot">${btn('model','模型设置','','gear')}<div class="local"><i></i>本机存储</div></div></nav>
 <div class="shell"><header class="top"><div class="flex"><span class="crumb">SID4</span><span class="slash">/</span>
 <div class="picker"><select aria-label="切换场次" id="switch">${state.runs.map(x=>`<option value="${x.id}" ${x.id===state.id?'selected':''}>${esc(x.name)} · ${x.archive?'快照':'实验'} #${x.id}</option>`).join('')}</select>${ic('down',14)}</div></div>
 <div class="flex">${btn('refresh','刷新','plain')}${btn('new','新建实验','primary','plus')}</div></header>
 <div class="layout"><main><div class="heading"><div><div class="eyebrow">${r.archive?'历史快照 · 原始数据只读':'现场记录 · '+esc(r.operator)}${r.locked?' · 已锁定验证':''}</div>
 <h1>${page==='home'?esc(r.name):pages[page][0]}</h1></div>${page==='home'?btn('page:report','查看报告','','file'):page==='data'?btn('csv','导出明细','','save'):''}</div>
 ${page==='home'?dashboard():page==='agent'?agentView():page==='tools'?toolsView():page==='debug'?logsView():page==='data'?records(false):page==='review'?reviews():page==='log'?decisions():reportView()}</main>
 ${agentAside()}</div></div>`;
 if(page==='debug')loadLogs().catch(e=>toast(e.message));
 if($('#reportText'))loadReport().catch(e=>toast(e.message));
 scrollChat();
}
function dashboard(){
 const cards=[
 [r.archive?'有效发次':'已消耗发次',r.archive?s.n:s.used,r.archive?'发':'/ '+r.budget,r.archive?s.raw+' 发有逐发值':'还可用 '+s.left+' 发'],
 ['质子数均值',wan(s.avg),'万',s.surfaces+(r.archive?' 种面形':' 个面形标识')],
 ['最高组均值',wan(s.best),'万',s.top?'第 '+s.top+' 组':'等待测量'],
 ['组内 CV 中位数',s.cv==null?'—':num(100*s.cv),'%','逐发相对波动']];
 return `${!r.archive&&active?work():''}${mission()}${!r.archive&&!active?work():''}<section class="panel metrics">${cards.map(([a,b,c,d])=>`<div><small>${a}</small><strong>${b} <em>${c}</em></strong><small>${d}</small></div>`).join('')}</section>
 <section class="panel plot"><div class="between"><h2>质子数变化</h2><div class="seg">${btn('plot:avg','组均值',mode==='avg'?'sel':'')}${btn('plot:raw','逐发',mode==='raw'?'sel':'')}</div></div>
 <div class="legend"><span><i></i>${mode==='raw'?'有效逐发值':'每组均值'}</span><span><b></b>全场均值</span><small>单位 · 万个</small></div>
 ${graph()}<div id="hint">${selected?hint(gs.find(g=>g.id===selected)):mode==='avg'?'按组号排列 · 选择数据点查看原始发次':'按原始记录顺序 · 仅展示有逐发值的数据'}</div></section>
 ${records(true)}`
}
function work(){
 const canLock=gs.some(g=>g.role==='候选'&&g.n)&&!r.locked&&s.left>=2;
 if(active)return `<section class="panel running"><div class="between"><h2>第 ${active.id} 组 · ${esc(active.label)} ${tag(active)}</h2><span>${active.shots.length} / ${active.target} 发</span></div>
 <form id="take"><label class="tick"><input type="checkbox" name="confirm" required> 我已核对实际加载的面形为 ${esc(active.label)}</label>
 <div class="inputs"><input type="number" required min="0" step="any" name="value" placeholder="质子总数（个），如 2.8e7" aria-label="质子总数"><input name="note" maxlength="500" placeholder="本发备注（可选）" aria-label="备注"><button class="primary">记录一发</button></div></form>
 <div class="between"><small>当前有效 ${active.n} 发 · 均值 ${wan(active.avg)} 万</small>${btn('closegroup','提前结束','plain')}</div></section>`;
 const c=r.agent.current;
 return `<section class="panel running"><div class="between"><h2>${c.status==='pending'?'待审阅 · ':''}${esc(c.title)}</h2><div class="flex">${c.status==='pending'?btn('agent:accept','审阅方案','primary'):c.status==='rejected'?btn('agent:replan','重新规划','primary'):btn('page:report','整理报告','primary')}</div></div>
 <div class="flex">${s.left?btn('plan','手动安排','plain'):''}${canLock?btn('lock','锁定验证','plain'):''}${btn('page:agent','任务依据','link','arr')}</div>
 ${r.locked?'<p>验证阶段 · 相对参考变化 '+pct(s.gain)+'</p>':''}</section>`
}
function hint(g){return g?`第 ${g.id} 组 · ${esc(g.label)}　${g.n} 发　均值 ${wan(g.avg)} 万　CV ${pct(g.cv)}`:''}
function graph(){
 const raw=mode==='raw',pts=[];
 gs.forEach(g=>{if(raw)g.raw.forEach(y=>pts.push({g,y}));else if(g.n)pts.push({g,y:g.avg})});
 if(!pts.length)return '<div class="empty">记录有效发次后，这里会显示质子数变化。</div>';
 const width=736,H=242,l=54,R=708,T=18,B=208;
 const mx=pts.reduce((m,p)=>Math.max(m,p.y/1e4),Math.max(1,s.avg/1e4));
 const step=10**Math.floor(Math.log10(mx/4)),max=Math.ceil(mx/4/step)*4*step;
 const y=v=>B-v/1e4/max*(B-T),x=i=>pts.length===1?(l+R)/2:l+i/(pts.length-1)*(R-l);
 const line=pts.map((p,i)=>[x(i),y(p.y)].join(',')).join(' ');
 let svg=`<svg class="chart" viewBox="0 0 ${width} ${H}" role="img" aria-label="四极透镜后质子数"><defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#22a787" stop-opacity=".20"/><stop offset="1" stop-color="#22a787" stop-opacity=".01"/></linearGradient></defs>`;
 for(let i=0;i<=4;i++){let yy=T+i*(B-T)/4;svg+=`<path d="M${l} ${yy}H${R}" stroke="#e9eeec"/><text x="${l-10}" y="${yy+4}" text-anchor="end">${num(max*(4-i)/4)}</text>`}
 svg+=`<path d="M${l} ${y(s.avg)}H${R}" stroke="#9ca8ab" stroke-dasharray="5 5"/>`;
 if(!raw&&pts.length>1)svg+=`<polygon points="${l},${B} ${line} ${R},${B}" fill="url(#fill)"/><polyline points="${line}" fill="none" stroke="#09826c" stroke-width="2.4" stroke-linejoin="round"/>`;
 pts.forEach(({g,y:v},i)=>{
 let xx=x(i),yy=y(v),best=!raw&&g.id===s.top;
 if(i%Math.ceil(pts.length/8)===0||i===pts.length-1&&i%Math.ceil(pts.length/8)>1)svg+=`<text x="${xx}" y="231" text-anchor="middle">${raw?i+1:'#'+g.id}</text>`;
 svg+=`<g data-do="detail:${g.id}" data-hint="${g.id}"><title>${esc(g.label)} · ${num(v)} 个</title>${best?`<circle cx="${xx}" cy="${yy}" r="10" fill="#fae4bc"/>`:''}<circle cx="${xx}" cy="${yy}" r="${raw?3:best?5:3.9}" fill="${best?'#d6861b':'#08816b'}" opacity="${raw?.7:1}" stroke="white" stroke-width="1.2"/><circle cx="${xx}" cy="${yy}" r="${raw?5:10}" fill="transparent"/></g>`;
 });
 return svg+'</svg>';
}
function records(short){
 let rows=[...gs];
 const by=short?(r.archive?'avg':'recent'):sort;
 if(by==='avg')rows.sort((a,b)=>(b.avg??-1)-(a.avg??-1));
 if(by==='cv')rows.sort((a,b)=>(a.cv??Infinity)-(b.cv??Infinity));
 if(by==='recent')rows.reverse();
 if(short)rows=rows.slice(0,5);
 return `<section class="panel table"><div class="between"><h2>${short?(r.archive?'高均值面形':'最近测量'):'全部记录 · '+gs.length+' 组'}</h2>${short?btn('page:data','查看全部 '+ic('arr',14),'plain'):`<select id="sort" aria-label="排序">${Object.entries({id:'组号顺序',recent:'最近优先',avg:'均值从高到低',cv:'CV 从低到高'}).map(([v,k])=>`<option value="${v}" ${v===sort?'selected':''}>${k}</option>`).join('')}</select>`}</div>
 <div class="scroll"><table><thead><tr><th>组号 / 面形</th><th>有效发数</th><th>均值（万）</th><th>标准差（万）</th><th>CV</th><th></th></tr></thead><tbody>
 ${rows.map(g=>`<tr data-do="detail:${g.id}"><td><button type="button" class="rowname">${r.archive?'':g.id+' · '}${esc(g.label)}</button> ${g.role!=='历史'?tag(g):''}</td><td>${g.n}</td><td>${wan(g.avg)}</td><td>${wan(g.sd)}</td><td>${pct(g.cv)}</td><td>${ic('arr',14)}</td></tr>`).join('')}
 </tbody></table></div>${rows.length?'':'<p class="empty">尚未安排测量。</p>'}<p class="caption">${esc(state.quality)}</p></section>`
}
function decisions(){
 const labels={correct:'更正录入',review:'保存复盘',plan:'确认计划',shot:'记录发次',void:'作废发次',close:'提前结束',lock:'锁定候选',skip:'跳过建议',conclusion:'保存结论'};
 return `<section class="panel pad"><h2>操作时间线</h2><p>${esc(state.quality)}</p>${[...r.events].reverse().map(e=>`<article><small>${time(e.time)} · ${esc(r.operator)}</small><h3>${labels[e.action]} ${esc(e.label)} ${e.shot?'#'+e.shot:''}${e.count?' · '+e.count+' 发':''}</h3>${e.proposal?'<p>当时建议 · '+esc(e.proposal.title)+' '+esc(e.proposal.label)+'</p>':''}${esc(e.note||e.text)}</article>`).join('')||'<div class="empty">暂无平台操作记录</div>'}</section>`
}
function reportView(){
 return `<section class="panel pad"><div class="between"><h2>实验员结论</h2>${btn('draft','辅助起草','plain','bot')}</div>
 ${r.recheck?'<p class="err">数据有变，请重新核对实验员结论。</p>':''}<form id="conclude"><textarea name="text" id="conclusion" rows="4" maxlength="4000" placeholder="填写判断、工况变化、异常原因或后续安排…">${esc(r.conclusion)}</textarea><div class="actions"><button class="primary">保存结论</button></div></form></section>
 <section class="panel pad"><div class="between"><h2>报告预览</h2><div class="flex">${btn('print','打印 / PDF')}${btn('md','导出 Markdown','','save')}</div></div><div id="reportText"></div></section>`
}
async function loadReport(){
 const dom=$('#reportText');const text=(await request('report')).text;
 dom.innerHTML=text.split('\n\n').map(x=>x.startsWith('## ')?'<h3>'+esc(x.slice(3))+'</h3>':x.startsWith('# ')?'<h2>'+esc(x.slice(2))+'</h2>':x.startsWith('| ')?'<div class="scroll"><table>'+x.split('\n').filter((_,i)=>i!==1).map(l=>'<tr>'+l.split('|').slice(1,-1).map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')+'</table></div>':'<p>'+esc(x)+'</p>').join('')
}

function chatBody(){
 const hasPair=[15,16].every(i=>gs.some(g=>g.id===i));
 const qs=[hasPair?'对比 #15 和 #16':'哪组最稳定？','能看出系统漂移吗？','下一步怎么安排？'];
 return `<aside class="panel"><div class="between"><h2>${ic('bot',21)} 实验助手</h2>${btn('model',provider==='local'?'本地统计':esc(modelConfig().model),'status')}</div>
 ${state.info.localOnly?'<div class="probeRow"><small>仅本机计算 · 不发送数据</small>'+btn('model','使用 DeepSeek','plain')+'</div>':provider==='deepseek'?'<div class="probeRow"><small id="deepseekStatus">'+deepseekStatus()+'</small>'+btn('agentTest','Agent 自检','plain')+btn('local','本地统计','plain')+'</div>':provider==='codex'?connectionRow():provider==='local'&&state.info.deepseek?'<div class="probeRow"><small>仅本机计算</small>'+btn('deepseek','切回 DeepSeek','plain')+'</div>':provider==='local'?'<div class="probeRow"><small>'+(connection===false?'Codex 上次连接失败':'离线 · 规则分析')+'</small>'+btn('probe','测试对话','plain')+btn('codex','切回 Codex','plain')+'</div>':''}
 <div id="chatHistory">
 <small>可追问当前场次</small><div class="chips">${qs.map((q,i)=>btn('ask:'+i,q,'chip')).join('')}</div>
 ${messages.map((m,i)=>`<div class="msg ${m.role==='我'?'user':''}"><small>${esc(m.role)}</small><div>${esc(m.text)}</div>${m.failed?btn('retry:'+i,'重试','link')+((m.cached||m.via==='local')?'':btn('fallback:'+i,'用本地统计回答','plain')):''}${m.group&&m.role!=='请求未完成'?btn('adopt:'+i,'审阅并加入第 '+m.group+' 轮','link'):''}${page==='report'&&m.role!=='我'&&!m.failed?btn('cite:'+i,'插入结论草稿','link'):''}</div>`).join('')}${asking?'<p>正在等待助手回复…</p>':''}</div>
 ${['codex','deepseek'].includes(provider)?`<div class="between assistopt"><label class="tick"><input type="checkbox" id="attach" ${asking?'disabled':''} ${attachData?'checked':''}>附带本场摘要</label>${btn('resetChat','清空对话','plain')}</div>`:''}
 <form id="ask"><textarea id="question" data-run="${state.id}" aria-label="向助手提问" rows="2" placeholder="${provider==='deepseek'&&!attachData?'直接对话，分析本场请勾选摘要…':'询问本场数据或实验安排…'}">${esc(draft)}</textarea><div class="between">${btn('copy','复制上下文','plain')}<button aria-label="发送问题" class="primary" ${asking?'disabled':''}>${ic('up')}</button></div></form>
 <small class="disclaimer">${provider==='deepseek'?'DeepSeek · 最近 4 轮 · 关闭摘要仍保留对话，清空可重置':provider==='codex'?'经本机 Codex 发送到 ChatGPT · 最近 4 轮':'建议仅供参考 · 由实验员决定'}</small></aside>`
}
function newRun(fromPlan=false){
 const day=new Date().toLocaleDateString('zh-CN',{month:'numeric',day:'numeric',timeZone:'Asia/Shanghai'});
 const name=day+' · 质子输运';
 show('新建实验',form('new',field('实验名称','name',name)+`<div class="pair">${field('实验员','operator',r.archive?'':r.operator)}${field('总预算（发）','budget',240,'min="1" max="10000"','number')}</div>
 <div class="pair">${field('固定参考标识','ref','A')}${field('首个候选标识','candidate',fromPlan&&r.agent.current?.best?r.agent.current.best.label:'B')}</div>
 ${preferences()}<p>新任务从零开始，历史面形只带入标识，实际文件由实验员核对。</p>`,'创建任务并规划'),true)
}
function details(i){
 const g=gs.find(g=>g.id===i);
 const shots=r.archive?g.raw.map((v,j)=>({id:j+1,value:v})):g.shots;
 show('第 '+i+' 组 · '+esc(g.label),`<div class="between">${tag(g)}<strong>均值 ${wan(g.avg)} 万 · CV ${pct(g.cv)}</strong></div>
 <p>${esc(g.note)} ${g.created?time(g.created):''}</p>
 ${shots.length?`<div class="scroll"><table><thead><tr><th>发次</th><th>实测质子数（个）</th><th>记录</th><th></th></tr></thead><tbody>${shots.map(t=>`<tr class="${t.void?'void':''}"><td>#${t.id}</td><td>${esc(t.corrected??t.value)}${t.corrected!=null?'<br><small>初录 '+esc(t.value)+'</small>':''}</td><td>${esc(t.time?time(t.time)+' '+t.note:'')} ${t.void?'作废 · '+esc(t.void):''}</td><td>${!r.archive&&!t.void?btn('correct:'+t.id,'更正','plain')+btn('void:'+t.id,'作废','plain'):''}</td></tr>`).join('')}</tbody></table></div>`:g.n?'<p>仅保留了 '+g.n+' 发的汇总数据。</p>':'<p>尚无逐发记录。</p>'}
 ${g.vector?'<details><summary>查看 52 维面形记录</summary><pre>'+g.vector.join('　')+'</pre></details>':'<p>仅记录面形标识。</p>'}
 <p>标准差 ${wan(g.sd)} 万 · 有效 ${g.n} 发</p>${btn('askdetail:'+i,'询问这一组','link','bot')}`,true)
}
function plan(){
 const locked=r.locked;
 let pick=locked?`<label>验证面形<select name="label">${[r.ref,locked].map(v=>`<option ${p.label===v?'selected':''}>${esc(v)}</option>`).join('')}</select></label>`:
 `<label>组别<select id="role" name="role"><option>参考</option><option ${p.role==='候选'?'selected':''}>候选</option></select></label>${field('实际面形标识','label',p.label||r.ref,p.role==='参考'?'readonly':'')}`;
 show('审阅下一组安排',form('plan',`<div class="advice">${esc(p.why)}<br>${p.title==="等待手动安排"?"自行填写":"建议 · "+esc(p.label)+" × "+p.count+" 发"}</div>${pick}${field('计划发次（剩余 '+s.left+' 发）','count',p.count,'min="1" max="'+s.left+'"','number')}
 <label>关联面形 TXT（可选，仅保存首行 52 个整数）<input name="file" type="file" accept=".txt"></label>${note('选择理由或调整说明（可选）')}<p>确认后只创建测量记录。平台不会发送配置或控制硬件。</p>`,'确认安排'))
}
const connections=[];
function modelConfig(){
 if(provider==='deepseek')return state.info.deepseek;
 if(provider==='codex')return {model:'Codex · ChatGPT'};
 if(provider==='local')return null;
 if(provider==='llm')return state.info;
 return connections[Number(provider)]
}
function modelSettings(){
 if(state.info.localOnly)return show('本地规划模式','<p>本地规划、审批、测量、统计、优化和报告功能可用。</p><p>如需 DeepSeek 对话，在 Mac 上双击 AgentLab 文件夹中的 StartDeepSeek.command，按提示输入密钥，看到“DeepSeek 已连接”后，保留终端窗口。</p><p>已启动联网版？<a href="http://127.0.0.1:8771/" target="_blank" rel="noopener noreferrer">打开 AgentLab 联网版</a></p>');
 const ready=!!(state.info.model&&state.info.endpoint);
 show('模型与数据权限',`<p>当前 · ${esc(modelConfig()?.model||'本地统计')}。可在同一页面添加多个服务，切换后独立复核同一轮。手动添加的密钥仅在当前页面内存中保留。</p>
 ${state.info.deepseek?`<div class="advice"><h3>DeepSeek · Flash</h3><p>由本机服务临时连接。发送问题及同场最近 4 轮 DeepSeek 对话。勾选摘要后，发送前请核对内容。</p>${btn('deepseek',provider==='deepseek'?'正在使用':'使用 DeepSeek',provider==='deepseek'?'primary':'')} ${btn('dsTest','测试连接')}</div>`:''}
 <div class="advice"><h3>Codex · ChatGPT</h3><p>${esc(state.info.codex)}。使用本机已登录的 ChatGPT 账号，需联网，会使用账号额度。发送当前问题、最近 4 轮 Codex 对话和可选摘要。</p><div class="flex">${btn('codex','使用 Codex',provider==='codex'?'primary':'')}${btn('probe','测试连接')}</div><p id="probeMsg"></p></div>
 <div class="flex">${btn('local','本地统计',provider==='local'?'primary':'')}${ready?btn('llm',esc(state.info.model),provider==='llm'?'primary':''):''}</div>
 ${connections.map((c,i)=>`<div class="between modelrow"><span>${esc(c.model)}<br><small>${esc(c.endpoint)}</small></span><div class="flex">${btn('choose:'+i,provider===String(i)?'当前':'切换')}${btn('remove:'+i,'移除','plain')}</div></div>`).join('')}
 <form id="connect" autocomplete="off"><h3>添加模型</h3>
 <label>接口协议<select name="protocol" id="protocol"><option value="chat">OpenAI 兼容 · Chat Completions</option><option value="responses">OpenAI · Responses</option><option value="messages">Anthropic · Messages</option></select></label>
 ${field('完整请求地址','endpoint','','placeholder="https://…/v1/chat/completions"','url')}
 ${field('模型名称','model','','placeholder="输入服务商提供的模型 ID" maxlength="180"')}
 <label>API 密钥（本机免密服务可留空）<input name="key" type="password" autocomplete="new-password"></label>
 <p>仅使用受信任的服务。支持 HTTPS 或本机 HTTP。保存不发请求，每次发送前可预览本场摘要，无写入实验或控制设备的权限。</p>
 <div class="actions">${btn('close','关闭')}<button class="primary">添加并切换</button></div></form>`,true)
}
function reviews(){
 const finished=gs.filter(g=>r.archive||g.closed);
 return `<section class="panel pad"><div class="between"><h2>逐轮改进意见</h2><small>每个测量组为一轮</small></div>
 <p>统计小结随记录更新。可选择不同模型复核，人工审阅后保存到本轮报告。</p>
 ${[...finished].reverse().map(g=>`<article><div class="between"><h3>第 ${g.id} 轮 · ${esc(g.label)} ${tag(g)}</h3>
 ${btn('round:'+g.id,'单轮报告','plain','save')}</div><p>${esc(g.advice)}</p>
 ${g.review?`<div class="advice">${g.stale?'数据已更新，请复核':'实验员意见'}<p>${esc(g.review)}</p></div>`:''}
 <div class="flex">${btn('inspect:'+g.id,provider==='local'?'本地复盘':'模型复核','','bot')}${btn('edit:'+g.id,'审阅意见')}${btn('detail:'+g.id,'原始数据','plain')}</div></article>`).join('')||'<div class="empty">完成第一组测量后生成复盘。</div>'}</section>`
}
function editReview(i,msg){
 const g=gs.find(g=>g.id===i);
 const value=(g.review||'')+(msg?'\n'+msg.role+'\n'+msg.text:'');
 show('第 '+i+' 轮 · 审阅改进意见',form('review','<p>'+esc(g.advice)+'</p><input type="hidden" name="group" value="'+i+'"><label>人工判断（模型内容需核实，最多 5000 字）<textarea name="text" maxlength="5000" rows="8">'+esc(value.trim())+'</textarea></label>','保存至本轮报告'),true)
}

function download(name,text,type='text/plain'){
 const a=document.createElement('a');a.download=name;a.href=URL.createObjectURL(new Blob([text],{type:type+';charset=utf-8'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)
}
modal.addEventListener('close',()=>{if(!modal.open)modal.innerHTML=''});
window.addEventListener('beforeunload',e=>{
 if(($('#conclusion')&&$('#conclusion').value!==r.conclusion)||$('#take [name=value]')?.value||busy){e.preventDefault();e.returnValue=''}
});
function csvExport(){
 let rows=[['组号','面形','类型','发次','时间(东八区)','初录质子总数(个)','复核后质子总数(个)','有效发数','组均值','样本标准差','作废原因','备注']];
 for(const g of gs){
  let shots=r.archive?g.raw.map((value,i)=>({id:i+1,value})):g.shots;
  if(!shots.length)shots=[{note:g.n?'仅汇总':'无发次'}];
  for(const t of shots)rows.push([g.id,g.label,g.role,t.id,t.time,t.value,t.corrected??t.value,g.n,g.avg,g.sd,t.void,t.note])
 }
 const cell=x=>{let v=String(x??'');if(typeof x==='string'&&/^\s*[=+@-]/.test(v))v="'"+v;return '"'+v.replaceAll('"','""')+'"'};
 download('DM-'+state.id+'.csv','\ufeff'+rows.map(row=>row.map(cell).join(',')).join('\r\n'),'text/csv')
}
function scrollChat(){
 const chat=$('#chatHistory');if(!chat)return;
 if(!messages.length){chat.scrollTop=0;return}
 const last=chat.querySelector('.msg:last-of-type');
 chat.scrollTop=last&&!asking&&last.clientHeight>chat.clientHeight?chat.scrollTop+last.getBoundingClientRect().top-chat.getBoundingClientRect().top:chat.scrollHeight
}
function refreshChat(){
 const old=$('aside');if(!old)return;
 draft=$('#question')?.value??draft;old.outerHTML=agentAside();scrollChat()
}
function assistantFailure(q,via,withSummary,error,snapshot){
 const cached=Object.hasOwn(snapshot.quick||{},q.trim())?snapshot.quick[q.trim()]:null;
 messages.push({role:'请求未完成',text:error.message,failed:q,via,withSummary,cached:Boolean(cached)});
 if(cached)messages.push({role:'本地统计 · 已加载场次 '+snapshot.id+' / v'+snapshot.rev,text:cached});
}
async function ask(q,approved,withSummary=false){
 if(!q.trim())return;if(asking){toast('前一条问题正在处理中');return}
 if(pane!=='chat'){pane='chat';refreshChat()}
 const snapshot=state,runId=state.id,version=state.rev,via=provider,model=modelConfig();
 if(!['codex','local'].includes(provider)&&!approved&&(via!=='deepseek'||attachData||withSummary)){
  let data;
  try{data=await request('preview',{q})}
  catch(e){if(state===snapshot){messages.push({role:'我',text:q,via});assistantFailure(q,via,true,e,snapshot);refreshChat()}return}
  if(state.id!==runId||state.rev!==version||provider!==via)return;
  show('确认发送给模型',`<p>模型 · ${esc(modelConfig().model)}<br>目标 · ${esc(modelConfig().endpoint)}。发送下列摘要和助手行为说明${via==='deepseek'?'，附带最近 4 轮本场 DeepSeek 对话':''}，不含原始面形向量。</p><pre id="payload">${esc(data.text)}</pre><div class="actions">${btn('close','取消')}${btn('sendmodel','确认发送','primary')}</div>`,true);return
 }
 const history=messages.filter(m=>m.via===via&&m.done).slice(-8).map(m=>({role:m.role==='我'?'user':'assistant',content:m.text}));
 const thread=messages,include=via==='deepseek'?Boolean(approved):attachData;
 asking=true;const turn=messages.length;messages.push({role:'我',text:q,via});draft='';if($('#question'))$('#question').value='';refreshChat();
 try{
  if(via==='codex'&&include&&!Object.hasOwn(snapshot.quick||{},q.trim())&&/对比|漂移|下一步|预算|第\s*\d+\s*组|最稳|最好|最高|数据质量|总结本场报告/.test(q)){
    const local=await request('ask',{q});
    if(thread!==messages||state.rev!==version)return;
    messages.push({role:'本地统计 · 场次 '+runId+' / v'+version,text:local.text,group:Number(q.match(/复盘第 (\d+) 组/)?.[1])||null});
    refreshChat()
  }
  const {text,trace}=via==='deepseek'?await request('deepseek',{q,history,include,approved}):via==='codex'?await request('codex',{q,history,include}):await request(approved?'model':'ask',{q,approved,connection:approved&&via!=='llm'?model:undefined});
  if(via==='codex')connection=true;
  if(via==='deepseek'&&state.info.deepseek)state.info.deepseek.verified=true;
  if(messages===thread&&messages[turn])messages[turn].done=true;
  if(messages===thread)messages.push({via,done:true,trace,role:(via==='deepseek'?'DeepSeek · Flash':via==='codex'?'Codex · ChatGPT':approved?model.model+' 草稿':'本地统计')+' · 场次 '+runId+' / v'+version,text,group:Number(q.match(/复盘第 (\d+) 组/)?.[1])||null})
 }catch(e){if(via==='deepseek'&&state.info.deepseek)state.info.deepseek.verified=false;if(via==='codex'){connection=false;if(messages===thread&&provider==='codex')provider='local'}if(messages===thread)assistantFailure(q,via,include,e,snapshot)}
 finally{asking=false;refreshChat();if(innerWidth<1040)$('aside').scrollIntoView({behavior:'smooth'})}
}
async function click(action,el){
 const [cmd,arg]=action.split(':'),i=Number(arg);
 if(busy){toast('正在保存，稍后再试。');return}
 if(['plan','skip','void','correct','edit','adopt','lock','toreview','closegroup'].includes(cmd)&&!discard())return;
 switch(cmd){
 case 'pane':pane=arg;refreshChat();break;
 case 'agent':await agentAction(arg);break;
 case 'toreview':modal.close();page='review';render();window.scrollTo(0,0);break;
 case 'page': if(!discard())return;page=arg;render();window.scrollTo(0,0);break;
 case 'new':case 'newplan':if(discard())newRun(cmd==='newplan');break;
 case 'import':if(discard())show('导入历史快照',form('import',field('快照名称','name','实验数据快照')+'<label>原程序的 lhs_data.csv<input required name="csv" type="file" accept=".csv"></label><p>每次导入单独成场。多发明细和整行均相同的重复行会标注并排除，原文件保持不变。此格式不自动识别参考面形。</p>','导入快照'));break;
 case 'close':modal.close();break;
 case 'reconnect':if(await health()){if(!state)location.reload();else toast('本机服务已恢复，请核对记录。')}break;
 case 'refresh':if(discard())apply(await request('state'));break;
 case 'detail':details(i);break;
 case 'plot':if(!discard())return;mode=arg;selected=null;render();break;
 case 'model':modelSettings();break;
 case 'resetChat':if(!asking){messages=[];refreshChat()}else toast('请等待当前回复完成');break;
 case 'agentTest':show('Agent 自检','<p>使用虚构的 3 发数据，请 DeepSeek 自主选择分析工具并提交方案。每次自检使用 2 至 3 次模型请求，不发送本场记录。</p><div class="actions">'+btn('close','取消')+btn('runTest','开始自检','primary')+'</div>');break;
 case 'runTest':{
  el.disabled=true;el.textContent='正在验证工具调用…';
  try{const v=await request('agent_probe');if(el.isConnected)show('Agent 自检','<p>'+esc(v.text)+'</p>');else toast(v.text)}
  catch(e){if(el.isConnected)show('Agent 自检','<p>'+esc(e.message)+'</p>');else toast(e.message)}
  break}
 case 'dsTest':{
   if(asking)return toast('请等待本轮回复');
   el.disabled=true;el.textContent='验证中…';
   try{
    const result=await request('deepseek_probe');
    if(state.info.deepseek)state.info.deepseek.verified=true;
    toast(result.text+' · '+result.trace)
   }catch(err){
    if(state.info.deepseek)state.info.deepseek.verified=false;
    show('DeepSeek 连接失败','<p>'+esc(err.message)+'</p><p>请核对网络和 API 余额。更换密钥时请关闭联网版终端，再打开 StartDeepSeek.command。</p>')
   }finally{el.disabled=false;el.textContent='测试连接';refreshChat()}
   break}
 case 'probe':{
   if(!$('#probeMsg'))modelSettings();let output=$('#probeMsg');const test=modal.querySelector('[data-do="probe"]');test.disabled=true;output.textContent='正在用随机编号测试两轮对话，不会发送实验数据…';
   try{const res=await request('ping');connection=true;provider='codex';output.textContent=res.text+' 〔'+res.trace+'〕'}catch(err){connection=false;output.textContent=err.message}finally{test.disabled=false;refreshChat()}break}
 case 'lab':await labAction(arg,el);break;
 case 'choose':provider=arg;modal.close();refreshChat();break;
 case 'remove':provider='local';connections.splice(i,1);modelSettings();refreshChat();break;
 case 'inspect':await ask('复盘第 '+i+' 组，列出发现、证据、局限和下一轮改进意见。',undefined,true);break;
 case 'round':download('DM-'+state.id+'-round-'+i+'.md',(await request('round',{group:i})).text,'text/markdown');break;
 case 'edit':editReview(i);break;
 case 'adopt':editReview(messages[i].group,messages[i]);break;
 case 'deepseek':case 'codex':case 'local':case 'llm':pane='chat';if(cmd==='deepseek'&&provider!=='deepseek')attachData=false;provider=cmd;modal.close();refreshChat();break;
 case 'plan':plan();break;
 case 'lock':{
  const labs=[...new Set(gs.filter(g=>g.role==='候选'&&g.n).map(g=>g.label))];
  show('锁定独立验证',form('lock','<p>本场将只保留参考与一个候选的测量入口。之前的探索记录不参与验证，锁定后本场不能改选。</p><label>候选面形<select name="label">'+labs.map(l=>'<option>'+esc(l)+'</option>').join('')+'</select></label>'+note(),'锁定并进入验证'));break}
 case 'correct':{
  const entry=gs.flatMap(g=>g.shots||[]).find(t=>t.id===i);
  show('更正第 '+i+' 发录入',form('correct','<p>只用于更正键入错误。保留初录值和更正记录，预算不变。</p><input type="hidden" name="shot" value="'+i+'">'+field('核对后的质子数（个）','value',entry.corrected??entry.value,'step="any" min="0"','number')+note('请填写更正依据',true),'确认更正'));break}
 case 'skip':case 'void':case 'closegroup':{
  const name={skip:'跳过建议',void:'作废第 '+i+' 发',closegroup:'提前结束本组'}[cmd];
  show(name,form(cmd==='closegroup'?'close':cmd,(cmd==='void'?'<p>保留原始值和预算消耗，统计中排除本发。</p>':'')+'<input type="hidden" name="shot" value="'+(i||0)+'">'+note('请说明原因',true),'确认'));break}
 case 'fallback':provider='local';await ask(messages[i].failed);break;
 case 'retry':if(state.info.localOnly||messages[i].via==='deepseek'&&!state.info.deepseek){provider='local'}else if(['deepseek','codex'].includes(messages[i].via))provider=messages[i].via;await ask(messages[i].failed,undefined,messages[i].withSummary);break;
 case 'ask':await ask(el.textContent,undefined,true);break;
 case 'askdetail':modal.close();await ask('分析第 '+i+' 组的表现',undefined,true);break;
 case 'draft':await ask('请总结本场报告，说明数据质量、当前结果、验证限制及下一步安排。',undefined,true);break;
 case 'cite':$('#conclusion').value+=($('#conclusion').value?'\n':'')+messages[i].text;toast('已插入草稿，审阅后请保存');break;
 case 'copy':{
  const text=(await request('preview',{q:$('#question').value.trim()||'请根据实验摘要分析当前结果与下一步计划。'})).text;
  try{await navigator.clipboard.writeText(text);toast('已复制本场摘要和问题，可粘贴到你的对话中')}
  catch{show('复制上下文','<textarea rows="12">'+esc(text)+'</textarea>');$('dialog textarea').select()}break}
 case 'sendmodel':{const payload=$('#payload').textContent;modal.close();await ask(JSON.parse(payload).问题,payload);break}
 case 'export':download('DM-'+state.id+'.json',(await request('export')).text,'application/json');break;
 case 'csv':csvExport();break;
 case 'md':if(discard())download('DM-Report-'+state.id+'.md',(await request('report')).text,'text/markdown');break;
 case 'print':if(discard()){await loadReport();window.print()}break
 }
}
function discard(){
 if($('#conclusion')&&$('#conclusion').value!==r.conclusion)return confirm('结论尚未保存。确定放弃本次修改，使用已保存的版本？')
 return !$('#take')||!$('#take [name=value]').value||confirm('本发尚未提交，放弃输入？')
}
async function submit(f){
 const d=Object.fromEntries(new FormData(f));
 if(f.id==='calc'){const res=await request('engine',{op:'stats',values:d.vals.trim().split(/[，,\s]+/)});return show('多发统计','<p>'+esc(res.text)+'</p>')}
 if(f.id==='connect'){
  const url=new URL(d.endpoint);
  if(url.username||url.password||url.search||url.hash||!(url.protocol==='https:'||url.protocol==='http:'&&['localhost','127.0.0.1','[::1]'].includes(url.hostname)))throw Error('请使用无查询参数的 HTTPS 服务或本机 HTTP 地址');
  if(!d.model.trim())throw Error('请填写模型名');
  connections.push(d);provider=String(connections.length-1);modal.close();modal.innerHTML='';refreshChat();toast('已切换，尚未发送任何实验数据');return
 }
 if(f.id==='review'){d.group=Number(d.group);return mutate('review',d,'本轮意见已保存')}
 if(f.id==='benchplan'){const g=Number(d.index);delete d.index;d.vector=bench.items[g];await mutate('plan',d,'已关联面形并确认计划');page='home';render();return}
 if(['new','configure','decision'].includes(f.id)){
   if(f.id!=='decision')d.auto=d.auto==='on';
   else{
     if(d.file?.size)d.vector=(await d.file.text()).split(/\r?\n/)[0].trim().split(/\s+/);
     delete d.file;d.checked=d.checked==='on'
   }
   await mutate(f.id,d,f.id==='decision'?'已记录审批结果':'已按目标生成计划');
   pane='decision';page='home';render();window.scrollTo(0,0);return
 }
 if(f.id==='import'){const text=await d.csv.text();return mutate('import',{name:d.name,csv:text},'独立快照已载入')}
 if(f.id==='plan'){
   if(d.file.size){d.vector=(await d.file.text()).split(/\r?\n/)[0].trim().split(/\s+/)}
   delete d.file;if(r.locked)d.role='验证';
   return mutate('plan',d,'已确认计划，请现场核对实际面形')
 }
 if(f.id==='take'){
   const current=active.id;
   await mutate('shot',{value:d.value,label:active.label,confirmed:d.confirm==='on',group:current,note:d.note},'已记录本发');
   if(!active&&gs.at(-1)?.id===current){pane='decision';refreshChat();show('第 '+current+' 轮已完成','<p>'+esc(gs.at(-1).advice)+'</p><div class="actions">'+btn('round:'+current,'下载本轮报告')+btn('toreview','逐轮复盘')+btn('close','查看下一步建议','primary')+'</div>')}
   if(active&&active.id===current){$('#take [name=confirm]').checked=true;$('#take [name=value]').focus()}return
 }
 if(f.id==='conclude')return mutate('conclusion',d,'结论已保存');
 if(f.id==='ask')return ask($('#question').value);
 if(['void','correct'].includes(f.id))d.shot=Number(d.shot);
 return mutate(f.id,d,f.id==='skip'?'已记录跳过原因，仍可自行安排':'已记录')
}
document.addEventListener('click',e=>{const el=e.target.closest('[data-do]');if(el)click(el.dataset.do,el).catch(e=>toast(e.message))});
document.addEventListener('submit',e=>{e.preventDefault();submit(e.target).catch(err=>{if(modal.open){let dom=modal.querySelector('.err');if(!dom){dom=document.createElement('p');dom.className='err';modal.append(dom)}dom.textContent=err.message;dom.scrollIntoView()}else toast(err.message)})});
document.addEventListener('change',async e=>{
 const t=e.target;
 if(t.id==='attach'){attachData=t.checked;if(!attachData)messages.forEach(m=>{if(m.via===provider)m.done=false});refreshChat()}
 if(t.id==='protocol')$('#connect [name=endpoint]').placeholder='https://…/v1/'+({chat:'chat/completions',responses:'responses',messages:'messages'}[t.value]);
 if(t.id==='switch'&&busy){t.value=state.id;return}
 if(t.id==='switch'){if(!discard()){t.value=state.id;return}try{apply(await request('state',{id:Number(t.value)}))}catch(e){toast(e.message)}}
 if(t.id==='sort'){sort=t.value;render()}
 if(t.id==='role'){let x=$('#plan [name=label]');x.readOnly=t.value==='参考';x.value=x.readOnly?r.ref:r.candidate}
});
document.addEventListener('mouseover',e=>{const el=e.target.closest('[data-hint]');if(el){selected=+el.dataset.hint;$('#hint').innerHTML=hint(gs.find(g=>g.id===selected))}});
document.addEventListener('keydown',e=>{if(e.target.id==='question'&&e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();ask(e.target.value).catch(err=>toast(err.message))}});
setInterval(()=>{if(!document.hidden)health()},15000);
window.addEventListener('focus',()=>health());
request('state',{id:Number(localStorage.getItem('agentlab-last'))||null}).catch(()=>request('state')).then(apply).catch(e=>$('#app').textContent='加载失败，请检查本机服务。'+e.message);
