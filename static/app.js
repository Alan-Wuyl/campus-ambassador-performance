const root=document.querySelector('#app'),modal=document.querySelector('#modal');
let S=null,status=null,task=null,tab='all',termId='',saveTimer=null,savePromise=Promise.resolve(),dirty=false,editGeneration=0,setupKey='',invitations=[];
const h=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const number=v=>v==null?'—':Number(v).toFixed(4).replace(/\.?0+$/,'');
const roleLabel=u=>u.role==='founder'?'创始者':u.role==='manager'?'绩效负责人':u.position;
const isAdmin=()=>S&&['founder','manager'].includes(S.user.role);
const isOfficer=()=>S?.user.position==='干事';
const memberName=id=>S?.directory.find(u=>u.id===id)?.name||'—';
const partLabels={minister:'部长评分',peer:'干事互评',reception:'校园接待',meeting:'周例会',training:'内培出勤',volunteer:'志愿者'};
const partMax={minister:30,peer:25,reception:20,meeting:10,training:10,volunteer:5};
const kindLabels={activity_peer:'项目互评',activity_mentor:'Mentor 评价',minister:'部长 / 顾问评分',peer:'部门互评'};
const badges={pending:['待填写','amber'],draft:['草稿','amber'],submitted:['已提交','green'],approved:['已通过','green'],rejected:['未通过','red']};
const paths={home:'M3 10l9-7 9 7v10H3z M9 20v-7h6v7',tasks:'M8 3h8v4H8z M7 5H4v16h16V5h-3 M8 12h8 M8 16h5',people:'M16 21v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2 M9 11a4 4 0 100-8 4 4 0 000 8 M17 4a4 4 0 010 7 M22 21v-2a4 4 0 00-3-3.87',meeting:'M4 3h11l5 5v13H4z M14 3v6h6 M8 13h8 M8 17h6',heart:'M20.8 4.6a5.5 5.5 0 00-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 00-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 000-7.8z',chart:'M4 20V10 M10 20V4 M16 20v-7 M22 20H2',download:'M12 3v12 M7 10l5 5 5-5 M4 16v5h16v-5',settings:'M12 8a4 4 0 100 8 4 4 0 000-8 M12 2v3 M12 19v3 M2 12h3 M19 12h3 M5 5l2 2 M17 17l2 2 M5 19l2-2 M17 7l2-2',book:'M12 5C8 2 3 3 2 4v16c3-2 7-1 10 1 3-2 7-3 10-1V4c-3-2-7-1-10 1z M12 5v16',check:'M4 12l5 5L20 6',plus:'M12 5v14 M5 12h14',arrow:'M15 18l-6-6 6-6',menu:'M4 6h16 M4 12h16 M4 18h16',clock:'M12 8v5l3 2 M22 12a10 10 0 11-20 0 10 10 0 0120 0',shield:'M12 2l8 4v6c0 5-8 10-8 10S4 17 4 12V6z M8 12l3 3 5-6'};
function icon(key){return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[key]||paths.tasks}"/></svg>`}
function badge(status){const b=badges[status]||[status,''];return `<span class="badge ${b[1]}">${h(b[0])}</span>`}
function toast(message,error=false){const el=document.querySelector('#toast');el.textContent=message;el.className='show'+(error?' error':'');clearTimeout(el._timer);el._timer=setTimeout(()=>el.className='',4200)}
async function api(path,options={}){
  const headers={'X-Campus-Request':'1',...(options.headers||{})};
  if(options.body&&!(options.body instanceof FormData)){headers['Content-Type']='application/json';options.body=JSON.stringify(options.body)}
  let response;try{response=await fetch(path,{...options,headers,credentials:'same-origin'})}catch{throw new Error('无法连接本机服务。请检查启动窗口是否仍在运行，填写内容暂留在本页。')}
  const data=await response.json().catch(()=>({error:'服务器响应异常'}));
  if(!response.ok){if(response.status===401&&S){S=null;renderAuth('login')}throw new Error(data.error||'操作未完成')}
  return data;
}
const post=(path,body={})=>api(path,{method:'POST',body});
function options(rows,value='',labelKey='name',idKey='id',blank='请选择'){return `${blank?`<option value="">${h(blank)}</option>`:''}`+rows.map(r=>`<option value="${h(r[idKey])}" ${r[idKey]===value?'selected':''}>${h(r[labelKey])}</option>`).join('')}
function termOptions(value=termId){return options(S.terms,value,'name','id',null)}
function field(label,name,type='text',value='',extra=''){return `<label class="field"><span>${h(label)}</span><input name="${h(name)}" type="${type}" value="${h(value)}" ${extra}></label>`}
function selectField(label,name,opts){return `<label class="field"><span>${h(label)}</span><select name="${h(name)}" aria-label="${h(label)}" required>${opts}</select></label>`}
function heading(title,description='',actions=''){return `<div class="page-heading"><div><p class="eyebrow">Campus Ambassadors</p><h1>${h(title)}</h1>${description?`<p>${h(description)}</p>`:''}</div>${actions||`<span class="year-tag">${h(S.year?.name||'尚未建立学年')}</span>`}</div>`}
function panel(title,body,action='',cls=''){return `<section class="panel ${cls}"><div class="panel-head"><h2>${h(title)}</h2>${action}</div>${body}</section>`}
function empty(title,desc='',action=''){return `<div class="empty"><div class="empty-icon">${icon('tasks')}</div><strong>${h(title)}</strong><p>${h(desc)}</p>${action}</div>`}
function table(headers,rows,cls=''){return `<div class="table-wrap"><table class="${cls}"><thead><tr>${headers.map(x=>`<th>${h(x)}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`}
function formEnd(label){return `<div class="form-error" role="alert"></div><div class="form-footer"><button type="submit">${h(label)}</button></div>`}
const partDescriptions={
  minister:'每份部长或顾问评分先除以本部门量表满分，再取平均得分率 × 30。各部门满分不同，折算后的权重相同。',
  peer:'同部门干事互评使用100分量表，平均得分率 × 25。不评价自己。',
  reception:'个人接待次数 ÷ 当学期全体参评干事最高次数 × 20。全体均无接待时为0分。',
  meeting:'会记基础分2分 + 出勤分8分。该学期至少一次被核实为会记记录人，可得基础分2分；出勤分由负责人核实后录入。',
  training:'基础10分。无官邮请假的迟到每次扣5分，缺勤每次扣10分，最低0分。',
  volunteer:'每份申报获批记1次；1次得1分，2次得3分，3次及以上得5分。同一人同日同项目不可重复申报。'
};
function weights(){return `<div class="score-guide">${Object.keys(partLabels).map((k,i)=>`<details class="score-guide-item"><summary><span class="guide-number">0${i+1}</span><span>${partLabels[k]}</span><span class="guide-points">${partMax[k]}<small> 分</small></span><span class="disclosure-arrow" aria-hidden="true"></span></summary><div class="guide-description">${partDescriptions[k]}</div></details>`).join('')}</div><p class="guide-hint">点击任意项目，展开查看计算方式。</p>`}

function termSelector(){return `<label class="field"><span class="muted">学期</span><select id="term-select">${termOptions()}</select></label>`}
function noYear(){return empty('从建立本学年开始','先设置学年，再录入成员。新一年的任务会自动使用新名单。','<a href="#members" class="button">建立学年</a>')}
function skeleton(){root.innerHTML='<div class="loading">正在读取…</div>'}

function layout(content){
  const route=location.hash.slice(1).split('/')[0]||'dashboard';
  const items=[['dashboard','home','工作台'],['tasks','tasks','我的任务']];
  if(isAdmin()||S.user.position==='部长')items.push(['projects','check','项目完成申请']);
  if(isAdmin())items.push(['members','people','年度成员'],['manage','tasks','任务管理']);
  if(isAdmin()||['部长','顾问团'].includes(S.user.position))items.push(['reference','chart','项目表现参考']);
  if(isAdmin()||S.user.position==='部长')items.push(['meetings','meeting','每周会记']);
  if(isAdmin()||isOfficer())items.push(['volunteers','heart','志愿者申报']);
  if(isAdmin())items.push(['metrics','chart','接待与出勤']);
  items.push(['scores','chart',isAdmin()?'成绩与十佳':'我的成绩']);
  if(isAdmin())items.push(['exports','download','表格下载'],['settings','settings','年度设置']);
  root.innerHTML=`<div class="shell"><aside class="sidebar"><a class="brand" href="#dashboard"><img class="sidebar-logo" src="/static/ca-logo.png" alt="Campus Ambassadors 校园大使"><span class="workspace-label">CA · 学年绩效工作空间</span></a><div class="nav-caption">本学年工作空间</div><nav>${items.map(([id,i,label])=>`<a class="nav-item ${route===id?'active':''}" href="#${id}">${icon(i)}<span>${label}</span>${id==='tasks'&&S.tasks.some(t=>t.status!=='submitted')?`<span class="count">${S.tasks.filter(t=>t.status!=='submitted').length}</span>`:''}</a>`).join('')}</nav><div class="sidebar-bottom"><a href="#rules">${icon('book')}规则与评分机制</a><div class="local-label">本机试运行 · 数据保存在 E 盘</div></div></aside><div class="main"><header class="topbar"><button class="mobile-menu" data-action="menu" aria-label="打开导航">${icon('menu')}</button><span class="crumb">CA · 学年绩效工作空间</span><div class="profile"><span class="avatar">${h(S.user.name.slice(-1))}</span><div><strong>${h(S.user.name)}</strong><div class="role">${h(roleLabel(S.user))}</div></div><button class="ghost" data-action="password">修改密码</button><button class="ghost" data-action="logout">退出</button></div></header><main class="content">${content}</main></div></div>`;
}

function renderAuth(mode='login'){
  if(mode==='register'&&status?.setup_required)mode='setup';
  if(mode==='setup'&&!status?.setup_required)mode='register';
  const registering=['register','setup'].includes(mode);
  const titles={login:['CA · 学年绩效工作空间','My Campus, My Focus'],register:['注册账号','使用负责人预录的学校注册信息。'],setup:['注册创始者账号','创始者注册仅在本机完成。'],reset:['重设密码','使用负责人提供的24小时有效重置码。']};
  const [title,desc]=titles[mode]||titles.login;
  let inputs='';
  if(mode==='login')inputs=field('NetID 或学号','account','text','','required autocomplete="username" autocapitalize="none"')+field('密码','password','password','','required autocomplete="current-password"');
  else if(mode==='reset')inputs=field('一次性重置码','code','text','','required autocomplete="off"')+field('新密码（至少6位）','password','password','','required minlength="6" maxlength="128" autocomplete="new-password"');
  else inputs=(mode==='setup'&&!setupKey?field('注册身份密码','key','password','','required autocomplete="off"'):'')+field('学校注册姓名','name','text','','required maxlength="80" autocomplete="name"')+field('NetID（邮箱@前字符）','email_prefix','text','','required maxlength="100" autocapitalize="none" autocomplete="username"')+field('学号','student_id','text','','required maxlength="40"')+(mode==='register'?field('8位通行码','invite','text','','required minlength="8" maxlength="8" pattern="[A-Za-z2-9]{8}" autocapitalize="characters" autocomplete="off" placeholder="由绩效负责人提供"'):'')+field('自定义密码（至少6位）','password','password','','required minlength="6" maxlength="128" autocomplete="new-password"');
  if(mode!=='login')inputs+=field('再次输入密码','confirm','password','','required minlength="6" maxlength="128" autocomplete="new-password"');
  const story=registering?`<aside class="auth-story"><img class="story-logo" src="/static/ca-logo.png" alt="Campus Ambassadors 校园大使"><div class="story-copy"><p class="eyebrow">CA · 学年绩效工作空间</p><h1>每一份投入<br>都有据可循</h1><p>从项目评价到年度反馈，<br>在这里记录属于你的校园大使时光。</p><div class="registration-steps"><span>01 核对实名信息</span><span>02 ${mode==='setup'?'验证创始者身份':'填写专属通行码'}</span><span>03 设置登录密码</span></div></div><p class="auth-footer">My Campus, My Focus</p></aside>`:'';
  root.innerHTML=`<div class="auth ${registering?'auth-register':'auth-simple'}">${story}<main class="auth-main"><div class="auth-card">${!registering?'<img class="auth-logo" src="/static/ca-logo.png" alt="Campus Ambassadors 校园大使">':''}<div class="auth-heading"><h1>${title}</h1><p class="${mode==='login'?'auth-motto':''}">${desc}</p></div><form data-form="${mode}">${inputs}<div class="form-error" role="alert"></div><button type="submit">${{login:'登录',register:'注册',setup:'注册',reset:'设置新密码'}[mode]}</button></form><div class="auth-links">${mode==='login'?'<span>还没有账号？ <a href="#register">注册账号</a></span><a href="#reset">忘记密码</a>':'<a href="#login">返回登录</a>'}</div>${registering?`<p class="auth-meta">${mode==='setup'?(setupKey?'注册身份密码已由本机启动器自动验证。':'通过本机启动器打开此页，可自动带入注册身份密码。'):'通行码仅可使用一次。绩效负责人的通行码由创始者提供。'}</p>`:''}</div></main></div>`;
}

function taskRows(tasks){return tasks.map(t=>`<div class="task-row"><div class="task-symbol">${icon('tasks')}</div><div class="task-info"><strong>${h(t.title)}</strong><small>${kindLabels[t.kind]}${t.due_at?' · 截止 '+h(t.due_at):''}</small></div>${badge(t.status)}<a href="#tasks/${t.id}" class="button ${t.status==='submitted'?'secondary':''} small">${t.status==='submitted'?'查看':'填写评价'}</a></div>`).join('')}
function dashboard(){
  const pending=S.tasks.filter(t=>t.status!=='submitted');
  const admin=isAdmin();
  const stats=admin?[
    ['本学年成员',S.members.length,'人','已注册 '+S.members.filter(u=>u.registered).length+' 人','people'],
    ['评价任务',S.all_tasks?.filter(t=>t.status==='submitted').length||0,' / '+(S.all_tasks?.length||0),'已提交 / 全部任务','tasks'],
    ['待审批申报',S.volunteers.filter(v=>v.status==='pending').length,'份','审批通过后计入志愿次数','heart'],
    ['待核实会记',S.meetings.filter(m=>!m.reviewed).length,'份','核实实际记录人','meeting']
  ]:[['我的待办',pending.length,'份','按任务要求填写并提交','tasks'],['已提交评价',S.tasks.length-pending.length,'份','已保存于本学年','check'],['志愿记录',S.volunteers.filter(v=>v.status==='approved').length,'次','本学年已通过申报','heart'],['本学年成绩',S.results[0]?number(S.results[0].total):'—',S.results[0]?'分':'','负责人发布后可查看','chart']];
  let body=heading('工作台',`${S.user.name}，${admin?'这里是本学年的绩效进度。':'从待办开始，完成本学年的记录与评价。'}`);
  body+=S.notifications.map(n=>`<div class="notice"><strong>${h(n.title)}</strong><p>${h(n.body)}</p><a href="#scores">查看成绩汇总</a></div>`).join('');
  if(admin&&S.project_requests.some(p=>p.status==='pending'))body+=`<div class="notice"><strong>${S.project_requests.filter(p=>p.status==='pending').length} 份项目完成申请待审核</strong><p>审核通过后，系统会向项目 mentor 和 mentee 分发评价任务。</p><a href="#projects">核对项目完成申请</a></div>`;
  body+=`<div class="stats">${stats.map(([label,value,unit,note,i])=>`<div class="stat"><div class="stat-label">${label}${icon(i)}</div><div class="stat-value">${h(value)}<small>${h(unit)}</small></div><div class="stat-note">${h(note)}</div></div>`).join('')}</div>`;
  let left=panel('我的待办',pending.length?taskRows(pending.slice(0,5)):empty('当前没有待办',S.year?'新任务发布后会出现在这里。':'负责人建立学年并录入名单后，即可发布任务。'),'<a href="#tasks" class="note">全部任务</a>');
  if(S.user.position==='部长')left+=panel('项目结束后',`<div class="panel-body"><p class="note">提交活动名称及 mentor、mentee 名单。负责人审核通过后，系统自动分发评价任务。同一时间只可有一份待审申请。</p><a class="button secondary" href="#projects">提交项目完成申请</a></div>`);
  if(admin){left+=panel('本学年安排',`<div class="panel-body"><ol class="checklist"><li><span class="step-num">01</span><div><strong>建立学年并核对成员名单</strong><p>${S.year?`${h(S.year.name)} · 已录入 ${S.members.length} 人`:'从新的学年开始，所有评价任务使用新的实名名单。'}</p><a class="note" href="#members">管理年度成员</a></div></li><li><span class="step-num">02</span><div><strong>发布项目评价与期末任务</strong><p>按 mentor、mentee 生成项目任务，按部门生成期末评分。</p><a class="note" href="#manage">进入任务管理</a></div></li><li><span class="step-num">03</span><div><strong>核对记录，发布年度反馈</strong><p>资料齐全后系统会通知你核对十佳大使名单。</p><a class="note" href="#scores">查看汇总进度</a></div></li></ol></div>`)}
  const right=panel('100 分如何组成',`<div class="panel-body">${weights()}<p class="note">项目 A / B+ / B− / F / P 等级供部长参考，不直接折算分数。</p><a href="#rules" class="note">完整评分机制</a></div>`)+panel('学年状态',`<div class="panel-body"><span class="badge ${S.year?.status==='published'?'green':'amber'}">${S.year?.status==='published'?'成绩已发布':S.year?'进行中':'尚未开始'}</span><p class="note">${S.year?.status==='published'?'成绩已锁定。归档后仅保留干事姓名和最终分数。':'评价提交后锁定，需要修改时请联系绩效负责人。'}</p>${S.terms.map(t=>`<div class="weight-label"><span>${h(t.name)}</span><span>${t.weight==null?'权重待设置':t.weight+'%'}</span></div>`).join('')}</div>`);
  layout(body+`<div class="grid-main"><div>${left}</div><div>${right}</div></div>`);
}

function tasksPage(){
  const list=S.tasks.filter(t=>tab==='all'||(tab==='submitted'?t.status==='submitted':t.status!=='submitted'));
  layout(heading('我的任务','草稿自动保存，也可手动保存。完成全部评价后再提交。')+`<div class="toolbar"><div class="tabs">${[['all','全部任务'],['pending','待完成'],['submitted','已提交']].map(([id,label])=>`<button data-action="task-tab" data-value="${id}" class="${tab===id?'active':''}">${label}</button>`).join('')}</div></div>`+panel('评价清单',list.length?taskRows(list):empty('这里还没有任务','任务将由创始者或绩效负责人发布。')));
}
async function taskPage(id){
  task=await api('/api/tasks/'+id); dirty=false;
  const readonly=task.status==='submitted'||task.assignee_id!==S.user.id||S.year.status!=='active';
  let body=heading(task.title,kindLabels[task.kind],'<a class="button secondary" href="#tasks">返回任务</a>');
  if(task.kind==='minister')body+=`<div class="section-note">请结合本部门标准与项目表现记录评分。原始分自动按本部门满分折算为30分。<a href="#reference">查看项目表现参考</a></div>`;
  else if(task.kind.startsWith('activity'))body+='<div class="section-note">A 优秀 · B+ 良好 · B− 合格 · F 较差。P 表示不了解（仅普通成员互评可选）。评为 F 时，请写明具体原因。</div>';
  body+=`<form data-form="evaluation" id="evaluation">${task.targets.map(u=>{
    const a=task.answers[u.id]||{scores:{},comment:''};
    return `<section class="score-target"><header class="score-target-head"><div><h2>${h(u.name)}</h2><span>${h(u.department)}${u.max?' · 原始满分 '+u.max:''}</span></div>${badge(task.status)}</header>${u.fields.map(f=>`<div class="score-field"><div><strong>${h(f.label)}</strong>${f.hint?`<p>${h(f.hint)}</p>`:''}${f.bands?.length?`<details><summary>查看评分标准</summary><div class="bands">${f.bands.map(b=>`<p>${b.range?`<b>${h(b.range)}：</b>`:''}${h(b.text)}</p>`).join('')}</div></details>`:''}</div><label class="field"><span class="note">${f.max?'得分 / '+f.max:'等级'}</span>${f.max?`<input aria-label="${h(u.name+' '+f.label)}" name="${u.id}__${f.id}" type="number" min="0" max="${f.max}" step="0.1" value="${h(a.scores[f.id]??'')}" ${readonly?'disabled':''}>`:`<select aria-label="${h(u.name+' '+f.label)}" name="${u.id}__${f.id}" ${readonly?'disabled':''}><option value="">选择等级</option>${(task.kind==='activity_mentor'?['A','B+','B-','F']:['A','B+','B-','F','P']).map(v=>`<option value="${v}" ${a.scores[f.id]===v?'selected':''}>${v==='B-'?'B−':v}</option>`).join('')}</select>`}</label></div>`).join('')}<div class="panel-body"><label class="field"><span>文字评价${task.kind.startsWith('activity')?' / F 等级原因':''}</span><textarea name="comment_${u.id}" maxlength="2000" placeholder="结合具体经历给出反馈" ${readonly?'disabled':''}>${h(a.comment)}</textarea></label></div></section>`;
  }).join('')}<div class="form-error" role="alert"></div>${!readonly?`<div class="sticky-actions"><span id="save-status" class="saved">${task.saved_at?'上次保存 '+h(task.saved_at.slice(0,16).replace('T',' ')):'填写后会自动保存草稿'}</span><div class="actions"><button type="button" class="secondary" data-action="save-task">手动保存</button><button type="submit">确认提交评价</button></div></div>`:'<div class="section-note">已提交的评价已锁定。如需修改，请联系绩效负责人重新开放任务。</div>'}</form>`;
  layout(body);
}

function membersPage(){
  if(!S.year){
    let body=heading('年度成员','创始者或获任命的绩效负责人均可自主建立学年。');
    if(S.user.role==='founder'){
      const m=S.incoming_manager;
      if(m?.registered)body+=panel('新学年绩效负责人',`<div class="panel-body"><p>${h(m.name)} 已注册，可登录后自主建立学年。</p><button class="secondary small" data-action="credential" data-id="${m.id}" data-kind="reset">发放密码重置码</button></div>`);
      else body+=panel('先邀请新学年绩效负责人',`<div class="panel-body"><p class="note">你先任命负责人并发放通行码，ta 注册后即可自行建立学年、录入名单。${m?'重新生成会覆盖尚未注册的负责人信息，旧通行码失效。':''}</p><form data-form="incoming-manager"><div class="form-grid">${field('学校注册姓名','name','text',m?.name||'','required')}${field('NetID（邮箱@前字符）','email_prefix','text',m?.email_prefix||'','required')}${field('学号','student_id','text',m?.student_id||'','required')}${selectField('所属部门','department',options(S.departments.map(name=>({id:name,name})),m?.department||''))}</div>${formEnd(m?'更新负责人并生成新通行码':'任命并生成8位通行码')}</form></div>`);
    }
    body+=panel('建立学年',`<div class="panel-body"><form data-form="year">${field('学年名称','name','text','','required placeholder="例如：2026–2027 学年" maxlength="50"')}${formEnd('建立学年')}</form></div>`);
    layout(body);return;
  }
  let body=heading('年度成员','先录入实名信息，再向成员发放8位通行码。部长和顾问团共同承担本部门期末评价。');
  body+=panel('添加成员',`<div class="panel-body"><form data-form="member"><div class="form-grid three">${field('学校注册姓名','name','text','','required')}${field('NetID（不含 @）','email_prefix','text','','required')}${field('学号','student_id','text','','required')}${selectField('所属部门','department',options(S.departments.map(name=>({id:name,name}))))}${selectField('成员身份','position',options(S.positions.map(name=>({id:name,name}))))}</div>${formEnd('录入并生成通行码')}</form><details><summary>批量粘贴成员名单</summary><form data-form="bulk-members" class="mt"><label class="field"><span>每行：姓名、NetID、学号、部门、身份（用逗号或制表符分隔）</span><textarea name="rows" required placeholder="请粘贴新学年的真实名单。部门使用完整名称，身份为干事、部长或顾问团。"></textarea></label>${formEnd('批量录入')}</form></details></div>`);
  body+=panel(`本学年名单 · ${S.members.length} 人`,S.members.length?table(['姓名 / 学号','部门','身份','账号','操作'],S.members.map(u=>`<tr><td><strong>${h(u.name)}</strong><br><small class="muted">${h(u.student_id)}</small></td><td>${h(u.department)}</td><td>${h(u.position)}${u.role==='manager'?'<br><span class="badge green">绩效负责人</span>':''}</td><td>${badge(u.registered?'submitted':'pending')}<br><small class="muted">${h(u.email_prefix)}</small></td><td><div class="table-actions"><button class="ghost small" data-action="edit-member" data-id="${u.id}">修改</button>${u.role!=='manager'||S.user.role==='founder'?`<button class="ghost small" data-action="credential" data-id="${u.id}" data-kind="${u.registered?'reset':'invite'}">${u.registered?'重置密码':'新通行码'}</button>`:''}${S.user.role==='founder'&&u.position==='干事'&&u.role!=='manager'?`<button class="ghost small" data-action="appoint" data-id="${u.id}">任命负责人</button>`:''}</div></td></tr>`)):empty('还没有年度成员','添加成员后，网站将按实际人数生成评价表。'));
  layout(body);
}

function managePage(){
  if(!S.year){layout(heading('任务管理')+noYear());return}
  const officers=S.directory.filter(u=>u.position==='干事');
  let body=heading('任务管理','项目结束后发布等级评价；期末按部门自动分发数值评分。');
  body+=panel('发布活动评价',`<div class="panel-body"><form data-form="activity"><div class="form-grid">${field('活动名称','title','text','','required maxlength="120"')}${selectField('所属学期','term_id',termOptions())}${selectField('项目 mentor','mentor_id',options(officers))}${field('截止日期（可选）','due_at','date')}<label class="field full"><span>项目 mentee（互评包含 mentor，自动排除自评）</span><div class="checkbox-list">${officers.map(u=>`<label class="check-label"><input type="checkbox" name="mentees" value="${u.id}"><span>${h(u.name)}<br><small>${h(u.department)}</small></span></label>`).join('')||'<span class="note">请先录入干事名单</span>'}</div></label></div>${formEnd('发布活动评价任务')}</form></div>`);
  body+=panel('期末任务',`<div class="panel-body"><p class="note">每名部长 / 顾问评价本部门全部干事，每名干事评价同部门其他干事。发布日期可在年度设置中配置。</p>${S.terms.map(t=>`<div class="task-row"><div class="task-info"><strong>${h(t.name)}</strong><small>${t.open_at?'自动发布：'+h(t.open_at):'尚未设置自动发布日期'}${t.due_at?' · 截止 '+h(t.due_at):''}</small></div>${t.dispatched?badge('submitted'):`<button class="secondary small" data-action="dispatch" data-id="${t.id}">现在发布</button>`}</div>`).join('')}</div>`);
  body+=panel('任务完成进度',S.all_tasks.length?table(['任务','填写人','类型','状态','操作'],S.all_tasks.map(t=>`<tr><td>${h(t.title)}</td><td class="nowrap">${h(memberName(t.assignee_id))}</td><td class="nowrap">${kindLabels[t.kind]}</td><td>${badge(t.status)}</td><td><a href="#tasks/${t.id}">查看</a>${t.status==='submitted'?` <button class="ghost small" data-action="reopen" data-id="${t.id}">重新开放</button>`:''}</td></tr>`)):empty('还没有发布任务'));
  layout(body);
}

function projectsPage(){
  if(!S.year){layout(heading('项目完成申请')+noYear());return}
  const pending=S.project_requests.find(p=>p.requester_id===S.user.id&&p.status==='pending');
  const officers=S.directory.filter(u=>u.position==='干事');
  let body=heading('项目完成申请','部长提交项目完成情况，经绩效负责人审核通过后，自动分发 mentor 与 mentee 评价任务。');
  if(S.user.position==='部长'){
    if(pending)body+=`<div class="section-note ${pending.reason?'warning':''}">你已有一份待审申请。下方提交会覆盖该申请，不会创建第二份。${pending.reason?'<br>退回修改说明：'+h(pending.reason):''}</div>`;
    body+=panel(pending?'修改当前待审申请':'提交项目完成申请',`<div class="panel-body"><form data-form="project-request"><div class="form-grid">${field('活动名称','title','text',pending?.title||'','required maxlength="120"')}${selectField('所属学期','term_id',termOptions(pending?.term_id||termId))}${selectField('项目 mentor','mentor_id',options(officers,pending?.mentor_id||''))}${field('评价截止日期（可选）','due_at','date',pending?.due_at||'')}<div class="field full"><span>项目 mentee</span><div class="checkbox-list">${officers.map(u=>`<label class="check-label"><input type="checkbox" name="mentees" value="${u.id}" ${pending?.mentee_ids.includes(u.id)?'checked':''} ${pending?.mentor_id===u.id?'disabled':''}><span>${h(u.name)}<br><small>${h(u.department)}</small></span></label>`).join('')||'<span class="note">当前名单暂无干事</span>'}</div></div></div><input type="hidden" name="revision" value="${pending?.revision||0}">${formEnd(pending?'覆盖当前待审申请':'提交完成申请')}</form></div>`);
  }
  body+=panel(isAdmin()?'所有项目完成申请':'我的申请记录',S.project_requests.length?table(['活动 / 学期','申请部长','参与人员','状态','审核'],S.project_requests.map(p=>`<tr><td><strong>${h(p.title)}</strong><br><small class="muted">${h(S.terms.find(t=>t.id===p.term_id)?.name||'')}</small></td><td>${h(p.requester_name)}<br><small class="muted">${h(p.department)}</small></td><td>mentor：${h(memberName(p.mentor_id))}<details><summary>${p.mentee_ids.length} 名 mentee</summary><p>${p.mentee_ids.map(id=>h(memberName(id))).join('、')}</p></details></td><td>${p.status==='approved'?'<span class="badge green">已通过并分发</span>':`<span class="badge amber">${p.reason?'待修改':'待审核'}</span>`}<br><small class="muted">第 ${p.revision} 版</small></td><td>${p.status==='pending'&&isAdmin()?`<div class="actions"><button class="small secondary" data-action="project-approve" data-id="${p.id}">通过并分发</button><button class="small ghost" data-action="project-return" data-id="${p.id}">退回修改</button></div>`:h(p.reason||'—')}</td></tr>`)):empty('暂无项目完成申请','项目结束后由部长提交，审核通过前不会生成干事评价任务。'));
  layout(body);
}

async function referencePage(){
  if(!S.year){layout(heading('项目表现参考')+noYear());return}
  const r=await api('/api/reference?term_id='+termId);
  layout(heading('项目表现参考','只汇总已提交的活动评价。等级数量代表评价条目数，不代表活动次数。')+`<div class="toolbar">${termSelector()}${isAdmin()?'<a class="button secondary small" href="/api/export/reference">下载参考表</a>':''}</div>`+panel('等级汇总',r.rows.length?table(['成员','部门','A','B+','B−','F','P','项目记录'],r.rows.map(u=>`<tr><td class="nowrap"><strong>${h(u.name)}</strong></td><td>${h(u.department)}</td>${['A','B+','B-','F','P'].map(g=>`<td class="numeric">${u.totals[g]}</td>`).join('')}<td>${Object.values(u.activities).map(a=>`<details><summary>${h(a.title)}</summary><p>${['A','B+','B-','F','P'].filter(g=>a.counts[g]).map(g=>a.counts[g]+g).join(' · ')}</p>${a.reasons.map(r=>`<p class="wrap">F 原因：${h(r)}</p>`).join('')}</details>`).join('')||'<span class="muted">暂无记录</span>'}</td></tr>`)):empty('暂无项目评价')));
}

function meetingsPage(){
  if(!S.year){layout(heading('每周会记')+noYear());return}
  let body=heading('每周会记','每部门每周保留一份文件。本周新文件会替换旧文件，替换后需重新核实记录人。');
  if(S.user.position==='部长')body+=panel('提交本周会记',`<div class="panel-body"><form data-form="meeting"><div class="form-grid">${selectField('所属学期','term_id',termOptions())}<label class="field"><span>会记文件</span><input type="file" name="file" required accept=".pdf,.docx,.png,.jpg,.jpeg,.webp"><small>最多15 MB，支持 DOCX、PDF 和图片</small></label></div>${formEnd('上传本周会记')}</form></div>`);
  body+=panel('会记记录',S.meetings.length?table(['周次','部门','会记文件','实际记录人','核实状态'],S.meetings.map(m=>`<tr><td class="nowrap">${h(m.week)}</td><td>${h(m.department)}</td><td><a href="/api/files/${m.file_id}">${h(m.filename)}</a><br><small class="muted">上传人：${h(m.uploader_name)}</small></td><td>${isAdmin()?`<form data-form="review-meeting" data-id="${m.id}"><div class="actions"><select name="recorder_id" aria-label="${h(m.week+' '+m.department)}的记录人" required>${options(S.directory.filter(u=>u.department===m.department&&u.position==='干事'),m.recorder_id)}</select><button class="small secondary" type="submit">确认记录人</button></div><div class="form-error"></div></form>`:h(m.recorder_name||'待核实')}</td><td>${badge(m.reviewed?'submitted':'pending')}</td></tr>`)):empty('还没有会记','部长上传后，绩效负责人可以下载查阅并确认记录人。'));
  body+='<p class="note">已核实承担过会记的干事，自动取得所属学期的2分会记基础分。例会出勤的8分另由负责人核对录入。</p>';
  layout(body);
}

function volunteersPage(){
  if(!S.year){layout(heading('志愿者申报')+noYear());return}
  let body=heading(isAdmin()?'志愿者申报与审批':'志愿者申报','每次审批通过计为1次志愿记录。1次得1分，2次得3分，3次及以上得5分。');
  if(isOfficer())body+=panel('新增申报',`<div class="panel-body"><form data-form="volunteer"><div class="form-grid">${field('项目名称','project','text','','required maxlength="120"')}${field('活动日期','event_date','date','','required')}${selectField('所属学期','term_id',termOptions())}<label class="field"><span>证明文件</span><input type="file" name="file" required accept=".pdf,.docx,.png,.jpg,.jpeg,.webp"><small>最多15 MB，可上传活动证明或截图</small></label><label class="field full"><span>额外描述</span><textarea name="description" maxlength="2000" placeholder="说明你承担的工作及证明材料内容"></textarea></label></div>${formEnd('提交志愿者申报')}</form></div>`);
  body+=panel('申报记录',S.volunteers.length?table(isAdmin()?['申报人','项目 / 时间','证明材料','状态','审批']:['项目 / 时间','证明材料','状态','审批反馈'],S.volunteers.map(v=>`<tr>${isAdmin()?`<td><strong>${h(v.name)}</strong><br><small class="muted">${h(v.department)}</small></td>`:''}<td><strong>${h(v.project)}</strong><br><small class="muted">${h(v.event_date)}</small>${v.description?`<details><summary>申报说明</summary><p class="wrap">${h(v.description)}</p></details>`:''}</td><td><a href="/api/files/${v.file_id}">${h(v.filename)}</a></td><td>${badge(v.status)}</td><td>${isAdmin()?`<div class="actions"><button class="small secondary" data-action="volunteer-approve" data-id="${v.id}">通过</button><button class="small ghost" data-action="volunteer-reject" data-id="${v.id}">不通过</button></div>`:h(v.reason||'—')}</td></tr>`)):empty('暂无志愿者申报','上传证明并提交申报，负责人审核后会更新记录。'));
  layout(body);
}

function metricsPage(){
  if(!S.year){layout(heading('接待与出勤')+noYear());return}
  const rows=S.directory.filter(u=>u.position==='干事');
  const values=Object.fromEntries((S.metrics||[]).filter(m=>m.term_id===termId).map(m=>[m.user_id,m]));
  layout(heading('接待与出勤','逐人核对接待次数、例会出勤分和内培记录后保存。')+`<div class="toolbar">${termSelector()}</div><div class="section-note warning">例会出勤的8分尚无统一扣分公式，由负责人按已确认规则录入。内培只填写“无官邮请假”的迟到、缺勤次数。空白不视为已确认的0分。</div>`+panel('学期记录',`<form data-form="metrics"><input type="hidden" name="term_id" value="${termId}">${table(['成员','接待次数','例会出勤分 / 8','内培迟到','内培缺勤','备注','状态'],rows.map(u=>{const m={...(values[u.id]||{})};for(const c of S.cleared_modules||[]){if(c.user_id!==u.id||c.term_id!==termId)continue;for(const key of {reception:['receptions'],meeting:['attendance'],training:['training_late','training_absent']}[c.module]||[])m[key]=''}return `<tr><td><strong>${h(u.name)}</strong><br><small class="muted">${h(u.department)}</small></td>${[['receptions',0,10000],['attendance',0,8],['training_late',0,100],['training_absent',0,100]].map(([k,min,max])=>`<td><input aria-label="${h(u.name+' '+k)}" type="number" name="${k}__${u.id}" value="${h(m[k]??'')}" min="${min}" max="${max}" step="${k==='attendance'?'0.1':'1'}" required></td>`).join('')}<td><input aria-label="${h(u.name)}备注" name="note__${u.id}" value="${h(m.note||'')}" maxlength="1000"></td><td>${badge(m.confirmed?'submitted':'pending')}</td></tr>`}),'metric-table')}<div class="panel-body">${formEnd('保存并确认本学期记录')}</div></form>`));
}

async function scoresPage(){
  if(!S.year){layout(heading('成绩与反馈')+noYear());return}
  if(!isAdmin()){
    const r=S.results[0];
    if(!r){layout(heading('我的成绩','年终成绩由绩效负责人核对后统一发布。')+panel('年终反馈',empty('成绩尚未发布','你可以先完成待办任务，提交志愿者证明。')));return}
    layout(heading('我的成绩',S.year.name)+`<div class="stats"><div class="stat"><div class="stat-label">年终总分</div><div class="score-big">${number(r.total)}<small> /100</small></div></div><div class="stat"><div class="stat-label">个人排名</div><div class="stat-value">${r.rank}<small>名</small></div></div><div class="stat"><div class="stat-label">十佳大使</div><div class="stat-value">${r.award?'获评':'—'}</div></div><div class="stat"><div class="stat-label">聘书分数条件</div><div class="stat-value">${r.total>=65?'达标':'未达标'}</div></div></div>`+r.details.map(d=>panel(d.term,`<div class="panel-body"><p class="note">学期总分 ${number(d.total)} · 年终权重 ${d.weight}%</p><div class="score-breakdown">${Object.keys(partLabels).map(k=>`<div class="score-part"><strong>${number(d.parts[k])} <small>/ ${partMax[k]}</small></strong><span>${partLabels[k]}</span></div>`).join('')}</div><div class="divider"></div>${d.feedback.length?d.feedback.map(f=>`<div class="feedback-item"><small>${f.source}</small><p>${h(f.text)}</p></div>`).join(''):'<p class="note">本学期暂无文字反馈。</p>'}</div>`)).join(''));return;
  }
  const r=await api('/api/scores');
  let body=heading('成绩与十佳','各部门部长评分按得分率折算。名额按每部门1–3名选择，影响入选的同分者全部获评。');
  if(S.year.status==='published')body+='<div class="notice"><strong>本学年成绩已发布</strong><p>干事可查看本人反馈。所有评分和记录已锁定。</p><button class="secondary small mt" data-action="unpublish">撤回发布并开放修改</button></div>';
  else if(r.ready)body+='<div class="notice"><strong>十佳大使：本学年资料已收齐</strong><p>请核对下方分数及候选名单，确认后统一发布。</p><button class="mt" data-action="publish">发布本学年成绩</button></div>';
  else body+=panel('发布前还需完成',`<div class="panel-body"><ul class="bulletless">${r.blockers.map(b=>`<li>${h(b)}</li>`).join('')}</ul></div>`,`<span class="badge amber">${r.progress.submitted} / ${r.progress.total} 份评价已提交</span>`);
  body+=panel('年终成绩'+(r.ready?'':'预览'),r.annual.length?table(['排名','姓名','部门','总分 / 100','十佳大使'],r.annual.map(u=>`<tr><td>${u.rank||'—'}</td><td><strong>${h(u.name)}</strong></td><td>${h(u.department)}</td><td class="numeric"><strong>${number(u.total)}</strong></td><td>${r.ready?(u.award?'<span class="badge green">候选 / 获评</span>':'—'):'待资料齐全'}</td></tr>`)):empty('年终总分尚不可计算','两学期权重与每个人的评分、接待及出勤资料齐全后显示。'));
  const clearedVol=(S.cleared_modules||[]).filter(c=>c.module==='volunteer');
  if(clearedVol.length)body+=panel('清理后待核实的志愿记录',`<div class="panel-body">${clearedVol.map(c=>`<div class="task-row"><span>${h(memberName(c.user_id))} · ${h(S.terms.find(t=>t.id===c.term_id)?.name)}</span><button class="secondary small" data-action="confirm-empty-volunteer" data-id="${c.user_id}" data-term="${c.term_id}">确认没有志愿记录（0分）</button></div>`).join('')}</div>`);
  body+=r.terms.map(t=>panel(t.name+` · 年终权重 ${t.weight==null?'待设置':t.weight+'%'}`,table(['姓名',...Object.keys(partLabels).map(k=>partLabels[k]),'学期总分'],t.rows.map(u=>`<tr><td><strong>${h(u.name)}</strong></td>${Object.keys(partLabels).map(k=>`<td class="numeric">${number(u.parts[k])}</td>`).join('')}<td class="numeric"><strong>${number(u.total)}</strong></td></tr>`)))).join('');
  body+='<p class="note">分数计算保留4位小数，并按显示精度判定同分。没有接待记录时，接待项为0分。没有评价人的情况会阻止发布，不会默认为满分。</p>';
  layout(body);
}

function exportsPage(){
  const cards=[['roster','年度成员名单','当前学年的实名名单、身份、部门和账号激活状态。'],['reference','部长打分参考表','按学期、成员、活动汇总 A / B+ / B− / F / P 等级。'],['evaluations','已提交评价表','项目互评、mentor 评价、部长评分及部门互评分表。'],['feedback','干事 Feedback','每学期六项分数、文字反馈与年终成绩。'],['tasks','任务完成进度','填写人、提交状态与截止日期。'],['archive','往届最终成绩','只保留学年、干事姓名和最终分数。']];
  layout(heading('表格下载','下载权限仅向创始者和绩效负责人开放。表格按实际人数生成，不包含往届姓名或旧分数。')+`<div class="export-grid">${cards.map(([id,title,desc])=>`<section class="export-card">${icon('download')}<h2>${title}</h2><p>${desc}</p><a class="button secondary small" href="/api/export/${id}">下载 Excel</a></section>`).join('')}</div>`);
}

function cleanupPanel(){
  if(S.user.role!=='founder')return '';
  let personal='';
  if(S.year&&S.year.status==='active')personal=`<h3>清理个人评分模块</h3><p class="note">仅清理所选成员在所选学期的一项记录。部长评分和互评清理后，会单独向原评价人发出该成员的补评任务。</p><form data-form="cleanup-preview"><div class="form-grid three">${selectField('成员','user_id',options(S.directory.filter(u=>u.position==='干事')))}${selectField('学期','term_id',termOptions())}${selectField('评分模块','module',options(Object.entries(partLabels).map(([id,name])=>({id,name}))))}</div>${formEnd('查看清理范围')}</form><div class="divider"></div>`;
  else if(S.year)personal='<p class="note">本学年成绩已发布。清理个人模块前，请先在“成绩与十佳”撤回发布。</p>';
  return panel('记录清理 · 仅创始者',`<div class="panel-body">${personal}<h3>清除所有记录</h3><p class="note">删除所有学年、成员账号、任务、评分、申报、附件和往届最终成绩。仅保留你的创始者账号。内测结束后可在这里清空测试记录；此操作无法撤销。</p><button class="danger" data-action="cleanup-all">清除所有记录</button></div>`,'','danger-zone');
}
function settingsPage(){
  let body=heading('年度设置','绩效负责人管理日常规则和任务；记录清理与归档由创始者掌握。');
  if(!S.year){layout(body+noYear()+cleanupPanel());return}
  const setting=S.year.settings;
  const archiveSetting=S.user.role==='founder'?`<div class="divider"></div><div class="form-grid">${field('自动归档日期（仅创始者设置）','archive_at','date',S.year.archive_at||'')}<p class="note">仅你可授权自动归档。到期且成绩已发布时删除年度明细，仅保留姓名及最终分数。${S.year.archive_at&&!S.year.archive_authorized_by?'原归档计划尚未授权，请重新保存日期后生效。':''}</p></div>`:'';
  body+=panel('评分与时间安排',`<div class="panel-body"><form data-form="settings"><div class="form-grid">${field('学校邮箱域名','email_domain','text',setting.email_domain,'required')}<div class="field"><span>注册验证</span><p class="note">三项实名信息与8位通行码均须匹配。绩效负责人的通行码由创始者发放。</p></div></div>${S.terms.map(t=>`<div class="divider"></div><h3>${h(t.name)}</h3><div class="form-grid three">${field('年终权重（%）','weight_'+t.id,'number',t.weight??'','required min="0" max="100" step="0.1"')}${field('期末任务自动发布日期','open_'+t.id,'date',t.open_at||'')}${field('期末任务截止日期','due_'+t.id,'date',t.due_at||'')}</div>`).join('')}${archiveSetting}${formEnd('保存年度设置')}</form></div>`);
  if(S.user.role==='founder')body+=panel('年度归档 · 保留最终成绩',`<div class="panel-body"><p class="note">先发布成绩，再归档。归档会删除年度成员账号和明细，保留姓名及最终分数。之后由你邀请新负责人，新负责人可自行建立学年。</p><button class="danger" data-action="archive">归档并删除本学年详细资料</button></div>`,'','danger-zone');
  body+=cleanupPanel();
  body+=panel('往届最终成绩',S.archives.length?table(['学年','姓名','最终分数'],S.archives.map(a=>`<tr><td>${h(a.year_name)}</td><td>${h(a.name)}</td><td>${number(a.final_score)}</td></tr>`)):empty('暂无往届归档'));
  body+='<button class="secondary" data-action="audit">查看本学年操作记录</button>';
  layout(body);
}

function rulesContent(){
  const sections=[
    ['考核对象与可见范围','绩效面向本学年的大一干事，包含兼任绩效负责人的干事。创始者与绩效负责人可以查看本学年全部数据。部长、顾问和干事填写各自的任务；成绩发布后，干事可查看本人的汇总分数与文字反馈，无法查看他人的原始评价。'],
    ['项目申请与活动互评','部长提交活动名称、mentor 和 mentee 名单；同一部长同时只可有一份待审申请，审核前可覆盖修改，退回后仍在原申请上修改。审核通过后，系统自动向参与者分发表格。mentor 对 mentee 作综合等级评价；mentee 从四个方面评价其他参与者（含 mentor），不评价自己。A 为优秀，B+ 为良好，B− 为合格，F 为较差，P 为不了解。F 须说明原因，P 仅供普通互评使用。等级记录供期末部长参考，不直接计入总分。'],
    ['保存、提交与会记','填写时自动保存草稿，也可手动保存。提交后锁定，修改须联系负责人重新开放。每部门每周会记保留一个文件，新文件替换当周旧文件后，须重新核实记录人。附件单个最多15 MB。Excel 导出仅向创始者和绩效负责人开放。'],
    ['年终评选与同分处理','上下学期按年度设置中的权重合成。评价未齐或记录未确认时不能发布成绩。总分保留4位小数，并按此精度判定同分。十佳大使原则上每部门至少1名、最多3名；影响入选的同分者全部获评，总人数可超过10人。65分为聘书的绩效分数条件。'],
    ['学年归档与信息保留','成绩发布并归档后，删除本学年的账号身份信息、原始评分、会记和证明材料，仅按学年保留干事姓名与最终分数。创始者任命新负责人后，新负责人也可自行建立学年。记录清理与自动归档授权仅限创始者。']
  ];
  return `<div class="rules-section"><div class="rules-intro"><span class="eyebrow">CA · PERFORMANCE GUIDE</span><h3>每一份投入，都有据可循</h3><p>了解评价如何记录，以及学期成绩如何组成。</p></div><div class="guide-title"><h3>学期评分构成</h3><span>合计 <strong>100</strong> 分</span></div>${weights()}<h3 class="rules-subtitle">使用规则</h3><div class="rules-accordions">${sections.map(([title,body])=>`<details class="rule-detail"><summary>${h(title)}<span class="disclosure-arrow" aria-hidden="true"></span></summary><p>${h(body)}</p></details>`).join('')}</div></div>`;
}

function showModal(title,body,footer='<button data-action="close-modal">关闭</button>'){
  modal.innerHTML=`<div class="modal-head"><h2>${h(title)}</h2></div><div class="modal-body">${body}</div><div class="modal-footer">${footer}</div>`;
  if(!modal.open)modal.showModal();
}
function showRules(first=false){if(!S)return;showModal(first?'首次使用：请了解评分机制':'规则与评分机制',rulesContent(),`<button data-action="${S?'accept-rules':'close-modal'}">${first?'我已了解，进入工作空间':'关闭'}</button>`)}
function showInvitations(rows){
  invitations=rows;
  showModal('通行码已生成',`<p class="note">请分别交给对应成员。明文通行码仅在这里显示，关闭后可重新生成；重新生成会使旧码失效。</p>${table(['姓名','学号','8位通行码'],rows.map(u=>`<tr><td>${h(u.name)}</td><td>${h(u.student_id)}</td><td><code>${h(u.invite)}</code></td></tr>`))}`,'<button class="secondary" data-action="copy-invites">复制名单与通行码</button><button data-action="close-modal">已保存，关闭</button>');
}
async function refresh(route){
  S=await api('/api/state');
  if(!S.terms.some(t=>t.id===termId))termId=S.terms[0]?.id||'';
  if(route&&location.hash!==route){location.hash=route;return}
  await renderRoute();
}
async function renderRoute(){
  const route=location.hash.slice(1)||'dashboard';
  if(!S){if(modal.open)modal.close();renderAuth(['register','reset','setup'].includes(route)?route:'login');return}
  if(route==='rules'||route==='rules-public'){dashboard();showRules();return}
  const adminRoutes=['members','manage','metrics','exports','settings'];
  const allowedExtra={projects:isAdmin()||S.user.position==='部长',reference:isAdmin()||['部长','顾问团'].includes(S.user.position),meetings:isAdmin()||S.user.position==='部长',volunteers:isAdmin()||isOfficer()};
  if((adminRoutes.includes(route)&&!isAdmin())||allowedExtra[route]===false){dashboard();toast('当前身份无权访问此页面',true);return}
  if(route.startsWith('tasks/')){await taskPage(route.split('/')[1]);return}
  task=null;
  switch(route){
    case 'tasks':tasksPage();break;
    case 'members':membersPage();break;
    case 'manage':managePage();break;
    case 'projects':projectsPage();break;
    case 'reference':await referencePage();break;
    case 'meetings':meetingsPage();break;
    case 'volunteers':volunteersPage();break;
    case 'metrics':metricsPage();break;
    case 'scores':await scoresPage();break;
    case 'exports':exportsPage();break;
    case 'settings':settingsPage();break;
    default:dashboard();
  }
}
function collectAnswers(){
  const form=document.querySelector('#evaluation');if(!form||!task)return null;
  const values=new FormData(form),answers={};
  for(const target of task.targets){
    const scores={};
    for(const f of target.fields){const v=values.get(`${target.id}__${f.id}`);if(v!==null&&v!=='')scores[f.id]=f.max?Number(v):v}
    answers[target.id]={scores,comment:values.get('comment_'+target.id)||''};
  }
  return answers;
}
async function persist(submit=false){
  clearTimeout(saveTimer);
  const answers=collectAnswers();if(!answers||!task)return;
  const current=task;
  const generation=editGeneration;
  savePromise=savePromise.catch(()=>{}).then(async()=>{
    const label=document.querySelector('#save-status');if(label)label.textContent=submit?'正在提交…':'正在保存…';
    const r=await post('/api/tasks/'+current.id,{answers,version:current.version,submit});
    current.version=r.version;current.answers=answers;dirty=editGeneration!==generation;
    if(label)label.textContent=dirty?'较早修改已保存，正在等待保存最新内容':'已保存 '+r.saved_at.slice(11,19);
    if(submit){current.status='submitted';toast('评价已提交');await refresh('#tasks')}
    return r;
  });
  try{return await savePromise}catch(e){const label=document.querySelector('#save-status');if(label)label.textContent='未保存：'+e.message;dirty=true;throw e}
}
function confirmAction(title,description,action,id=''){
  showModal(title,`<p>${h(description)}</p>`,`<button class="secondary" data-action="close-modal">取消</button><button data-action="${action}" data-id="${h(id)}">确认</button>`);
}

document.addEventListener('input',e=>{
  if(e.target.closest('#evaluation')){dirty=true;editGeneration++;clearTimeout(saveTimer);const el=document.querySelector('#save-status');if(el)el.textContent='有未保存的修改';saveTimer=setTimeout(()=>persist().catch(()=>{}),1200)}
});
document.addEventListener('change',async e=>{
  if(e.target.id==='term-select'){termId=e.target.value;try{await renderRoute()}catch(error){toast(error.message,true)}}
  if(e.target.name==='mentor_id'){
    document.querySelectorAll('input[name=mentees]').forEach(input=>{input.disabled=input.value===e.target.value;if(input.disabled)input.checked=false});
  }
});
document.addEventListener('submit',async event=>{
  const form=event.target.closest('form[data-form]');if(!form)return;event.preventDefault();
  const type=form.dataset.form,values=new FormData(form),b=Object.fromEntries(values),button=form.querySelector('button[type=submit]'),error=form.querySelector('.form-error');
  if(error)error.textContent='';if(button)button.disabled=true;
  try{
    if(['setup','register','reset'].includes(type)){if(b.password!==b.confirm)throw new Error('两次输入的密码不一致');delete b.confirm}
    if(type==='login'||type==='register'||type==='setup'){
      if(type==='setup')b.key=setupKey||b.key;
      await post('/api/'+type,b);status=await api('/api/status');setupKey='';await refresh('#dashboard');
      if(!S.user.rules_seen)showRules(true);return;
    }
    if(type==='reset'){await post('/api/reset-password',b);toast('密码已重设，请重新登录');location.hash='#login';return}
    if(type==='incoming-manager'){const r=await post('/api/manager-invitation',b);await refresh();showInvitations(r.invitations);return}
    if(type==='year'){await post('/api/years',b);toast('学年已建立');await refresh();return}
    if(type==='member'){const r=await post('/api/members',{members:[b]});await refresh();showInvitations(r.invitations);return}
    if(type==='edit-member'){await post('/api/members/'+form.dataset.id+'/edit',b);modal.close();toast('成员信息已更新');await refresh();return}
    if(type==='bulk-members'){
      const members=b.rows.split(/\r?\n/).filter(x=>x.trim()).map((line,i)=>{
        const cells=line.split(/\t|,|，/).map(x=>x.trim());if(cells.length!==5)throw new Error(`第${i+1}行需要5项：姓名、NetID、学号、部门、身份`);
        return Object.fromEntries(['name','email_prefix','student_id','department','position'].map((k,j)=>[k,cells[j]]));
      });
      const r=await post('/api/members',{members});await refresh();showInvitations(r.invitations);return;
    }
    if(type==='activity'){b.mentee_ids=values.getAll('mentees');const r=await post('/api/activity',b);toast(`已发布 ${r.count} 份评价任务`);await refresh();return}
    if(type==='project-request'){b.mentee_ids=values.getAll('mentees');b.revision=Number(b.revision);const r=await post('/api/project-requests',b);toast(r.replaced?'待审申请已覆盖，等待负责人审核':'完成申请已提交，审核通过后分发评价');await refresh();return}
    if(type==='project-return'){await post('/api/project-requests/'+form.dataset.id+'/review',{decision:'return',revision:Number(b.revision),reason:b.reason});modal.close();toast('已退回修改，待审名额继续保留');await refresh();return}
    if(type==='evaluation'){await persist(true);return}
    if(type==='meeting'){const r=await post('/api/meetings',values);toast(r.replaced?'本周旧会记已被替换，等待重新核实':'会记已上传');await refresh();return}
    if(type==='review-meeting'){await post('/api/meetings/'+form.dataset.id+'/review',b);toast('会记记录人已确认');await refresh();return}
    if(type==='volunteer'){await post('/api/volunteers',values);toast('申报已提交，等待审批');await refresh();return}
    if(type==='review-volunteer'){await post('/api/volunteers/'+form.dataset.id+'/review',{status:'rejected',reason:b.reason});modal.close();toast('审批已保存');await refresh();return}
    if(type==='metrics'){
      const rows=S.directory.filter(u=>u.position==='干事').map(u=>({user_id:u.id,...Object.fromEntries(['receptions','attendance','training_late','training_absent','note'].map(k=>[k,b[k+'__'+u.id]]))}));
      await post('/api/metrics',{term_id:b.term_id,rows});toast('本学期记录已保存并确认');await refresh();return;
    }
    if(type==='settings'){
      const terms=S.terms.map(t=>({id:t.id,weight:b['weight_'+t.id],open_at:b['open_'+t.id],due_at:b['due_'+t.id]}));
      await post('/api/settings',{terms,email_domain:b.email_domain,...(S.user.role==='founder'?{archive_at:b.archive_at}:{})});toast('年度设置已保存');await refresh();return;
    }
    if(type==='cleanup-preview'){
      const r=await post('/api/cleanup/personal-preview',b);
      showModal('确认个人模块清理',`<p><strong>${h(r.name)} · ${h(r.term)} · ${h(r.label)}</strong></p><p class="note">${h(r.description)}</p><p class="note">仅作用于上述成员、学期和模块。此操作无法撤销。</p><form data-form="cleanup-personal">${['year_id','user_id','term_id','module'].map(k=>`<input type="hidden" name="${k}" value="${h(r[k])}">`).join('')}${field('输入该成员姓名确认','confirm','text','','required autocomplete="off"')}${formEnd('确认清理此模块')}</form>`);return;
    }
    if(type==='cleanup-personal'){await post('/api/cleanup/personal',b);modal.close();toast('所选模块已清理，需重新填写或核实');await refresh();return}
    if(type==='cleanup-all'){await post('/api/cleanup/all',b);modal.close();toast('记录已清空，你的创始者账号已保留');await refresh('#members');return}
    if(type==='change-password'){if(b.password!==b.confirm)throw new Error('两次输入的密码不一致');await post('/api/password',b);modal.close();toast('密码已修改，其他登录已退出');return}
    if(type==='archive'){await post('/api/archive',b);modal.close();toast('学年已归档，仅保留姓名与最终分数');await refresh('#members');return}
  }catch(e){if(error)error.textContent=e.message;else toast(e.message,true)}finally{if(button)button.disabled=false}
});

document.addEventListener('click',async event=>{
  const button=event.target.closest('[data-action]');if(!button)return;
  const action=button.dataset.action,id=button.dataset.id;event.preventDefault();
  try{
    if(action==='auth'){location.hash='#'+button.dataset.mode;renderAuth(button.dataset.mode);return}
    if(action==='menu'){document.querySelector('.sidebar')?.classList.toggle('open');return}
    if(action==='close-modal'){modal.close();return}
    if(action==='accept-rules'){await post('/api/rules-seen');S.user.rules_seen=true;modal.close();return}
    if(action==='logout'){if(dirty)await persist();await post('/api/logout');S=null;location.hash='#login';renderAuth();return}
    if(action==='task-tab'){tab=button.dataset.value;tasksPage();return}
    if(action==='save-task'){await persist();toast('草稿已保存');return}
    if(action==='password'){showModal('修改密码',`<form data-form="change-password">${field('当前密码','current','password','','required autocomplete="current-password"')}${field('新密码（至少6位）','password','password','','required minlength="6" maxlength="128" autocomplete="new-password"')}${field('再次输入新密码','confirm','password','','required autocomplete="new-password"')}${formEnd('更新密码')}</form>`);return}
    if(action==='credential'){
      const r=await post('/api/members/'+id+'/credential',{kind:button.dataset.kind});
      showModal(button.dataset.kind==='invite'?'8位通行码':'24小时有效密码重置码',`<p>请单独交给 ${h(r.name)}。</p><div class="code">${h(r.code)}</div><p class="note">重新生成后，之前的代码立即失效。</p>`);return;
    }
    if(action==='edit-member'){const u=S.members.find(u=>u.id===id);showModal('修改成员信息',`<p class="note">请在发布项目申请或评分任务前完成信息核对。</p><form data-form="edit-member" data-id="${id}"><div class="form-grid">${field('姓名','name','text',u.name,'required')}${field('NetID','email_prefix','text',u.email_prefix,'required')}${field('学号','student_id','text',u.student_id,'required')}${selectField('部门','department',options(S.departments.map(name=>({id:name,name})),u.department))}${selectField('身份','position',options(S.positions.map(name=>({id:name,name})),u.position))}</div>${formEnd('保存成员信息')}</form>`);return}
    if(action==='copy-invites'){await navigator.clipboard.writeText(invitations.map(u=>`${u.name}\t${u.student_id}\t${u.invite}`).join('\n'));toast('已复制，请分别交给对应成员');return}
    if(action==='appoint'){confirmAction('任命新的绩效负责人',`将 ${memberName(id)} 设为本学年绩效负责人。现任负责人恢复普通成员权限，参评身份不受影响。`,'confirm-appoint',id);return}
    if(action==='confirm-appoint'){const r=await post('/api/appoint',{user_id:id});modal.close();toast('绩效负责人已更新');await refresh();if(r.invitations?.length)showInvitations(r.invitations);return}
    if(action==='dispatch'){confirmAction('发布期末评分任务','任务将按当前名单分配给部长、顾问和干事。发布后本学年名单不能继续增补，请先核对名单。','confirm-dispatch',id);return}
    if(action==='confirm-dispatch'){const r=await post('/api/terms/'+id+'/dispatch');modal.close();toast(`期末任务已发布，共 ${r.count} 份`);await refresh();return}
    if(action==='reopen'){await post('/api/tasks/'+id+'/reopen');toast('任务已重新开放，原评分保留为草稿');await refresh();return}
    if(action==='project-approve'){const p=S.project_requests.find(p=>p.id===id);const r=await post('/api/project-requests/'+id+'/review',{decision:'approve',revision:p.revision});toast(r.already_approved?'该申请已审核，不会重复分发':`审核通过，已分发 ${r.count} 份评价任务`);await refresh();return}
    if(action==='project-return'){const p=S.project_requests.find(p=>p.id===id);showModal('退回项目完成申请修改',`<form data-form="project-return" data-id="${id}"><input type="hidden" name="revision" value="${p.revision}"><label class="field"><span>需要修改的内容</span><textarea name="reason" required maxlength="1000"></textarea></label>${formEnd('退回部长修改')}</form>`);return}
    if(action==='volunteer-approve'){await post('/api/volunteers/'+id+'/review',{status:'approved',reason:''});toast('审批通过，志愿记录已更新');await refresh();return}
    if(action==='volunteer-reject'){showModal('不通过申报',`<form data-form="review-volunteer" data-id="${id}"><label class="field"><span>审批说明</span><textarea name="reason" required maxlength="1000" placeholder="告诉申报人未通过的具体原因"></textarea></label>${formEnd('保存审批结果')}</form>`);return}
    if(action==='publish'){confirmAction('发布本学年成绩','发布后干事可以查看自己的成绩与反馈，评分和记录将锁定。','confirm-publish');return}
    if(action==='confirm-publish'){await post('/api/publish');modal.close();toast('本学年成绩已发布');await refresh();return}
    if(action==='unpublish'){confirmAction('撤回成绩发布','干事暂时无法查看成绩，评分和记录重新开放修改。','confirm-unpublish');return}
    if(action==='confirm-unpublish'){await post('/api/unpublish');modal.close();toast('成绩发布已撤回');await refresh();return}
    if(action==='cleanup-all'){
      if(S.user.role!=='founder')return;
      showModal('清除所有记录',`<p>将删除所有学年、除创始者外的账号、任务、评分、申请、附件、操作记录以及往届最终成绩。此操作无法撤销。</p><p>你的创始者账号和密码保留。</p><form data-form="cleanup-all">${field('输入“清除所有记录”确认','confirm','text','','required autocomplete="off"')}${field('你的创始者账号密码','password','password','','required autocomplete="current-password"')}${formEnd('确认清除所有记录')}</form>`);return;
    }
    if(action==='confirm-empty-volunteer'){await post('/api/volunteers/confirm-empty',{user_id:id,term_id:button.dataset.term});toast('已确认没有志愿记录，计0分');await refresh();return}
    if(action==='archive'){showModal('归档并删除本学年详细资料',`<p>这会删除本学年账号、评分明细、会记和所有证明附件。仅保留干事姓名与最终分数。此操作无法撤销。</p><form data-form="archive">${field('请输入学年全名确认：'+S.year.name,'confirm','text','','required autocomplete="off"')}${formEnd('确认归档并删除')}</form>`);return}
    if(action==='audit'){const r=await api('/api/audit');showModal('本学年操作记录',table(['时间','操作人','操作'],r.rows.map(a=>`<tr><td>${h(a.created_at.replace('T',' ').slice(0,19))}</td><td>${h(a.name||'系统')}</td><td>${h(a.action)}</td></tr>`)));return}
  }catch(e){toast(e.message,true)}
});

window.addEventListener('hashchange',async()=>{
  try{if(dirty&&document.querySelector('#evaluation'))await persist();if(S){S=await api('/api/state');if(!S.terms.some(t=>t.id===termId))termId=S.terms[0]?.id||''}await renderRoute()}catch(e){toast(e.message,true)}
});
window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue=''}});
async function boot(){
  try{
    if(location.hash.startsWith('#setup?')){setupKey=new URLSearchParams(location.hash.split('?')[1]).get('key')||'';history.replaceState(null,'','#setup')}
    status=await api('/api/status');
    if(status.setup_required){renderAuth(['register','setup'].includes(location.hash.slice(1))?'setup':'login');return}
    try{S=await api('/api/state')}catch{S=null}
    if(S){termId=S.terms[0]?.id||'';await renderRoute();if(!S.user.rules_seen)showRules(true)}else renderAuth(['register','reset'].includes(location.hash.slice(1))?location.hash.slice(1):'login');
  }catch(e){root.innerHTML=`<div class="empty"><strong>暂时无法打开工作空间</strong><p>${h(e.message)}</p></div>`}
}
const modelContext=document.modelContext;
if(modelContext?.registerTool){
  try{
    const tools=[{name:'read_my_tasks',title:'查看我的任务',description:'读取当前已登录用户的任务清单，不修改或提交评分。',inputSchema:{type:'object',properties:{},additionalProperties:false},annotations:{readOnlyHint:true,untrustedContentHint:true},execute:async input=>{if(Object.keys(input||{}).length)throw new Error('无需输入参数');const state=await api('/api/state');return state.tasks}},
      {name:'open_my_task',title:'打开我的评价任务',description:'在页面中打开本人任务供填写，不保存或提交评价。',inputSchema:{type:'object',properties:{taskId:{type:'string'}},required:['taskId'],additionalProperties:false},annotations:{readOnlyHint:true,untrustedContentHint:true},execute:async input=>{if(!input||typeof input.taskId!=='string'||Object.keys(input).some(k=>k!=='taskId')||!S?.tasks.some(t=>t.id===input.taskId))throw new Error('请提供本人有效任务编号');if(dirty)await persist();history.replaceState(null,'','#tasks/'+input.taskId);await taskPage(input.taskId);return {opened:true,taskId:input.taskId}}}];
    for(const t of tools)Promise.resolve(modelContext.registerTool(t)).catch(()=>{});
  }catch{}
}
boot();
setInterval(async()=>{
  if(!S||document.hidden||modal.open||dirty)return;
  const route=location.hash.slice(1)||'dashboard';
  if(!['dashboard','tasks'].includes(route))return;
  try{await refresh()}catch{}
},30000);
