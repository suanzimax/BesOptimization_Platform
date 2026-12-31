'use strict';
let pane='decision',watchBusy=false;
const statusLabel={pending:'待审批',finished:'已结束',rejected:'已拒绝',modified:'修改后批准',approved:'已批准',superseded:'已替换',manual:'手动安排',archive:'历史复盘'};
function preferences(cfg={}){
 return `<label>科学目标<textarea name="goal" rows="2" maxlength="360" required>${esc(cfg.goal||'提高四极透镜后每发质子总数，并用同期参考验证可重复性')}</textarea></label>
 <div class="pair"><label>候选排序<select name="priority"><option>稳定性</option><option ${cfg.priority==='均值'?'selected':''}>均值</option></select></label>
 ${field('每组默认发数','batch',cfg.batch||3,'min="1" max="30"','number')}</div>
 ${field('验证预留比例（%）','reserve',cfg.reserve||35,'min="1" max="80"','number')}
 <small>本地规划按排序偏好和预算运行。稳定性优先时，从均值前五名中选择 CV 较低者。预留比例可调整。</small>
 ${state.info.deepseek?`<label class="tick"><input type="checkbox" name="auto" ${cfg.goal&&state.info.auto?'checked':''}>本场启用 DeepSeek 自动规划</label>
 <small>创建任务、重新规划、整轮结束、数据修订和锁定候选时，每次最多 3 次模型请求。发送目标、面形标识、统计摘要、选项和所选工具结果，不含面形向量、逐发数据或实验员备注。授权仅本次服务有效。</small>`:'<p>本场使用本地规划。可通过联网版启用 DeepSeek 自动复核。</p>'}`
}
function stage(){
 if(r.archive)return '历史复盘';
 if(!s.left)return '已完成';
 if(r.locked)return '独立验证';
 if(!gs.some(g=>g.closed&&g.role==='参考'&&g.n))return '建立参考';
 if(r.agent.current?.options[0]?.kind==='lock')return '准备验证';
 return '候选对照'
}
function mission(){
 const cfg=r.agent.settings;
 const reserve=r.locked?0:Math.min(s.left,Math.max(2,Math.round(r.budget*cfg.reserve/100)));
 const phases=['建立参考','候选对照','准备验证','独立验证','已完成'];
 const index=phases.indexOf(stage());
 return `<section class="panel mission">
 <div class="between"><div class="missionLabel">${ic('wave')} ${r.archive?'历史证据':'实验目标'}<span class="pill">${stage()}</span></div>${r.archive?btn('newplan','用此候选新建任务','link','arr'):!active?btn('agent:goal','调整目标','plain','gear'):btn('page:agent','任务详情','plain')}</div>
 <h2>${r.archive?esc(r.agent.current.title)+'，与当日参考交替测量':esc(cfg.goal)}</h2>
 ${r.archive?`<p>${esc(r.agent.current.reference)} 摘要仅供制定新实验计划。</p>`:`<div class="phaseStrip">${phases.map((v,i)=>`<span class="${i===index?'here':i<index?'past':''}">${v}</span>`).join('')}</div>
 <div class="meter" aria-label="预算分配"><b style="width:${100*s.used/r.budget}%"></b><em style="width:${100*reserve/r.budget}%"></em></div><div class="allocation"><span>已用 <b>${s.used}</b> 发</span><span>剩余 <b>${s.left}</b> 发</span><span>${r.locked?'验证中':'其中预留 '+reserve+' 发'}</span><span>共 ${r.budget} 发</span></div>`}
 </section>`
}
function actionButtons(c){
 if(c.status==='archive')return btn('newplan','新建复测任务','primary','plus');
 if(c.status==='finished')return btn('page:report','查看整场报告','primary','file');
 if(c.status!=='pending')return btn('agent:replan','重新规划','primary')+btn('plan','自行安排');
 return btn('agent:accept',c.options[c.selected].kind==='lock'?'审阅锁定':'审阅并批准','primary','check')+btn('agent:edit','修改')+btn('agent:reject','拒绝','plain')
}
function decisionPane(){
 if(active)return `<div class="decisionCard"><small>等待测量 · 第 ${active.id} 轮</small><h3>${esc(active.label)} · ${active.shots.length} / ${active.target} 发</h3><p>保存最后一发或提前结束后，将自动复盘并提出下一步建议。</p>${page!=='home'?btn('page:home','继续录入','primary'):''}</div>`;
 const c=r.agent.current,o=c.options[c.selected];
 const phase={pending:'DeepSeek 复核中，当前可按本地建议审阅。',failed:'模型复核失败，以下为本地建议。',interrupted:'自动复核已中断，请在调整目标中重新授权。'}[c.model];
 return `<div class="between decisionMeta"><span class="pill">${statusLabel[c.status]}</span><small>${esc(c.source)}</small></div>
 ${phase?`<p class="notice">${phase}</p>`:''}
 <div class="decisionCard"><small>${c.round?'第 '+c.round+' 轮后':'起始计划'} · ${esc(c.trigger)}</small>
 <h3>${esc(c.title)}</h3>
 ${o?.count?`<div class="cost"><strong>${esc(o.label)}</strong><span>${o.role} · ${o.count} 发</span></div>`:''}
 <p>${esc(c.why)}</p>
 ${c.opinion?`<p><b>DeepSeek 建议 · 需核实</b><br>${esc(c.opinion)}</p>`:''}
 ${c.status==='rejected'?`<p>拒绝原因 · ${esc(c.decision?.note||'已跳过')}</p>`:''}
 <div class="flex">${actionButtons(c)}</div></div>
 <div class="evidence"><h3>依据与局限</h3><p>${esc(c.reference)}</p><p>${esc(c.quality)}</p>
 ${c.options.length>1?`<details><summary>其他选择 · ${c.options.length-1}</summary>${c.options.filter(v=>v!==o).map(x=>`<p><b>${esc(x.title)}</b><br>${esc(x.reason)}</p>`).join('')}</details>`:''}
 ${c.review&&!r.archive?`<details open><summary>最近一轮复盘</summary><p>${esc(c.review)}</p></details>`:''}</div>`
}
function steps(c){
 if(!c)return '';
 return `<div class="agentSteps">${c.trace.map(x=>`<details><summary><span>${ic('check',13)}</span><div>${esc(x.name)}<small>${esc(x.origin)} · ${x.ms} ms</small></div></summary><p>${esc(x.text)}</p></details>`).join('')}</div>`
}
function agentAside(){
 const c=r.agent.current||r.agent.history.at(-1);
 const tabs=`<div class="agentTabs">${[['decision','决策'],['steps','任务'],['chat','对话']].map(([key,name])=>btn('pane:'+key,name+(key==='decision'&&r.agent.current?.status==='pending'?' <i></i>':''),pane===key?'selected':'')).join('')}</div>`;
 if(pane==='chat')return chatBody().replace('<aside class="panel">','<aside class="panel">'+tabs);
 return `<aside class="panel">${tabs}<div class="agentTitle between"><h2>${ic('bot',19)} 实验 Agent</h2><small>${state.info.auto?'DeepSeek 参与':'本地规划'}</small></div>
 <div class="agentScroll">${pane==='decision'?decisionPane():`<div class="between"><h3>${active?'上次规划':'最近一次规划'}</h3><small>${esc(time(c?.time))}</small></div>${steps(c)}<p>${active?'等待本轮结束':c?.model==='pending'?'模型正在选择工具…':'本次分析完成'}</p>`}</div>
 <div class="agentFoot">${btn('page:agent','查看任务与历史','link','list')}${btn('pane:chat','提问','plain','chat')}</div></aside>`
}
function agentView(){
 const a=r.agent,c=a.current||a.history.at(-1);
 return mission()+`<section class="panel pad"><div class="between"><h2>工作流记录</h2>${!r.archive&&!active&&s.left?btn('agent:replan','重新规划') :''}</div>
 <p>${esc(c?.trigger)} · ${esc(time(c?.time))} · ${esc(c?.source)}。展开步骤查看计算依据。</p>
 ${steps(c)}</section>
 ${c?.top.length?`<section class="panel pad"><h2>候选证据</h2><p>同一面形合并有效发次。锁定后的验证组不参与排名。</p><div class="scroll"><table><thead><tr><th>面形</th><th>有效发数</th><th>均值（万）</th><th>CV</th><th>来源组号</th></tr></thead><tbody>${c.top.map(x=>`<tr><td>${esc(x.label)}</td><td>${x.n}</td><td>${wan(x.avg)}</td><td>${pct(x.cv)}</td><td>${x.rounds.join('、')}</td></tr>`).join('')}</tbody></table></div></section>`:''}
 <section class="panel pad"><h2>本场决策记忆</h2>${[...a.history,a.current].filter(Boolean).reverse().map(x=>`<article><div class="between"><small>${esc(time(x.time))} · ${esc(x.trigger)}</small><span class="pill">${statusLabel[x.status]}</span></div><h3>${esc(x.title)}</h3><p>${esc(x.why)}</p>
 ${x.decision?`<p>审阅人 · ${esc(x.decision.operator)}　${esc(x.decision.actual.label)} ${x.decision.actual.count?x.decision.actual.count+' 发':''}　${esc(x.decision.note)}</p>`:''}
 <details><summary>当时的任务与证据</summary><p>${esc(x.goal)}</p>${x.opinion?`<p>${esc(x.opinion)}</p>`:''}${steps(x)}</details></article>`).join('')}</section>`
}
async function agentAction(op){
 if(op!=='download'&&!discard())return;
 if(op==='goal')return show('调整目标与预算',form('configure',field('调整后总预算（已用 '+s.used+' 发）','budget',r.budget,'min="'+Math.max(1,s.used)+'" max="10000"','number')+preferences(r.agent.settings),'保存并重新规划'),true);
 if(op==='replan')return mutate('replan',{},'已生成新建议');
 const c=r.agent.current,o=c.options[c.selected],reject=op==='reject',edit=op==='edit',lock=o.kind==='lock';
 let content=`<input type="hidden" name="proposal" value="${c.id}"><input type="hidden" name="mode" value="${op}"><div class="advice"><b>${esc(c.title)} ${o.count?'· '+o.count+' 发':''}</b><p>${esc(c.why)}</p></div>`;
 if(op==='download'){
  const result=await request('engine',{op:'txt',vector:o.vector});
  return download('AgentLab-'+o.label+'.txt',result.text)
 }
 if(!reject&&!lock){
  if(o.vector){
   content+='<p>生成的候选 · 请逐项核对 52 维参数。</p><pre>'+esc(o.vector.join('  '))+'</pre>'+btn('agent:download','下载候选 TXT','','save')+'<label class="tick"><input type="checkbox" name="checked" required>已核对候选与本场参考</label>'
  }else content+='<label>关联实际面形 TXT（可选，首行 52 个整数）<input name="file" type="file" accept=".txt"></label><small>先关联参考和候选，模型才能调用 BO 生成新候选。</small>'
 }
 if(edit){
  let labels=lock?gs.filter(g=>g.role==='候选'&&g.n).map(g=>g.label):r.locked?[r.ref,r.locked]:null;
  content+=labels?`<label>面形<select name="label">${[...new Set(labels)].map(v=>`<option ${v===o.label?'selected':''}>${esc(v)}</option>`).join('')}</select></label>`:field('面形标识（参考为 '+esc(r.ref)+'）','label',o.label,o.vector?'readonly':'');
  if(!lock)content+=field('发次数（剩余 '+s.left+' 发）','count',o.count,'min="1" max="'+s.left+'"','number')
 }
 content+=note(reject?'请记录拒绝原因':edit?'请填写修改原因':'审阅备注（可选）',edit||reject);
 if(!reject)content+=lock?'<p class="err">锁定后不能改选。下一组仍需单独审批。</p>':'<p>批准后仅创建测量记录。请现场核对实际面形，平台不下发设备指令。</p>';
 show(reject?'拒绝方案':edit?'修改并审阅':'审阅方案',form('decision',content,reject?'确认拒绝':lock?'确认锁定':'确认安排'))
}
async function watchAgent(){
 const snapshot=state;
 if(!snapshot||watchBusy||document.hidden||modal.open||busy||snapshot.run.agent.current?.model!=='pending')return;
 watchBusy=true;
 try{
  const updated=await request('state');
  if(snapshot!==state||busy||modal.open||updated.rev===snapshot.rev)return;
  if($('#conclusion')&&$('#conclusion').value!==r.conclusion)return;
  if(updated.run.agent.current?.previousId===snapshot.run.agent.current.id&&['ok','failed'].includes(updated.run.agent.current?.model)){
    apply(updated);toast(updated.run.agent.current.model==='ok'?'DeepSeek 复核已完成':'模型复核未完成，保留本地建议')
  }
 }catch{}finally{watchBusy=false}
}
setInterval(watchAgent,3000);
