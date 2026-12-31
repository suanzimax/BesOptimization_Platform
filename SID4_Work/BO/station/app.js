
"use strict";
const $=id=>document.getElementById(id), key=document.querySelector('meta[name=token]').content;
let s={},page="desk",pending="",aiError="",lastMap="",lastChat="",lastFrame="",inflight=false,linkURL="",timer,runStamp="";
const esc=v=>String(v??"").replace(/[&<>'"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"}[c]));
const fmt=n=>Number.isFinite(n)?Math.round(n).toLocaleString("zh-CN"):"—";
const set=(id,t)=>{if($(id).textContent!==t)$(id).textContent=t};
const html=(id,t)=>{if($(id)._last!==t){$(id).innerHTML=t;$(id)._last=t}};
const show=(id,v)=>$(id).hidden=!v;
function toast(t){set("toast",t);show("toast",true);clearTimeout(timer);timer=setTimeout(()=>show("toast",false),6500)}
async function api(path,body=null,blob=false){
 const opts={headers:{"X-Station":key}};
 if(body!==null){opts.method="POST";opts.headers["Content-Type"]="application/json";opts.body=JSON.stringify({tag:s.tag,job:s.job,...body})}
 const res=await fetch("/api/"+path,opts);
 if(!res.ok){let t;try{t=(await res.json()).error}catch{}throw Error(t||(res.status===403?"服务已重启，请刷新页面":"操作未完成，请检查日志"))}
 return blob?res.blob():res.json()
}
let refreshTimer, again=false, nextShot=null;
const front=new Map();
function observeUI(tag,name,ms){
 if(!tag)return;
 if(!front.has(tag))front.set(tag,{});
 const bucket=front.get(tag);
 const a=bucket[name]??=[];
 a.push(Math.round(ms*10)/10);if(a.length>100)a.shift()
}
function browserStats(){
 const result={};
 for(const [name,series] of Object.entries(front.get(s.tag)||{})){
  const sorted=series.slice().sort((a,b)=>a-b),n=sorted.length;
  result[name]={count:n,last:series.at(-1),median:(sorted[(n-1)>>1]+sorted[n>>1])/2,p95:n>=20?sorted[Math.ceil(n*.95)-1]:null}
 }
 return result
}
function elapsedText(ms){
 if(!Number.isFinite(ms))return "—";
 return ms>=1000?(ms/1000).toFixed(2)+" 秒":ms.toFixed(1)+" ms"
}
function latencyPanel(){
 const t={...s.timing,...browserStats()};
 const local=s.benchTime?.demo?.submit_to_state_ms, net=s.benchTime?.link?.publish_and_read_ms;
 set("benchTime",local?.on_finish&&net?`离线演练提交至接口返回的中位数从 ${elapsedText(local["1600"].median)} 降至 ${elapsedText(local.on_finish.median)}。Win7 已连接时，${net.count} 次测试文件传输与回读的中位数为 ${elapsedText(net.median)}，P95 为 ${elapsedText(net.p95)}。不含 Load 或 Apply。`:"尚无完整基准数据。");
 const rows=[["visible","提交至下一轮显示"],["next","服务端处理合计"],["record","保存实验结果"],["recommend","推荐计算及约束核对"],["txt","写入 TXT 与摘要校验"],["transfer","Win7 传输合计（含连接）"],["publish","其中上传及回读"],["recheck","已有文件复核"],["dispatch","握手与传输"],["device","实机任务合计"],["save","首次 Save"],["load","实机 Load"],["apply","Apply 指令及窗口检查"],["after","等待及两次当前值导出"],["verify","三份导出数值比对"],["replay","模拟器回放"],["state","本机状态请求"],["assistant","助手回复"]];
 const row=([key,title])=>{
  const m=t[key];
  return "<tr><td>"+title+"</td>"+(m?"<td>"+elapsedText(m.last)+"</td><td>"+elapsedText(m.median)+"</td><td>"+elapsedText(m.p95)+"</td><td>"+m.count+"</td>":"<td colspan='4'>未测</td>")+"</tr>"
 };
 set("timingNote",(s.opts?.mode==="demo"?"离线演练":"实验准备")+" · "+(s.camera.live?"Win7 最近一帧文件读取 "+elapsedText(s.camera.read_ms)+"，不含采集和显示时间":"暂无实时镜控画面"));
 html("timingTable","<table><thead><tr><th>步骤</th><th>最近</th><th>中位数</th><th>P95</th><th>次数</th></tr></thead><tbody>"+rows.map(row).join("")+"</tbody></table>")
}
document.addEventListener("visibilitychange",()=>{if(document.hidden)nextShot=null;else refresh()});
async function refresh(wait=false){
 if(inflight){again=true;return}
 clearTimeout(refreshTimer);
 inflight=true;
 let ok=false;
 try{
  const start=performance.now();
  s=await api("state?wait="+Number(wait)+"&timing="+Number(page==="debug"));
  if(!wait&&!document.hidden)observeUI(s.tag,"state",performance.now()-start);
  draw();set("err",s.error||"");show("err",!!s.error);
  if(nextShot&&(!s.busy||s.tag!==nextShot.tag)){
   const action=nextShot;nextShot=null;
   if(!s.error&&s.tag===action.tag&&s.n===action.n+1&&s.job!==action.job&&page==="desk"){
    requestAnimationFrame(()=>requestAnimationFrame(()=>{
     if(!document.hidden&&s.tag===action.tag&&page==="desk")observeUI(action.tag,"visible",performance.now()-action.start)
    }))
   }
  }
  ok=true
 }catch(e){
  nextShot=null;set("err","连接中断 · "+e.message);show("err",true);show("frame",false);set("network","连接中断");$("network")._last=null;$("submit").disabled=true
 }finally{
  inflight=false;
  const follow=ok&&!!s.busy&&!document.hidden&&!again;
  const delay=again||follow?0:document.hidden?4000:page==="device"?800:s.phase==="prepared"&&s.receipt?500:1600;
  again=false;
  refreshTimer=setTimeout(()=>refresh(follow),delay)
 }
}
async function submit(path,body={}){
 try{await api(path,body);$("dialog").close();await refresh();return true}
 catch(e){if($("dialog").open && $("msg"))set("msg",e.message);else toast(e.message);return false}
}
function button(a,t,c=""){return `<button type="button" class="btn ${c}" data-act="${a}">${t}</button>`}
function modal(title,inner){
 set("dialogTitle",title);$("content").innerHTML=`<div class="fields">${inner}<p id="msg" class="warn"></p></div>`;$("dialog").showModal()
}
async function file64(id,max=1200000){
 const f=$(id).files[0];if(!f||!f.size||f.size>max)throw Error("文件缺失或大小不符");
 return new Promise((ok,no)=>{const r=new FileReader();r.onload=()=>ok(r.result.split(",")[1]);r.onerror=()=>no(Error("读取文件失败"));r.readAsDataURL(f)})
}
async function download(k,name){
 const blob=k==="audit"?new Blob([JSON.stringify({...await api("audit"),browser_ms:browserStats()},null,2)],{type:"application/json"}):await api(`${k}?tag=${s.tag}&job=${s.job}`,null,true);
 const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=name; a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)
}
const phases={prepared:"等待核验",verified:"可录入",already_current:"已匹配",recorded:"已记录",review_required:"待复核"};
const reportStates={SAVE_VERIFIED:"双侧两组 Save 匹配",UNVERIFIED:"文件未核实",WAITING_FOR_LOCAL_START:"未收到启动回执",STOPPED:"已停止",RUNNING:"上次回执显示运行中",NEW_PLAN_AND_RESTORE:"计划匹配，已恢复原计划",SAME_PLAN_ONLY:"原计划回读一致"};
function lines(events){return events.map(e=>`<div class="line"><time>${esc(e.time)}</time><span class="${esc(e.level)}">${({ok:"通过",info:"过程",warn:"提醒",error:"错误"})[e.level]}</span><span>${esc(e.text)}</span></div>`).join("")||"<p>当前没有对应记录。</p>"}
function draw(){
 const c=s.camera, sim=s.opts?.mode==="demo",m=s.metrics||{},ready=["verified","already_current"].includes(s.phase), good=ready&&!s.busy;
 html("network",`<i class="${c.live?"on":""}"></i>Win7 · ${c.live?"画面在线":c.connected?"仅文件连接":esc(c.state)}`);
 set("session",s.opts?`${s.opts.name}   /   ${s.opts.created}`:"初始化");
 set("headline",s.n?`第 ${String(s.n).padStart(2,"0")} 轮  ·  ${s.busy?"计算中":ready?"等待录入":s.phase==="prepared"?"面形已生成":"状态待核对"}`:"生成首轮面形");
 set("mode",sim?"离线演练":s.opts?.auto_send?"实验准备 · 自动传输":"实验准备");$("mode").className="tag"+(sim?"":" warning");
 const cur=s.busy?0:ready?3:s.receipt?2:1;
 html("steps",["生成面形",sim?"模拟传输":"传输 TXT",sim?"模拟核验":"核对导出","录入结果"].map((v,i)=>`<div class="step ${i<cur?"past":i===cur?"current":""}"><b>${i<cur?"✓":i+1}</b>${v}</div>`).join("<hr>"));
 if(s.values&&lastMap!==s.job){lastMap=s.job;$("shots").value="";set("inputnote","");paint()}
 const metric=(t,n,unit)=>`<div class="metric">${t}<strong>${n} <small>${unit}</small></strong></div>`;
 html("stats",metric("模型预测 · 非实测",fmt(m.mean),"个 / 发")+metric("训练表最高均值",fmt(m.best),"个 / 发")+metric("可调通道最大变化",s.values?Math.max(...s.values.slice(0,10).map((v,i)=>Math.abs(v-s.base[i]))):"—","/ 250")+`<div class="metric">${esc(m.variant||"拟合中")} · ${fmt(m.rows)} 组训练数据 · ${fmt(m.candidates)} 个候选</div>`);
 html("filename",s.filename?`<span>TXT</span><code>${s.filename}</code><button class="text" data-act="copy">复制路径</button>`:"等待面形文件");
 document.querySelectorAll("[data-act=txt],[data-act=table]").forEach(b=>b.disabled=!s.job||!!s.busy);
 document.querySelectorAll("[data-act=folder],[data-act=new]").forEach(b=>b.disabled=!!s.busy);
 set("next",s.busy|| (ready?(sim?"输入模拟质子数，试算下一轮":"录入本轮实测质子数"):s.phase==="recorded"?"继续生成下一轮":s.receipt?"核对 SID4 的导出文件":"将本轮 TXT 传到 Win7"));
 set("hint",s.busy?"正在处理，请不要重复提交。":ready?(sim?"输入一发或多发数据。演练独立保存，不会改动真实设备。":"仅凭导出文件无法证明物理响应。请核实发次与本轮匹配，单位为个。"):s.receipt?`已传输 ${s.receipt.name}。尚未确认加载。自动检查交换目录中的三份导出，也可手动选择文件。`:"仅发送文件，不会操作 SID4。也可下载 TXT 并独立导入回读文件。");
 show("measure",ready);$("submit").disabled=!good;$("shots").disabled=!good;
 const a=s.actions||{},blocked=!sim&&s.job&&!ready&&!s.busy&&!["prepared","recorded"].includes(s.phase);
 const enabled=a.apply, done=!sim&&s.evidence?.includes("timing");
 show("pauseLive",!!enabled);
 set("pauseLive","暂停实机 · 剩余 "+(a.remaining||0)+" 轮");
 set("submit",enabled?"记录并执行下一轮 →":"记录并推荐下一轮 →");
 if(enabled){
   set("hint",s.busy?(a.stage||"正在核验实机回执"):"本场已授权自动加载，录入后将下发新面形。可随时暂停后续提交。");
   if(s.busy)set("next","受控运行 · "+s.busy);
 }
 if(!enabled&&done&&ready){
   set("hint",(s.phase==="already_current"?"左侧原本匹配，已跳过 Apply。":"左侧两次导出已匹配。")+"当前未授权后续自动执行。");
 }
 if(!sim&&!ready&&!s.busy&&s.phase==="prepared"&&!s.receipt){
   set("next",a.available?"预检已通过 · 可启用受控加载":"本轮面形已生成 · 等待实机预检");
   set("hint",a.available?"仅在现场已核准设备限值和联锁时启用。普通传输只发送文件。":(c.receiver||"Win7 尚未连接")+"。可单独传输 TXT，或等待 SID4_Station 在 Win7 完成预检。");
 }
 if(blocked){set("next","已暂停 · 本轮需要复核");set("hint","请核对原厂窗口及最后一条回执。未确认的任务不会重发，不能录入。")}
 const manual=(s.receipt?"":button("send","仅传输 TXT"))+button("compare","核对导出文件");
 const liveButton=a.available?button("arm","启用受控加载","primary"):"";
 html("actions",s.busy||ready?"":blocked?button("seeDebug","查看诊断"):s.phase==="recorded"?button("next","生成下一轮","primary"):sim?button("next","继续演练"):liveButton+manual+`<button class="text" data-page="device">查看镜控 →</button>`);
 html("events",lines(s.logs.filter(e=>e.run===s.tag).slice(0,3)));
 const readings=s.history?.filter(v=>v.mean!=null)||[], prev=readings.at(-1);
 let insight=s.busy?"正在计算本轮面形。":ready?(sim?"这轮已通过模拟核验，尚未加载到设备。":"三份导出数值已匹配，等待录入实测结果。"):"先确认文件传输，再检查面形数据。";
 if(prev){insight+=`\n上一轮 ${prev.shots.length} 发，均值 ${fmt(prev.mean)} 个。`;if(prev.shots.length===1)insight+="只有一发，无法估计重复性。";else if(prev.mean>0){const cv=Math.sqrt(prev.shots.reduce((a,x)=>a+(x-prev.mean)**2,0)/(prev.shots.length-1))/prev.mean;insight+=`相对标准偏差 ${(100*cv).toFixed(1)}%。`}}
 else if(s.opts?.duplicates)insight+=`\n训练表含 ${s.opts.duplicates} 条完全重复的记录，沿用原表。`;
 if(m.mean!=null)insight+=`\n模型预测标准差为 ${fmt(m.sigma)} 个，预测值只用于比较候选。`;
 if(blocked)insight="本轮未闭合，已暂停。查看日志与实机状态后再处理。";else if(enabled&&s.busy)insight=a.stage;
 set("insight",insight);
 const conversation=JSON.stringify([s.tag,s.chat,pending,aiError]);
 if(lastChat!==conversation){lastChat=conversation;html("messages",s.chat.map(v=>`<div class="from">${v.role==="user"?"你":"Codex · 模型回复"}</div><div class="bubble ${v.role==="user"?"user":""}">${esc(v.text)}</div>`).join("")+(pending?`<div class="bubble user">${esc(pending)}</div><div class="from">Codex 正在分析，网络重连时可能需要几分钟…</div>`:"")+(aiError?`<p class="warn">${esc(aiError)}</p>`:""));$("chat").scrollTop=$("chat").scrollHeight}
 set("agentstatus","Codex · "+s.ai);$("ask").disabled=!!pending;
 if(page==="debug")debug();
 if(page==="runs")records();
 if(page==="model")models();
 if(page==="device")device()
}
function debug(){
 latencyPanel();
 const c=s.camera;
 html("diagnosis",`<h2>当前连接与任务</h2><p>有线网络　·　SFTP ${c.connected?"已认证":"未连接"}　·　${c.live?"实时帧 #"+c.seq:"无实时画面"}</p><p>Win7 接收端 · ${esc(c.receiver||"无状态")}。${s.actions.apply?"受控场次已启用":"未授权自动执行"}。${esc(s.actions.stage||"")}<br>${esc(c.station_note||"")}</p><code>JOB　${esc(s.job)}<br>SHA-256　${esc(s.digest)}<br>基准　${esc(s.reference)}<br>回读　${esc(s.evidence?.join(" / ")||"无")} ${s.opts?.mode==="demo"?"（模拟）":""}</code>`);
 html("logs",lines(s.logs.filter(v=>!$("filter").value||v.level===$("filter").value)));
 html("rawlogs",s.reports.map(r=>`<h3>${r.version} · ${esc(reportStates[r.status]||r.status)}</h3><pre>${esc(r.lines.join("\n")||"暂无回执")}</pre>`).join(""))
}
function records(){
 set("runname",s.opts?.name||"当前场次");set("directory",s.directory||"");
 html("history",`<table><tr><th>轮次</th><th>状态</th><th>发数</th><th>均值（个）</th><th>文件编号</th></tr>${(s.history||[]).map(v=>`<tr><td>${v.n}</td><td>${esc(phases[v.phase]||v.phase)}</td><td>${v.shots.length}</td><td>${fmt(v.mean)}</td><td><code>${v.job.slice(0,8)}</code></td></tr>`).join("")}</table>`);
 document.querySelector("[data-act=csv]").disabled=!s.history?.some(v=>v.shots.length);
 if(runStamp!==s.tag){runStamp=s.tag;api("runs").then(r=>html("sessions",r.map(v=>`<div class="between item"><div>${esc(v.name)}<small>${v.mode==="demo"?"演练":"实验"} · ${esc(v.created)} · ${v.rows} 行训练数据</small></div><button class="text" data-switch="${v.tag}" ${v.tag===s.tag?"disabled":""}>${v.tag===s.tag?"当前场次":"打开"}</button></div>`).join(""))).catch(e=>toast(e.message))}
}
function models(){
 const b=s.bench,m=s.metrics||{};
 html("comparison",`<p>${b.source_rows} 行原始样本，回测去除完全重复行后 ${b.rows} 行，${b.groups} 种面形。单位为个。</p><table><tr><th>预测方法</th><th>平均绝对误差</th><th>均方根误差</th></tr>${Object.entries(b.scores).map(([k,v])=>`<tr><td>${({mean:"训练均值",original:"原版 BO",normalized:"校准版 BO"})[k]}</td><td>${fmt(v.mae)}</td><td>${fmt(v.rmse)}</td></tr>`).join("")}</table><p>相对原版，校准版平均绝对误差变化 ${((b.scores.normalized.mae/b.scores.original.mae-1)*100).toFixed(1)}%，暂不切换默认模型。</p>`);
 html("explain",`<p>用 ${m.rows||0} 行、${m.unique||0} 种面形拟合目标均值与测量波动。搜索 ${fmt(m.candidates)} 个候选后，按考虑噪声的期望改善量选择推荐面形。通道 0–9 在基准 ±250 内变化，其余 42 路固定。</p><p>搜索半径 ${fmt(m.radius)} · 模型标准差 ${fmt(m.sigma)} 个 · ${m.precise?"精细":"快速"}模式</p><p>模型权重靠前的通道　${(m.top||[]).map(v=>esc(v.dimension)).join("　")}。权重不代表物理因果。</p>`)
}
function clickCheck(r){
 const raw=(r.lines||[]).map(x=>x.replace(/^\d\d:\d\d:\d\d /,""));
 const lines=raw.filter(x=>!/^FOCUS (SETTLING|DISABLED|MINIMIZED|SID4_MAIN|WAIT_FOR_MIRROR)$/.test(x));
 if(lines[1]!=="CLICK_ONLY")return null;
 const opened=lines.length>=5 && lines[0]==="START" && lines[2]==="LOAD_CLICK_REQUESTED" &&
   lines[3]==="LOAD_BUTTON_SENT" && /^LOAD_DIALOG_VERIFIED \d+ms$/.test(lines[4]);
 const cancelled=opened&&lines.length===6&&lines[5]==="LOAD_CLICK_OK CANCEL_CONFIRMED";
 const stopped=lines.some(l=>l.startsWith("STOP "));
 if(raw.at(-1)?.startsWith("FOCUS "))return {ok:false,text:"正在等镜控窗口稳定。若未置前，点一下标题栏即可。"};
 if(stopped&&!lines.includes("LOAD_CLICK_REQUESTED"))return {ok:false,text:"单击前已停止，未按下 Load。"};
 if(cancelled)return {ok:true,text:"Load 已打开文件框并取消，未选文件，未执行 Apply。"};
 if(opened)return {ok:false,text:"Load 已打开文件框，尚未确认取消。请检查窗口。"};
 return {ok:false,text:stopped?"Load 单击测试已停止，未确认文件框。":"正在等待原厂 Load 文件框。"};
}
function stationProgress(c){
 const test=clickCheck(s.reports[0]||{});
 if(test)return (c.connected?"本次回执　":"历史回执　")+test.text;
 const note=c.station_note||"";
 if(!c.connected)return "文件服务未连接。下方仅展示历史回执。";
 if(/ STOP | CANCELLED/.test(note))return "上次工作站操作已停止，请核对最后的导出与原厂窗口。没有自动重发。";
 if(/ PLAN_ONLY /.test(note))return "单文件试载正在等 Win7 现场确认。程序只核验右侧计划及恢复，不含 Apply。";
 if(!c.live)return "未收到连续新帧。上次回执不代表当前设备状态。";
 if(/\sSTART$/.test(note))return "Win7 工作站等待本地选择。直接回车只做双侧 Save。现场确认 Load 只改右侧计划后，在工作站控制台输入 PREVIEW 并回车，可自动试载固定计划、回读和恢复。预览不执行 Apply。";
 if(/\sSAVE_VERIFIED$/.test(note))return "工作站报告两组 Save 完成。独立比对结果见下方，尚未验证 Load。";
 if(/\sCANDIDATE_AND_RESTORE_OK$/.test(note))return "工作站报告原计划已恢复。请以下方独立核验结果为准，尚未启用 Apply。";
 return "镜控画面只读 · "+(c.receiver||"正在检查接收会话")+"。";
}
async function device(){
 const c=s.camera;set("stationNote",(c.receiver||"尚未连接")+"　"+(c.station_note||"一体程序尚未回报。Win7 位置为 C:\\DMTransfer\\SID4_Exchange\\SID4_Station.exe"));set("connect",s.tx?"断开连接":"连接 Win7");set("live",c.live?"实时 · #"+c.seq:c.state);
 set("devicehint",stationProgress(c));
 const stamp=c.live?"live"+c.seq:"static";
 if(stamp!==lastFrame){
 lastFrame=stamp;show("watermark",!c.live);
 if(!c.live)show("frame",false);
 try{const img=await api(c.live?"frame":"last",null,true);if(lastFrame!==stamp)return;
 if(linkURL)URL.revokeObjectURL(linkURL);linkURL=URL.createObjectURL(img);$("frame").src=linkURL;show("frame",true)}
 catch{lastFrame="";show("frame",false);show("watermark",true)}
 }
 html("reports",s.reports.map(r=>{
   const test=clickCheck(r);
   const good=test?test.ok:["NEW_PLAN_AND_RESTORE","SAME_PLAN_ONLY","SAVE_VERIFIED"].includes(r.status);
   return `<div class="between item"><span>${esc(test?"Load 单击测试":r.version)}</span><strong class="${good?"ok":"warn"}">${esc(test?test.text:reportStates[r.status]||r.status)}</strong></div>`;
 }).join(""))

}
// SID4 mirror diagram: 0 at center, 1/7/19/37 at top, increasing counterclockwise.
const pts=[[0,0]];
for(const [count,radius] of [[6,.225],[12,.45],[18,.675],[15,.90]]){
 for(let k=0;k<count;k++){const a=-2*Math.PI*k/count;pts.push([Math.sin(a)*radius,-Math.cos(a)*radius])}
}
function paint(){
 const cv=$("map"),g=cv.getContext("2d"),ratio=Math.min(2,window.devicePixelRatio||1),w=cv.clientWidth,h=cv.clientHeight;
 if(!s.values||!w||!h)return;
 cv.width=w*ratio;cv.height=h*ratio;g.scale(ratio,ratio);
 const R=Math.min(h*.455,w*.44),cx=w/2,cy=h*.51;
 const pix=240,off=document.createElement("canvas");off.width=off.height=pix;
 const ctx=off.getContext("2d"),img=ctx.createImageData(pix,pix),ramp=[[26,98,215],[57,191,234],[228,242,242],[252,180,101],[233,75,71]];
 for(let i=0;i<pix*pix;i++){
  const x=(i%pix+.5)*2/pix-1,y=(Math.floor(i/pix)+.5)*2/pix-1;
  if(x*x+y*y>1)continue;
  let num=0,den=0;
  pts.forEach(([u,v],j)=>{let d=(x-u)**2+(y-v)**2+.003;let a=1/(d*d);num+=a*s.values[j];den+=a});
  const f=Math.min(3.9999,Math.max(0,2+num/den/8500)),n=Math.floor(f);
  for(let j=0;j<3;j++)img.data[4*i+j]=ramp[n][j]+(ramp[n+1][j]-ramp[n][j])*(f-n);
  img.data[4*i+3]=255
 }
 ctx.putImageData(img,0,0);g.drawImage(off,cx-R,cy-R,2*R,2*R);
 for(let r of [.225,.45,.675,.90,1]){g.beginPath();g.arc(cx,cy,r*R,0,2*Math.PI);g.strokeStyle="rgba(10,43,65,.18)";g.stroke()}
 pts.forEach(([x,y],j)=>{g.beginPath();g.arc(cx+x*R,cy+y*R,Math.max(3,.04*R),0,2*Math.PI);g.fillStyle=j<10?"#0c2b43":"#ffffffba";g.fill();g.strokeStyle=j<10?"#fff":"#213e5380";g.stroke()});
 cv.onpointermove=e=>{let d=.16,idx=-1;pts.forEach(([x,y],i)=>{const t=Math.hypot((e.offsetX-cx)/R-x,(e.offsetY-cy)/R-y);if(t<d){idx=i;d=t}});set("tip",idx<0?"目标插值示意 · 非实测":`通道 ${idx} · ${s.values[idx]} · Δ ${s.values[idx]-s.base[idx]}`)}
 cv.onpointerleave=()=>set("tip","目标插值示意 · 非实测")
}
function newForm(){
 modal("新建场次",`<label>工作模式</label><select id="runmode"><option value="demo">离线演练 · 不连接设备</option><option value="field">实验准备 · 生成 TXT 并独立核验</option></select><p id="newhint"></p><label>场次名称</label><input id="name" maxlength="32" placeholder="可选，留空使用当前时间"><div id="seedwrap"><label>本场训练表 CSV</label><input type="file" id="seed" accept=".csv"><label>面形文件传输</label><select id="autoSend"><option value="0">等待受控加载或手动发送</option><option value="1">每轮生成后自动传输并回读 TXT</option></select></div><label>计算策略</label><select id="variant"><option value="original">原版 BO · 默认</option><option value="normalized">校准版 BO · 仅对照演练</option></select><label>搜索范围</label><select id="precise"><option value="0">快速搜索</option><option value="1">精细搜索</option></select>${button("create","生成首轮面形","primary")}`);
 $("runmode").onchange=()=>{let real=$("runmode").value==="field";show("seedwrap",real);$("variant").disabled=real;$("variant").value="original";set("newhint",real?"使用同一实验条件的 52 路训练表。受控加载请选择等待受控加载或手动发送，并在首轮生成后单独授权。自动传输选项仅传送 TXT，不执行加载。":"使用交接训练数据。每轮通过模拟器完成核验，演练结果不会写入正式场次。")};$("runmode").onchange()
}
async function act(a){
 if(a==="seeDebug")go("debug");
 if(a==="pauseLive"){await submit("pause");toast("暂停后不会重发。已交给设备的指令无法撤回。");return}
 if(a==="arm"){
   const p=s.camera.proof;
   if(!p||!s.actions.available)throw Error("现场预检状态已变化");
   modal("授权本场实机操作",`<p>本轮将执行 Load，右侧匹配后可能执行 Apply 并改变镜体。当前值相同则跳过 Apply。后续轮次在提交实验结果后自动开始。</p><code>${esc(s.filename)}</code><p>现场上限 ±${p.absolute} mV，单步最多 ${p.step} mV。程序不能读取硬件联锁。请确认现场监督和联锁持续有效。</p><label>授权轮数，含本轮（最多 ${p.count} 轮）</label><input id="runCount" type="number" min="1" max="${p.count}" value="1"><label>输入 APPLY 确认</label><input id="runConfirm" autocomplete="off">${button("armNow","确认并开始本轮","primary")}`);
   Object.assign($("dialog").dataset,{job:s.job,sid:p.sid,digest:s.digest});return
 }
 if(a==="armNow"){
   const {job,sid,digest}=$("dialog").dataset;
   if(job!==s.job||sid!==s.camera.proof?.sid||digest!==s.digest||!s.actions.available)throw Error("任务或 Win7 会话已变化");
   await submit("arm",{sid,digest,count:Number($("runCount").value),confirm:$("runConfirm").value});return
 }

 if(a==="new")newForm();
 if(a==="close")$("dialog").close();
 if(a==="create"){const mode=$("runmode").value;await submit("new",{mode,auto_send:mode==="field"&&$("autoSend").value==="1",name:$("name").value,precise:$("precise").value==="1",normalized:$("variant").value==="normalized",seed:mode==="field"?await file64("seed"):null});go("desk")}
 if(a==="txt")await download("txt",s.filename);
 if(a==="csv")await download("csv","measurements.csv");
 if(a==="audit")await download("audit","sid4-debug.json");
 if(a==="folder"||a==="next"||a==="clear")await submit(a);
 if(a==="copy"){await navigator.clipboard.writeText(s.directory+"\\"+s.filename);toast("已复制本轮面形完整路径")}
 if(a==="table")modal("52 路目标值",`<p>编号 0–51 · 绿色为可调通道。此表只表示推荐文件内容。</p><div class="grid52">${s.values.map((v,i)=>`<div><small>${i}</small>${v}</div>`).join("")}</div><p>${esc(s.filename)}</p>${button("txt","下载 TXT")}`);
 if(a==="link"){if(s.tx)await submit("unlink");else modal("连接 Win7",`<p>有线网卡 · 现场配置地址 · dmtransfer<br>仅用于当前连接。密码不写入日志或文件。</p><input type="password" autocomplete="off" id="pw" placeholder="文件账户密码">${button("login","连接并查看画面","primary")}`)}
 if(a==="login"){const password=$("pw").value;$("pw").value="";await submit("link",{password})}
 if(a==="send"){if(!s.camera.connected){go("device");toast("请先连接 Win7 的文件服务");return}modal("发送本轮 TXT",`<p>只将当前推荐文件传至 Win7 的 SID4_Exchange，不会发出加载或 Apply 指令。</p><code>${esc(s.filename)}</code>${button("confirmSend","发送并回读","primary")}`);$("dialog").dataset.job=s.job}
 if(a==="confirmSend"){if(s.job!==$("dialog").dataset.job)throw Error("面形已变化，请重新确认");await submit("send")}
 if(a==="compare"){modal("独立核对 52 路数值",`<p>左侧两次保存至少相隔一秒。请勿用目标 TXT 代替导出。</p>${s.receipt?`<p>自动核验会在 Win7 的 SID4_Exchange 中检查以下文件，连续两次读取一致后比对。</p><code>${["right","left1","left2"].map(k=>s.job+"."+k+".txt").join("<br>")}</code><strong>或从本机选择导出文件</strong>`:""}${["右侧计划 Set-up","左侧当前值 · 第一次","左侧当前值 · 第二次"].map((n,i)=>`<label>${n}</label><input type="file" id="e${i}" accept=".txt">`).join("")}${button("verify","核对三份导出","primary")}`);$("dialog").dataset.job=s.job}
 if(a==="verify"){if(s.job!==$("dialog").dataset.job)throw Error("面形已变化");await submit("compare",{packet:{right:await file64("e0",4096),left1:await file64("e1",4096),left2:await file64("e2",4096)}})}
}
function go(v){
 page=v;document.querySelectorAll("main>section").forEach(t=>t.hidden=t.id!==v);
 document.querySelectorAll("nav button").forEach(t=>t.classList.toggle("active",t.dataset.page===v));
 window.scrollTo(0,0);if(v==="desk")paint();if(v==="debug"||v==="device")refresh();if(v==="runs")runStamp="";if(s.camera)draw()
}
document.addEventListener("click",async ev=>{
 const b=ev.target.closest("button");if(!b)return;
 try{
 if(b.dataset.page)go(b.dataset.page);
 if(b.dataset.act)await act(b.dataset.act);
 if(b.dataset.switch){if(await submit("switch",{target:b.dataset.switch}))go("desk")}
 if(b.parentNode.id==="suggestions"){ $("question").value=b.textContent;$("question").focus() }
 }catch(e){if($("dialog").open)set("msg",e.message);else toast(e.message)}
});
$("filter").onchange=debug;
$("measure").onsubmit=async e=>{
 e.preventDefault();if(s.busy||$("submit").disabled)return;
 const v=$("shots").value.trim().split(/[\s,，]+/);
 if(v.length>1000||v.some(x=>! /^(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(x)||!Number.isFinite(+x)||+x>=1e100)){
 set("inputnote","请输入非负质子数，例如 12500000。多发用空格分隔。");return}
 $("submit").disabled=true;set("inputnote","");nextShot={start:performance.now(),tag:s.tag,n:s.n,job:s.job};if(await submit("record",{shots:v.map(Number)}))$("shots").value="";else nextShot=null
};
$("question").onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("chatForm").requestSubmit()}};
$("chatForm").onsubmit=async e=>{
 e.preventDefault();if(pending||!$("question").value.trim())return;
 pending=$("question").value.trim();$("question").value="";aiError="";draw();
 try{await api("ask",{question:pending})}catch(ex){aiError=ex.message;$("question").value=pending}
 finally{pending="";await refresh()}
};
window.addEventListener("resize",paint);refresh();
