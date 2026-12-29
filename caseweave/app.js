"use strict";
const $=id=>document.getElementById(id);
const token=location.hash.slice(1)||sessionStorage.cw;
if(location.hash){sessionStorage.cw=token;history.replaceState(null,'','/')}
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const usd=n=>'$'+(n/100).toFixed(2);
const states={investigating:"调查中",pending:"待审批",running:"运行中",done:"已完成",failed:"失败",rejected:"已退回"};
const kinds={investigation:"分阶段调查",d2:"D2 独立复审",evidence:"原文",observation:"观察",derivation:"推导",hypothesis:"假设",blind:"独立判断",targeted:"定向审查",continue:"增量复核"};
const boxLabels={white:"源码可见",gray:"部分实现可见",black:"仅外部观测",unknown:"尚未确认"};
const levels={L0:"现象",L1:"首个异常",L2:"异常区间",L3:"机制",L4:"实现"};
const strengths={confirmed:"已证实",inferred:"推断",conditional:"有条件",insufficient:"证据不足"};
const confidence={high:"高",medium:"中",low:"低"};
const choices={accept:"原命题成立 (accept)",reject:"原命题不成立 (reject)",unresolved:"原命题未决 (unresolved)"};
const refs=ids=>ids?.length?ids.map(i=>'#'+esc(i)).join(' '):'未知';
function assessments(rows){
 return (rows||[]).map(x=>'<h3>'+esc(x.component)+(x.component_ids?' · '+esc(x.component_ids.join('/')):'')+' · '+esc(x.level)+' '+levels[x.level]+
  ' · '+strengths[x.strength]+' · 可信度'+confidence[x.confidence]+'</h3>'+esc(x.finding)+
  '<br>'+esc(x.reason)+' · '+refs(x.refs)+(x.implementation?' · 实现 '+refs(x.implementation):'')+(x.validation?' · 验证 '+refs(x.validation):'')).join('');
}
function engineering(m){
 const s=m.steps,b=s.trace?.boundary,a=m.amendment;
 const components=(s.observe?.materials||[]).map(x=>'<p><b>'+esc(x.component_id?x.component_id+' · ':'')+esc(x.component)+' · '+boxLabels[x.visibility]+
  '</b> · '+esc(Object.entries(x.access).map(([k,v])=>k+'='+v).join(' / '))+'<br>'+esc(x.basis)+' · '+refs(x.refs)+'</p>').join('');
 const interval=b?'<p>'+esc(b.contract)+'<br>最后正常 '+refs(b.last_good)+' → 首个异常 '+refs(b.first_bad)+
  ' · 对象关联 '+esc(b.identity_alignment??b.alignment)+' · 观测关系 '+esc(b.observed_relation??'未记录')+'<br>'+esc(b.identity)+'<br>限制 · '+esc(b.gap)+'</p>':'';
 const questions=(s.synthesis?.pivots||[]).map((p,i)=>{
  const v=a?.verdicts[i],d=a?.decisions[i];
  return '<h3>Q'+(i+1)+' · '+esc(p.question)+'</h3>'+
   (p.claim?'待验命题 · '+esc(p.claim.statement)+' · '+refs(p.refs)+'<br>证伪方式 · '+esc(p.claim.falsifier)+'<br>':'')+
   (v?'复审 · '+esc(v.status)+' · '+esc(v.reason)+' · '+refs(v.local_refs)+'<br>':'')+
   (d?'DS '+choices[d.decision]+' · '+esc(d.reason)+' · '+refs(d.refs):'');
 }).join('');
 const correction=a?.decision_correction;
 const history=correction?'<h3>已由本人更正一次 · v'+esc(correction.base_revision)+' → v'+esc(m.revision)+'</h3>'+
  correction.changes.map(c=>'<p>Q'+esc(c.id)+' · '+esc(choices[c.previous])+' → '+esc(choices[c.decision])+'</p>').join(''):'';
 return (a?'<h2>综合修订</h2>'+history+block(a.report)+assessments(a.rca)+'<h3>剩余缺口与验证</h3>'+block(a.gaps+'\n'+a.next_test):'')+
  components+interval+(a?.boundary_correction?'<h3>边界修正 · 保留原判断</h3>'+block(JSON.stringify(a.boundary_correction,null,2)):'')+(a?'<details><summary>初稿分级</summary>'+assessments(s.synthesis.rca)+'</details>':assessments(s.synthesis?.rca))+questions;
}
const deliveryNames={investigated:'已调查',reviewed:'已复审',revision_draft:'修订草稿待验收',reviewed_with_gaps:'已复审，修订未验收',revised:'已综合修订'};
const comparisonNames={agreement:'方向一致，仍需核实',conflict:'取舍冲突',unresolved:'未决',review_only:'仅有复审意见',
 awaiting_review:'尚无完成的复审',unstructured:'无法逐题核验',no_claim:'未声明命题'};
const coverageNames={undeclared:'依赖未声明',declared_covered:'已送齐声明项',partial:'部分缺失',unavailable:'映射不可用'};
const opinionNames={support:'支持',refute:'反驳',unknown:'未知'};
function comparison(rows){
 if(!rows?.length)return '';
 return '<h3>逐题对账</h3>'+rows.map(q=>
  '<details><summary>Q'+esc(q.pivot)+' · '+esc(comparisonNames[q.status])+' · '+esc(coverageNames[q.coverage.status])+'</summary>'+
  '<p>'+esc(q.claim?.statement||q.question)+'</p>'+
  (q.review?'<p>复审 · '+esc(opinionNames[q.review.status])+' · 本地 '+refs(q.review.local_refs)+'<br>'+esc(q.review.reason)+'</p>':'')+
  (q.decision?'<p>已验收取舍 · '+esc(choices[q.decision.decision])+' · '+refs(q.decision.refs)+'<br>'+esc(q.decision.reason)+'</p>':'')+
  (q.candidate?'<p>草稿 #'+esc(q.candidate.draft_id)+' · 未验收 · '+esc(choices[q.candidate.decision])+'<br>'+esc(q.candidate.reason)+'</p>':'')+
  '<p>'+esc(q.next)+'</p>'+(q.fact_errors.length?block(JSON.stringify(q.fact_errors,null,2)):'')+
  '<details><summary>送审映射和缺口</summary>'+block(JSON.stringify(q.coverage,null,2))+'</details></details>').join('');
}
function factList(rows){
 if(!rows?.length)return '';
 return '<details><summary>冻结计算 · '+rows.length+' 项</summary><small>仅核验原文字面值与运算。对象、指标和单位由调查者声明。</small>'+
  rows.map(f=>'<p><b>'+esc(f.id)+'</b> · '+(f.arithmetic_verified?
    esc([f.subject,f.metric,f.op].filter(Boolean).join(' · '))+' = '+esc(f.result)+' '+esc(f.unit)+'<br>'+
    f.inputs.map(i=>'#'+esc(i.source_id)+' '+esc(i.file)+' 行 '+esc(i.line)+' · '+esc(i.literal)).join(' / '):
    '未通过核算')+'</p>').join('')+'</details>';
}
function delivery(x){
 if(!x)return '';
 const fees=x.usage.map(v=>'<p>'+esc(v.engine)+' '+esc(v.model)+' · 预留 '+usd(v.reserve_cents)+' · '+
  (v.actual_cents==null?'未结算':'实付 '+usd(v.actual_cents))+'</p>'+
  '<details><summary>本次用量</summary>'+block(v.usage?JSON.stringify(v.usage,null,2):'用量未知')+'</details>').join('');
 const draft=x.draft?'<details><summary>草稿 #'+esc(x.draft_id)+' · 未验收，仅供核对</summary>'+
  block(JSON.stringify(x.draft,null,2))+'</details>':'';
 return '<div class="panel"><div class="line"><b>交付 · '+esc(deliveryNames[x.status])+
  '</b><button id="deliveryExport">导出交付 JSON ↓</button></div>'+
  comparison(x.reconciliation)+factList(x.facts)+
  (x.review?'<details><summary>D2 完整答复 · 待核实</summary>'+block(x.review)+'</details>':'')+
  fees+draft+(x.validation?'<details><summary>当前草稿校验 · 未自动验收</summary>'+block(JSON.stringify(x.validation,null,2))+'</details>':'')+(x.errors.length?'<details open><summary>修订问题 · '+x.errors.length+' 条</summary>'+
  x.errors.map(e=>block('#'+e.draft_id+' · '+e.reason)).join('')+'</details>':'')+
  '<small>导出包含报告与复审内容，分享前请核对敏感信息。</small></div>';
}
function audit(r){
 const m=r.packet;
 if(!m.kind)return '';
 if(m.kind==='investigation')return '<div class="panel"><b>调查 · '+esc(m.phase)+'</b> · v'+esc(m.revision)+' · '+m.sources.length+' 段原文'+
 (m.ticket?'<br>D2 '+link(m.ticket):'')+delivery(r.delivery)+engineering(m)+'<details><summary>阶段、计算与冻结原文</summary>'+block(JSON.stringify(m,null,2))+'</details></div>';

 const links=ids=>ids.map(link).join(' ');
 const ids=JSON.parse(r.inputs);
 return '<div class="panel"><b>'+kinds[m.kind]+'</b> · '+
 (m.kind==='d2'?'D2 · '+m.snapshots+' 段原文 · '+m.pivot_count+' 个关键问题 · '+r.prompt.length+' 字符'+
 (m.selection?.material_coverage?.length?'<h3>点名材料 · 仅核对是否有摘录</h3>'+m.selection.material_coverage.map(row=>
 '<p>'+esc(row.path)+' · '+esc(({unrecorded:'未取证',unsent:'已取证但未送审',sent:'已送审摘录'})[row.status]||'未知')+'</p>').join(''):'')+
 (m.fact_errors?.length?'<h3>复审引用未通过</h3>'+block(JSON.stringify(m.fact_errors,null,2)):'')+
 (m.fact_repairs?.length?'<h3>复审引用格式修正 · 答复原文保留</h3>'+block(JSON.stringify(m.fact_repairs,null,2)):'')+
 (m.selection?'<details><summary>交接范围 · 原文 '+m.snapshots+'/'+m.selection.local_sources+' · 计算 '+m.selection.check_ids.length+'/'+m.selection.local_checks+'</summary>按 D2 编号排列的本地原文编号 '+esc(m.selection.source_ids.join(', '))+'<br>本地计算编号 '+esc(m.selection.check_ids.join(', '))+
 (m.selection.gaps?.length?'<h3>依赖未声明、本地缺证或送审受限</h3>'+block(JSON.stringify(m.selection.gaps,null,2)):'')+
 (Object.keys(m.selection.covered_by||{}).length?'<h3>合并摘录 · 本地编号到覆盖它的编号</h3>'+block(JSON.stringify(m.selection.covered_by,null,2)):'')+'</details>':'')+
 '<p>本地调查 '+link(m.investigation)+' · 仅发送问题、待验命题（如有）、原文与核算。请检查选材与措辞，临时目录不提供强隔离。</p>'+
 (r.status==='done'&&!m.answer?'<p>答复格式异常，请核查原文。</p>':''):
 m.history?'引用 '+m.snapshots+' 组原文，新增 '+m.included.length+' 项 · '+r.prompt.length+' 字符'+
 (m.base?'<br>上次复核 '+link(m.base):'')+
 (m.kind==='blind'?'<p>仅发送问题与原文。请检查提问、文件名和选材有无暗示。临时目录不提供强隔离。</p>':'')+
 (r.status==='done'&&!m.answer?'<p>答复格式异常，未生成任务，请核查原文。</p>':''):
 (m.kind==='evidence'?'已匹配原文，未核实语义':'待核实 · 依据 '+links(ids.filter(id=>!m.counter.includes(id)))+
 (m.counter.length?'<br>反证 '+links(m.counter):'')+(m.assumptions?'<br>前提 '+esc(m.assumptions):'')+
 (m.task?'<br>答复 '+link(m.task[0])+' Q'+m.task[1]:'')))+
 r.followups.map(t=>'<h3>Q'+t.number+' · '+esc(t.task)+'</h3>'+esc(t.reason)+'<br>停止条件 '+esc(t.stop)+'<br>'+(t.result?link(t.result):'等待 DS 补证')).join('')+'</div>';
}
const modes={investigate:"定向研究",plan:"问题拆解",diagnose:"故障诊断",challenge:"独立质疑",decide:"方案决策",synthesize:"综合分支"};
const options=obj=>Object.entries(obj).map(([k,v])=>'<option value="'+esc(k)+'">'+esc(v)+'</option>').join('');
const tag=s=>'<span class="tag '+esc(s)+'">'+states[s]+'</span>';
const block=t=>'<pre>'+esc(t)+'</pre>';
let book,cur,tab=0,timer,busy=false,seq=0;
function toast(s){$('toast').hidden=false;$('toast').textContent=s;clearTimeout(timer);timer=setTimeout(()=>$('toast').hidden=true,4200)}
async function api(action,params={}){
 const res=await fetch('/api',{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify({action,...params})});
 const data=await res.json();if(!res.ok)throw Error(data.error);return data;
}
window.onunhandledrejection=e=>toast(e.reason.message);
function visible(){return book.rows.filter(x=>(!$('project').value||x.project===$('project').value)&&(!$('filter').value||x.status===$('filter').value))}
function list(){
 let rows=visible();
 $('count').textContent=rows.length+' 项';
 $('list').innerHTML=rows.map(r=>'<button data-id="'+r.id+'" class="'+(cur?.id===r.id?'active':'')+'"><span class="line"><small>'+esc(r.project)+' / '+esc(r.issue)+'</small>'+tag(r.status)+'</span>'+esc(r.summary)+'<br><time>'+r.created.slice(5,16).replace('T',' ')+' · '+(kinds[r.kind]||r.engine||modes[r.mode])+'</time></button>').join('')||'<p>当前筛选下没有记录</p>';
}
function link(id){let a=book.rows.find(x=>x.id===id);return '<button class="link" data-id="'+id+'">'+esc(a?.summary||id.slice(0,8))+' ↗</button>'}
async function openItem(id,reset=true){
 let s=++seq;let r=id?await api('detail',{id}):null;
 if(s!==seq)return;
 cur=r;if(reset)tab=0;list();render();
}
async function refresh(force=false){
 let p=$('project').value;
 book=await api('list');let b=book.budget;
 $('badge').textContent=book.demo?'离线演示 · 模拟费用':'本机审计';
 $('budget').innerHTML='<div class="line"><small>本月剩余预留额度</small><small>'+b.month+'</small></div><b>'+usd(b.remaining)+'</b> <small>/ '+usd(b.limit)+'</small><progress max="'+(b.limit||1)+'" value="'+(b.paid+b.held)+'"></progress><div class="line"><small>已对账 '+usd(b.paid)+'</small><small>待对账 '+usd(b.held)+'</small></div>';
 $('project').innerHTML='<option value="">全部项目</option>'+options(Object.fromEntries(book.projects.map(v=>[v,v])));
 $('project').value=p;
 if(force||!cur||['running','investigating'].includes(cur.status)||(cur.status!==book.rows.find(x=>x.id===cur.id)?.status))await openItem(cur?.id||visible()[0]?.id,!cur);else list()
}
function content(r){
 if(tab===1)return block(r.prompt);
 if(tab===2)return r.events.map(e=>'<h3>'+esc(e.actor)+' · '+esc(e.action)+'</h3><time>'+esc(e.at)+'</time>'+block(e.body)).join('')+'<p class="mono">ticket '+r.id+'<br>session '+esc(r.session||'—')+'</p>'+(r.usage?block(r.usage):'');
 const ids=JSON.parse(r.inputs);
 return (r.impact?'<h3>对决策的影响</h3><div class="panel">'+esc(r.impact)+'</div>':'')+
 (ids.length?'<h3>引用分支 · '+ids.length+'</h3><div class="row">'+ids.map(link).join('')+'</div><details><summary>查看本轮实际请求快照</summary>'+block(r.prompt)+'</details>':'')+
 (r.parent?'<h3>续接会话</h3>'+link(r.parent):'')+
 (r.evidence?'<h3>原文快照</h3>'+block(r.evidence):'')+
 (r.reply?'<h3>'+(r.status==='rejected'?'退回原因':(r.delivery||r.packet.amendment)?'原始报告':'结果与记录')+'</h3>'+block(r.reply):'')+
 r.events.filter(e=>e.action.startsWith('验证')||e.action==='人工复核').map(e=>'<h3>'+esc(e.action)+'</h3>'+block(e.body)).join('')+
 (!ids.length&&!r.evidence&&!r.reply?'<p>此次只提交问题，打开「请求全文」查看。</p>':'');
}
function calls(rows){
 if(!rows.length)return '';
 return '<div class="panel"><b>D2 调用记录</b> · 失败也可能计费，核账后逐次登记。'+rows.map(a=>
   '<h3>#'+a.number+' · '+esc(a.engine)+' · '+esc(a.model||'默认模型')+' '+tag(a.status)+' '+esc(a.category)+'</h3>'+
   esc(a.month)+' · 预留 '+usd(a.reserve)+' · '+(a.actual==null?'未结算':'实付 '+usd(a.actual))+
   (a.override?'<p>单次超预算批准 · 当时月限额 '+usd(a.override.limit_cents)+' · 批准前剩余 '+usd(a.override.remaining_before)+
    ' · 预计累计超出 '+usd(a.override.overrun_cents)+' · '+esc(a.override.reason)+'</p>':'')+
   '<details><summary>审批、执行与用量</summary>'+block('批准 '+(a.approved||'未知')+' · 启动 '+(a.started||'未知')+' · 结束 '+(a.finished||'未知')+'\nSHA256 '+a.digest+'\n'+(a.usage||'用量未知'))+'</details>'
 ).join('')+'</div>';
}
function render(){
 const r=cur;let d=$('detail');
 if(!r){d.innerHTML='<h1>开始一次调查</h1><p>在 DSH Web 中提交材料，或点「主动咨询」直接提问。新版 DSH 多项目补丁可在新调查时自动注册本地工程，也可用 caseweave add 手工登记。</p>';return}
 let pending=r.status==='pending';
 const rows=r.attempts||[];
 const unpaid=rows.filter(a=>a.status!=='running'&&a.actual==null);
 let pay=rows.length?unpaid.length>0:['failed','done'].includes(r.status)&&r.engine!=='DSH'&&r.actual==null;
 d.innerHTML='<div class="line"><div class="row"><b>'+esc(r.project)+' / '+esc(r.issue)+'</b><span class="tag">'+modes[r.mode]+'</span>'+tag(r.status)+'</div><div class="row"><button id="copy">复制票号</button><button id="export">导出 JSON ↓</button></div></div><h1>'+esc(r.question)+'</h1><div class="mono">'+esc(r.created.replace('T',' '))+' · '+r.id.slice(0,8)+' · '+esc(r.engine||'未调用')+' '+esc(r.model)+'</div>'+
 audit(r)+calls(rows)+'<div class="tabs">'+['证据与结果','请求全文','审计记录 · '+r.events.length].map((x,i)=>'<button class="'+(i===tab?'active':'')+'" data-tab="'+i+'">'+x+'</button>').join('')+'</div><div id="content">'+content(r)+'</div><div class="decision">'+
 (pending?'<h2>本次咨询</h2><div class="filters"><label>客户端<select id="engine">'+options(r.original?{[r.original]:r.original}:{codex:"Codex",claude:"Claude Code"})+'</select></label><label>模型 ID<input id="model" placeholder="使用 CLI 默认模型"></label><label>预留美元<input id="money" type="number" min="0.01" step="0.01" value="3.00"></label></div><label><input type="checkbox" id="scope" '+(r.parent?'checked disabled':'')+'> 在项目目录运行，可继续读取源码和文件</label><div class="mono">'+esc(r.root)+'</div><p>默认使用临时目录。CLI 可能加载本机配置与上下文。预留金额不等于供应商硬限额。</p>':
 (pay?(unpaid.length?'<label>登记哪次调用<select id="billAttempt">'+(unpaid.length>1?'<option value="">请选择调用</option>':'')+
 unpaid.map(a=>'<option value="'+a.number+'">#'+a.number+' · '+esc(a.engine)+' · '+states[a.status]+' · '+usd(a.reserve)+'</option>').join('')+'</select></label>':'')+'<label>本次实际费用（美元，按账单登记）<input type="number" min="0" step="0.01" id="money" placeholder="0.00"></label>':
 r.actual!=null?'<p>已登记 '+usd(r.actual)+'</p>':r.status==='running'?'<p>正在等待 CLI 返回，页面会自动更新。</p>':''))+
 '<textarea aria-label="备注" placeholder="复核意见、判断变更或退回原因" id="note" rows="2"></textarea><div class="row"><button id="noteBtn">追加意见</button>'+
 (pending?'<button id="reject">退回补证</button><button class="primary" id="run">'+(book.demo?'模拟批准':'批准并调用一次')+'</button>':(pay?'<button class="primary" id="settle">登记费用</button>':'')+(r.session&&r.status==='done'?'<button id="follow">续接本会话</button>':''))+'</div></div>';
 $('copy').onclick=async()=>{await navigator.clipboard.writeText(r.id);toast('已复制，回 DSH 用 review_result 查询')};
 function download(value,suffix=''){
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));
  a.download=r.project+'-'+r.issue+'-'+r.id.slice(0,8)+suffix+'.json';
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
 }
 $('export').onclick=()=>download(r);
 if(r.delivery)$('deliveryExport').onclick=()=>download(r.delivery,'-delivery');
 $('noteBtn').onclick=()=>act('note');
 if(pending){
 if(['blind','d2'].includes(r.packet.kind))$('scope').disabled=true;
 $('reject').onclick=()=>act('reject');
 $('run').onclick=()=>{let engine=$('engine').value;if(confirm((book.demo?'离线模拟':'真实调用')+' · '+engine+' · '+($('model').value||'默认模型')+'\n'+r.project+' / '+r.issue+' · '+($('scope').checked?'项目目录':'临时目录')+'\n预留 $'+$('money').value+'。确认已检查请求全文和数据授权？'))act(engine)}
 }
 if(pay)$('settle').onclick=()=>act('settle');
 if($('follow'))$('follow').onclick=()=>draft(r.id);
}
async function act(action){
 if(busy)return;busy=true;
 try{
 let money=$('money')?.value;
 if(['settle','claude','codex'].includes(action)&&!/^\d+(\.\d{1,2})?$/.test(money))throw Error('请正确填写金额');
 const attempt=action==='settle'&&$('billAttempt')?Number($('billAttempt').value):null;
 if(attempt===0)throw Error('请选择调用编号');
 await api(action,{id:cur.id,attempt,amount:money?Math.round(Number(money)*100):0,note:$('note').value,model:$('model')?.value.trim(),scope:$('scope')?.checked?'workspace':'brief'});
 if(action==='reject')tab=0;
 await refresh(true);toast('已记录')
 }finally{busy=false}
}
let parentID='';
function branches(){
 let rows=book.rows.filter(r=>r.project===$('dp').value&&r.issue===$('di').value&&r.status==='done');
 const profile=$('profile').value;
 const delta=profile==='continue';
 $('baseLabel').hidden=!delta;
 $('base').disabled=!!parentID;
 $('base').required=delta;
 $('base').innerHTML=options(Object.fromEntries(rows.filter(r=>['claude','codex'].includes(r.engine)).map(r=>[r.id,r.summary+' · '+r.id.slice(0,8)])));
 if(parentID){$('base').value=parentID;$('guidance').textContent='沿用工作区会话，仅选择新增记录。'}
 else if(delta&&rows.some(r=>r.id===cur?.id&&['codex','claude'].includes(r.engine)))$('base').value=cur.id;
 $('guidance').textContent=({blind:'请用中性问题。仅发送所选分支的原文，旧分支不递归。',targeted:'选择要审查的目标。会附带结构化依赖、前提和反证。',continue:'自动带入已回复的补证。仅选择新增记录。新会话包含上次问题和答复。'})[profile]||'发送所选分支的意见和证据。';
 $('branches').innerHTML=rows.filter(r=>r.id!==parentID).map(r=>'<label><input type="checkbox" value="'+r.id+'" '+(!delta&&r.id===cur?.id?'checked':'')+'> '+esc((kinds[r.kind]||r.engine)+' · '+r.summary)+'</label>').join('')
}
function draft(parent=''){
 if(!book.projects.length)return toast('请先运行 caseweave add 注册项目');
 parentID=parent;
 $('profile').value=parent?'continue':'targeted';
 $('profile').disabled=!!parent;
 $('dp').innerHTML=options(Object.fromEntries(book.projects.map(v=>[v,v])));
 $('dp').value=cur?.project||$('project').value||book.projects[0];$('di').value=cur?.issue||'';
 $('dp').disabled=$('di').disabled=!!parentID;
 $('dm').innerHTML=options(modes);$('dq').value='';branches();$('dialog').showModal()
}
$('form').onsubmit=async e=>{
 e.preventDefault();if(busy)return;busy=true;
 try{
 let inputs=Array.from(document.querySelectorAll('#branches input:checked')).map(i=>i.value);
 let v=await api('draft',{project:$('dp').value,issue:$('di').value,mode:$('dm').value,question:$('dq').value,inputs,parent:parentID,profile:$('profile').value,base:$('profile').value==='continue'?$('base').value:''});
 $('dialog').close();$('project').value='';$('filter').value='';await refresh();
 tab=1;
 await openItem(v.id,false)
 }finally{busy=false}
};
$('close').onclick=()=>$('dialog').close();$('new').onclick=()=>draft();
$('profile').onchange=branches;$('dp').onchange=branches;$('di').oninput=branches;
$('project').onchange=$('filter').onchange=()=>openItem(visible()[0]?.id);
document.onclick=e=>{
 let btn=e.target.closest('[data-id]');if(btn){openItem(btn.dataset.id);return}
 let t=e.target.dataset.tab;if(t!==undefined){tab=Number(t);document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===t));$('content').innerHTML=content(cur)}
};
$('refresh').onclick=()=>refresh(true);refresh();setInterval(()=>{if(!busy&&!$('dialog').open&&!$('note')?.value)refresh()},6000);
