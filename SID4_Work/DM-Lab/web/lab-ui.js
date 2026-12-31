'use strict';
let bench, logItems=[];
function resetBench(){bench={items:[],index:0,base:null,text:''}}
function logsView(){
 return `<section class="panel pad"><div class="between"><h2>服务请求</h2><div class="flex">${btn('lab:refreshLogs','刷新')}${btn('lab:saveLogs','导出筛选结果','','save')}</div></div>
 <p>最近 500 条 · 全部场次。隐藏提问、回复、密钥与测量值。</p>
 <div class="flex"><input id="traceFilter" aria-label="日志搜索" placeholder="查请求编号或功能"><select id="level" aria-label="日志级别"><option value="">全部</option><option>ERROR</option><option>INFO</option></select></div>
 <div id="logs" class="scroll"></div></section>`
}
const reasons={network:'网络',timeout:'超时',quota:'额度',permission:'权限',input:'输入',auth:'登录',model:'模型',stale:'版本冲突',internal:'运行异常',version:'版本'};
function filtered(){
 const f=$('#traceFilter').value.trim().toLowerCase(),level=$('#level').value;
 return logItems.filter(x=>(!level||x.level===level)&&JSON.stringify(x).toLowerCase().includes(f))
}
function drawLogs(){
 $('#logs').innerHTML='<table><thead><tr><th>时间</th><th>场次 / 功能</th><th>状态</th><th>耗时</th><th>请求编号</th></tr></thead><tbody>'+filtered().map(x=>`<tr><td>${esc(time(x.time))}</td><td>#${esc(x.id||'–')} · ${esc(x.op||x.action)}</td><td class="${x.level==='ERROR'?'err':''}">${esc(reasons[x.reason]||x.reason||x.level)}<br><small>${esc(x.location||x.provider||'')}</small></td><td>${num(x.ms)} ms</td><td><code>${esc(x.trace)}</code></td></tr>`).join('')+'</tbody></table>'
}
async function loadLogs(){
 let v=await request('logs');if(!$('#logs'))return;
 logItems=v.items;$('#traceFilter').oninput=drawLogs;$('#level').onchange=drawLogs;drawLogs()
}
function toolsView(){
 const ref=gs.find(g=>g.role==='参考'&&g.vector);
 return `<section class="panel pad toolkit"><div class="between"><h2>面形准备</h2>${btn('lab:check','查看基准','link')}</div>
 <p>基准 · ${ref?esc(ref.label):'00102.txt（默认）'}　前 10 维 ±250 · 后 42 维冻结 · 绝对值 ≤ 17000</p>
 <div class="flex"><input id="surfaceFile" type="file" accept=".txt,.xlsx" aria-label="选择面形"><input id="sheetRow" type="number" value="2" min="1" title="Excel 行号" aria-label="Excel 行号">${btn('lab:read','读入 TXT / Excel')}</div>
 <div class="flex">数量 <input id="lhsCount" type="number" value="12" min="1" max="300" aria-label="数量">种子 <input id="seed" value="42" type="number" aria-label="种子">${btn('lab:lhs','生成 LHS')}</div></section>
 <section class="panel pad toolkit"><div class="between"><h2>优化与评估</h2>${btn('lab:csv','导出训练 CSV','link','save')}</div><p>仅用本场结束且关联面形的非验证组。目标为提高四极透镜后质子数均值。</p>
 <div class="flex"><select id="precision" aria-label="模式"><option>快速</option><option>精细</option></select>${btn('lab:gp','BO 推荐','primary')}${btn('lab:rf','随机森林')}${btn('lab:diagnose','留出评估')}</div>
 <div id="benchResult">${benchResult()}</div></section>
 <section class="panel pad toolkit"><h2>辅助工具</h2><div class="flex">${btn('lab:stats','多发统计')}${btn('lab:demo','Zernike 仿真')}${btn('lab:status','检查共享盘')}</div><p>只在本机生成预览文件。设备加载与发送沿用原程序。</p></section>`
}
function benchResult(){
 const z=bench.items[bench.index],b=bench.base;if(!z)return '';
 const ok=z.every((v,i)=>Math.abs(v)<=17000&&Math.abs(v-b[i])<=(i<10?250:0));
 const ready=ok&&!r.archive&&!active&&!r.locked&&s.left;
 return `<div class="advice"><p>${esc(bench.text)}</p></div>
 <div class="flex"><select aria-label="选择面形" id="surfaceIndex">${bench.items.map((_,i)=>'<option value="'+i+'" '+(bench.index===i?'selected':'')+'>面形 '+(i+1)+' / '+bench.items.length+'</option>').join('')}</select>
 ${ok?btn('lab:txt','下载 TXT')+btn('lab:xlsx','全部 Excel'):''}${ready?btn('lab:bind','安排测量','primary'):''}</div>
 <div class="scroll profiles"><table><thead><tr><th>维度</th><th>基准值</th><th>当前值</th><th>变化量</th></tr></thead><tbody>${z.map((v,i)=>'<tr class="'+(Math.abs(v)>17000||Math.abs(v-b[i])>(i<10?250:0)?'err':'')+'"><td>a'+i+(i>=10?' · 固定':'')+'</td><td>'+b[i]+'</td><td>'+v+'</td><td>'+(v>b[i]?'+':'')+(v-b[i])+'</td></tr>').join('')}</tbody></table></div>`
}
document.addEventListener('change',e=>{if(e.target.id==='surfaceIndex'){bench.index=+e.target.value;$('#benchResult').innerHTML=benchResult()}});
async function labAction(op,el){
 if(op==='refreshLogs')return loadLogs();
 if(op==='saveLogs')return download('DM-events.jsonl',filtered().map(x=>JSON.stringify(x)).join('\n'));
 const vector=bench.items[bench.index],version=state;
 if(op==='bind'){
  const ref=vector.every((v,i)=>v===bench.base[i]);
  const same=gs.find(g=>g.vector&&g.vector.every((v,i)=>v===vector[i]));
  return show('确认测量安排',form('benchplan','<input type="hidden" name="index" value="'+bench.index+'"><input type="hidden" name="role" value="'+(ref?'参考':'候选')+'">'+field('面形标识', 'label',ref?r.ref:same?.label||'DM-'+(gs.length+1),ref||same?'readonly':'')+field('计划发次','count',Math.min(3,s.left),'min="1" max="'+s.left+'"','number')+note()+'<p>请人工核对面形与基准。这里只登记计划。</p>','确认安排'))
 }
 if(op==='stats')return show('多发统计',form('calc','<label>逐发质子数（空格、逗号或换行分隔）<textarea name="vals" required rows="4"></textarea></label>','计算'));
 const d={op,precise:$('#precision').value==='精细'};
 if(op==='lhs'){d.count=$('#lhsCount').value;d.seed=$('#seed').value}
 if(op==='txt')d.vector=vector;
 if(op==='xlsx')d.items=bench.items;
 if(op==='read'){
  const f=$('#surfaceFile').files[0];if(!f||f.size>5000000)throw Error('请选择 5 MB 以内的面形文件');
  if(f.name.toLowerCase().endsWith('.xlsx')){
    d.op='xls';d.row=$('#sheetRow').value;
    d.file=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=()=>reject(Error('读取失败'));reader.readAsDataURL(f)})
  }else {d.op='check';d.vector=(await f.text()).split(/\r?\n/)[0].trim().split(/\s+/)}
 }
 if(state!==version)return;
 let original=el.innerHTML;el.disabled=true;el.textContent='处理中…';
 try{
  const res=await request('engine',d);
  if(state!==version||page!=='tools')return;
  if(op==='txt'||op==='csv')return download(op==='csv'?'lhs_data.csv':'DM-'+state.id+'-'+(bench.index+1)+'.txt',res.text);
  if(op==='xlsx')return download('DM-surfaces.xlsx',Uint8Array.from(atob(res.file),x=>x.charCodeAt(0)),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
  if(!res.items)return show(original,'<p style="white-space:pre-wrap">'+esc(res.text)+'</p>');
  bench={...res,index:0};$('#benchResult').innerHTML=benchResult();
 }finally{el.disabled=false;el.innerHTML=original}
}
