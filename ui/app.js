(()=>{

  'use strict';
  const page=document.getElementById('page'), side=document.getElementById('side');
  const modal=document.getElementById('modal');
  const labels={home:['home','首页'],tasks:['flame','续火花'],presets:['note','消息预设'],logs:['logs','运行日志'],settings:['settings','设置']};
  let view='home', data=null, pane='', target='', failure='', editing=null, picked=new Set(), shown=[], filter='全部任务', query='', method='', asc=true;
  let chatQuery='', chatFilter=0, rectFrame=0, composing=false;
  const command=(what,content,css='',hint='',value='',disabled=false)=>`<button type="button" data-act="${what}" data-key="${esc(value)}" class="${css}" ${hint?`title="${esc(hint)}" aria-label="${esc(hint)}"`:''} ${disabled?'disabled':''}>${content}</button>`;
  const tool=(what,icon,hint,value,disabled)=>command(what,I(icon,17),'act',hint,value,disabled);
  const empty=(title,desc,button='')=>`<div class="tk-empty"><div>${I('chat',26)}</div><b>${esc(title)}</b><small>${esc(desc)}</small>${button}</div>`;
  const itemName=m=>m.type==='text'?m.text:'['+m.name+']';
  const normalize=v=>String(v||'').trim().toLocaleLowerCase();
  const byID=id=>data.jobs.find(j=>j.id===id);
  const taskName=n=>data.jobs.filter(j=>j.name===n);
  const tabNames=['全部任务','待执行','已发出','已提醒','需关注','已暂停'];
  const inTab=(j,tab)=>tab==='全部任务'||j.category===tab||j.status===tab||(tab==='已发出'&&j.manualSent);
  const reminderOnly=j=>j.mode==='自动发送'&&j.status==='已提醒';
  const options=(arr,current)=>arr.map(([id,label,disabled])=>`<option value="${esc(id)}" ${id===current?'selected':''} ${disabled?'disabled':''}>${esc(label)}</option>`).join('');
  const busy=j=>['执行中','排队中'].includes(j.status);
  const selected=()=>data.jobs.filter(j=>picked.has(j.id));
  function sidebar(){
    const k=view==='create'?'tasks':view;
    side.innerHTML=`<div class="brand"><div class="logo">${mark}</div><strong>SparkMate</strong></div>
      <div class="group">工作台</div>`+Object.entries(labels).map(([id,[icon,title]])=>
      (id==='presets'?'<div class="group second">管理</div>':'')+command('nav',I(icon,19)+title,'nav '+(k===id?'on':''),'',id)).join('')+
      `<div class="sidefoot"><div class="circle center">${I('bolt',17)}</div><div><b>${data.offline?'离线预览':'定时监测中'}</b><small>${data.offline?'不会执行任务':'按本机时间执行'}</small></div></div>`;
  }
  function park(){if(data?.chat)send('chatRect',{name:data.chat,w:0})}
  function leaveChat(){
    if(view!=='tasks'||pane!=='chat')return;
    park();
    send('closeChat');
  }
  function rect(){
    cancelAnimationFrame(rectFrame);
    rectFrame=requestAnimationFrame(()=>{
      if(!data?.chat)return;
      const node=page.querySelector('#native');
      if(!node||historyMode||failure||view!=='tasks'||data.chat!==target||modal.childElementCount||!data.ready)return park();
      const r=node.getBoundingClientRect();
      send('chatRect',{name:target,x:r.x,y:r.y,w:r.width,h:r.height,vw:innerWidth,vh:innerHeight});
    });
  }
  const observer=new ResizeObserver(rect);
  function navigate(key,seed={}){
    if(!data || (!labels[key]&&key!=='create'))return;
    if(view==='tasks'&&!seed.resume)leaveChat();
    closeModal();
    if(view==='presets'&&key!=='presets')window.watchPresetPicker?.(false);
    view=key;
    if(view==='create')send('checkFriends');
    if(key==='tasks'){
      filter=seed.category||'全部任务';query=seed.q||'';method='';
      if(!seed.resume){pane='';target='';picked.clear();editing=null}
    }
    page.replaceChildren();
    page.className='main '+view+'-page';
    sidebar();
    render(seed);
  }
  window.navigate=navigate;
  function render(seed=null){
    if(!data)return;
    if(view==='home')renderHome(page,data);
    if(view==='tasks')taskView();
    if(view==='create')renderCreate(page,data,seed);
    if(view==='logs'&&seed)renderLogs(page,null);
    if(view==='presets')renderPresets(page,data);
    if(view==='settings')renderSettings(page,data,!!seed);
    rect();
  }
  function streak(n,full=false){
    let s=String(directory.get(n)?.streak||'');
    if(!s)return `<span class="subtle">${full?'未显示火花':'—'}</span>`;
    if(/^\d+$/.test(s))s+=' 天';
    const recover=isRecoveringStreak(s);
    const grey=/灰色|未点亮|已熄灭|已断/.test(s);
    return `<span class="fstat ${recover?'renew':grey?'inactive':''}" title="${esc(s)}">${recover?I('refresh',13):flame}<span class="clip">${esc(s.replace(/^火花 /,''))}</span></span>`;
  }
  function matching(){
    const q=normalize(query);
    return data.jobs.filter(j=>inTab(j,filter)&&(!method||j.mode===method)&&
      (!q||normalize([j.name,j.title,j.hm,j.status,...j.items.map(itemName)].join(' ')).includes(q)))
      .sort((a,b)=>(asc?1:-1)*a.hm.localeCompare(b.hm));
  }
  function check(what,id,on,mixed=false,disabled=false){
    return command(what,on?I(mixed?'dash':'check',13):'', 'check '+(on?'checked':''),what==='all'?'选择当前筛选结果':'选择任务',id,disabled);
  }
  function table(narrow){
    shown=matching();
    const valid=shown.filter(j=>!busy(j));
    const count=valid.filter(j=>picked.has(j.id)).length;
    const num=picked.size;
    const line=shown.map(j=>{
      const sel=picked.has(j.id);
      const active=target===j.name&&pane==='chat';
      const bad=presetUnavailable(j,data.catalog);
      const summary=j.items.map(itemName).join('　→　');
      return `<div class="tgrid trow ${sel?'sel':''} ${active?'active':''}" data-task="${esc(j.id)}">
        ${check('pick',j.id,sel,false,busy(j))}
        ${command('talk',avatar(j.name,36)+`<div class="grow"><div class="nickname">${esc(j.name)}</div>${narrow?streak(j.name):''}</div>`,'person','查看 '+j.name+' 的会话',j.name)}
        ${narrow?'':'<div>'+streak(j.name)+'</div>'}
        <div><span class="timeval">${esc(j.hm)}</span>${narrow?`<div class="mode submode">${j.mode}</div>`:''}</div>
        ${command('detail',`<span class="presetname">${esc(j.title)}</span><span class="presetcount ${bad?'hot':''}">${bad?'不可用':j.items.length+' 条消息'}</span>`,'presetrow',summary||'查看任务详情',j.id)}
        ${narrow?'':`<div class="mode">${j.mode==='提醒'?I('bell',14):j.mode==='暂停'?I('stop',14):I('bolt',14)}${j.mode}</div>`}
        <div class="task-result"><span class="badge ${j.status==='已提醒'?'reminded':j.status==='已发出'?'done':j.category==='需关注'?'need':'wait'}">${esc(j.status==='等待'?'待执行':j.status)}</span>${j.manualSent?'<small>已手动发出</small>':reminderOnly(j)?'<small>今日未自动发送</small>':''}</div>
        <div class="oper">${tool('talk','chat','查看会话',j.name)}${narrow?'':tool('edit','edit','编辑任务',j.id,busy(j))+tool('detail','more','任务详情与发送',j.id)}</div>
      </div>`;
    }).join('');
    const noData=data.jobs.length===0;
    return `<section class="panel tpanel ${narrow?'narrow':''}">
      <div class="tools"><div class="filters">${tabNames.map(t=>command('filter',`${t} <span class="count">${data.jobs.filter(j=>inTab(j,t)).length}</span>`,'filter '+(filter===t?'on':''),'',t)).join('')}</div>
      <div class="quick"><label class="searchbar">${I('search',16)}<input type="search" id="q" value="${esc(query)}" placeholder="搜索好友或预设"></label>
      <label class="btn">${I('sliders',15)}<select id="method" aria-label="筛选执行方式">${options([['','全部方式'],['提醒','提醒'],['自动发送','自动发送'],['暂停','暂停']],method)}</select></label></div></div>
      <div class="tgrid tablehead">${check('all','',count>0,count!==valid.length,!valid.length)}<span>好友</span>${narrow?'':'<span>火花状态</span>'}
      ${command('order',`时间 ${I('arrow',13,'order '+(asc?'asc':''))}`,'inline g4','按时间排序')}
      <span>消息预设</span>${narrow?'':'<span>执行方式</span>'}<span>今日状态</span><span>${narrow?'会话':'操作'}</span></div>
      <div class="trows">${line||empty(noData?'还没有定时任务':'没有符合条件的任务',noData?'选择好友和预设，安排每天的发送时间。':'尝试更换关键词或筛选条件。',command(noData?'create':'reset',noData?'新建任务':'重置筛选','btn accent'))}</div>
      <div class="footer"><div class="inline g10"><span ${num?'class="hot bold"':''}>${num?'已选 '+num:'共 '+shown.length} 项${num?'':'任务'}</span>
      ${num?command('none','取消选择','muted'):''}</div><div class="inline g8">${command('edit',I('edit',15)+'批量编辑','btn '+(num?'accent':''),'','',!num)}
      ${command('pause',I('stop',14)+'批量暂停','btn','','',!num)}</div></div></section>`;
  }
  function conversations(){
    const list=data.recent,groups=['全部','有任务','重燃中'];
    const included=(r,i)=>!i||(i===1?taskName(r.name).length:!r.ambiguous&&isRecoveringStreak(r.streak));
    const rows=list.filter(r=>included(r,chatFilter)&&normalize(r.name).includes(normalize(chatQuery)));
    return `<div class="panehead"><div class="inline g8"><h2>全部会话</h2><span class="count">${list.length}</span></div>
      <div class="inline g6">${tool('refresh','refresh','刷新好友和会话')}${tool('collapse','shut','收起会话')}</div></div>
      <div class="convtools"><label class="searchbar">${I('search',16)}<input type="search" id="cq" value="${esc(chatQuery)}" placeholder="搜索会话"></label>
      <div class="mini-tabs">${groups.map((g,i)=>command('cf',g+' '+list.filter(r=>included(r,i)).length,i===chatFilter?'chosen':'','',i)).join('')}</div></div>
      <div class="convs">${rows.map(r=>command('talk',avatar(r.name,41)+`<div class="grow"><div class="rightline"><b class="clip">${esc(r.name)}</b>${taskName(r.name).length?I('clock',13,'dim'):''}<small>${esc(r.time)}</small></div>
        <div class="rightline"><span class="previewtxt clip ${r.unread?'hot bold':''}">${esc(r.ambiguous?'同名会话，请设置唯一备注':r.unread?'有新消息':r.preview||'查看聊天记录')}</span>${r.streak?streak(r.name):''}</div></div>`,
        'conv '+(r.name===data.chat?'on':''),'',r.name,r.ambiguous)).join('')||empty(data.account==='out'?'登录后查看会话':'暂无匹配的会话',list.length?'换个关键词再试':data.syncNote,
        command(data.account==='out'?'login':'refresh',data.account==='out'?'登录抖音':'刷新会话','btn accent'))}</div>`;
  }

  function historyPane(){
    const rows=historyData?.name===target?historyData.rows:[];
    const heading=historyMode?'本机记录':failure?'实时会话暂时无法打开':'正在连接抖音，先显示本机记录';
    const content=rows.map(m=>{
      const image=typeof m.image==='string'&&/^data:image\/png;base64,[a-zA-Z0-9+/]+={0,2}$/.test(m.image);
      return `<div class="hc-line ${m.mine?'hc-mine':''}">
       ${m.mine?'<span class="hc-me">我</span>':avatar(target,30)}
       <div class="hc-copy">${m.time?`<small>${esc(m.time)}</small>`:''}${image?`<img class="hc-img" width="72" height="72" src="${m.image}" alt="${esc(m.text)}">`:`<div class="hc-bubble">${esc(m.text)}</div>`}</div></div>`;
    }).join('');
    return `<section class="hc-pane"><div class="hc-status"><div><b>${esc(heading)}</b>
       <small>${rows.length?esc(historyData.updated)+' 更新 · '+rows.length+' 条':'仅保留曾打开的会话记录'}</small></div>
       ${failure?command('talk','重试','btn accent','',target):historyMode?command('live','返回实时','btn accent'):I('refresh',16,'hc-spin')}</div>
       <div class="hc-rows">${content||empty('暂时没有本机记录','打开会话后，助手会自动缓存能识别的近期消息。')}</div>
       <div class="hc-note">${I('clock',14)}${failure?esc(failure):'历史记录可能有延迟，请在实时会话中回复。'}</div></section>`;
  }
  function chat(){
    const j=taskName(target)[0];
    const local=historyMode||historyData?.name===target&&historyData.rows?.length&&(!data.ready||data.chat!==target||failure);
    return `<div class="panehead"><div class="inline g6">${command('list',I('back',16)+'全部会话','bare')}<span class="count">${data.recent.length}</span></div>
        <div class="inline g12">${command(historyMode?'live':'history',I('logs',15)+(historyMode?'实时会话':'本机记录'),'bare')}${tool('collapse','shut','收起会话')}</div></div>
      <div class="chatmeta spread"><div class="inline g10 grow">${avatar(target,38)}<b class="clip">${esc(target)}</b>${streak(target,true)}</div>${command('streak','火花详情','bare hot')}</div>
      <div class="assoc">${I('clock',15)} ${j?`${j.hm}<span class="clip grow">${esc(j.title)} · ${j.items.length} 条</span>${command('edit','编辑任务','hot bold','',j.id,busy(j))}`:'<span class="grow">还没有关联任务</span>'+command('createFor','为此人建任务','hot bold')}</div>
      <div id="native">${local?historyPane():failure?empty('暂时无法打开会话',failure,command('talk','重试','btn accent','',target)):empty('正在打开抖音会话','正在核对目标和聊天窗口')}</div>`;
  }
  function newEditor(ids){
    leaveChat();
    const jobs=ids.map(byID).filter(Boolean);
    if(!jobs.length||jobs.some(busy))return toast('请选择未在执行的任务');
    picked=new Set(ids);
    const j=jobs[0];
    editing={hm:j.hm,mode:j.mode,preset:data.presets.some(p=>p.id===j.preset)?j.preset:'',set:new Set(),ids};
    pane='edit';target='';park();taskView();
  }
  function modifications(){
    const e=editing, changes={ids:e.ids};
    for(const k of e.set)changes[k]=e[k];
    if(e.set.has('preset'))changes.version=data.presets.find(p=>p.id===e.preset)?.version;
    return changes;
  }
  function preview(){
    const e=editing, p=data.presets.find(p=>p.id===e.preset);
    const changes=e.ids.map(byID).filter(Boolean).map(j=>{
      const lines=[];
      if(e.set.has('hm')&&e.hm!==j.hm)lines.push([j.hm,e.hm||'请选择时间']);
      if(e.set.has('mode')&&e.mode!==j.mode)lines.push([j.mode,e.mode]);
      if(e.set.has('preset')&&p&&(j.preset!==p.id||j.version!==p.version))lines.push([j.title,p.title]);
      return lines.length?`<div class="mod"><span class="clip">${esc(j.name)}</span><div>${lines.map(([a,b])=>`<div class="inline g6"><span class="clip">${esc(a)}</span>${I('arrow',15)}<b class="hot clip">${esc(b)}</b></div>`).join('')}</div></div>`:'';
    }).filter(Boolean);
    const invalid=!changes.length||e.set.has('hm')&&!e.hm||e.set.has('preset')&&(!p||presetUnavailable(p,data.catalog));
    return {invalid,count:changes.length,html:`<div class="spread"><b>修改预览</b><small>${changes.length} 项变更</small></div>
      <div class="example">${changes.join('')||'<span class="muted">勾选要修改的字段，预览任务的变化</span>'}</div>
      ${p&&e.set.has('preset')?`<div class="groupPreview">${p.items.map((item,i)=>`<div>${i+1}　${esc(itemName(item))}</div>`).join('')}</div>`:''}
      <small class="inline g6">${I('info',14)}已发送的任务不会重复执行。已提醒的任务改为稍后自动发送时，会另行确认。</small>`};
  }
  function editor(){
    const e=editing, rows=e.ids.map(byID).filter(Boolean);
    const control=(key,label,html)=>`<label class="editlab"><input type="checkbox" data-field="${key}" ${e.set.has(key)?'checked':''}>${label}</label>${html.replace('data-mod',`${e.set.has(key)?'':'disabled'} data-mod`)}`;
    const opts=data.presets.map(p=>[p.id,p.title+' · '+p.items.length+' 条'+(presetUnavailable(p,data.catalog)?'（不可用）':''),presetUnavailable(p,data.catalog)]);
    const result=preview();
    return `<div class="panehead"><h2>${rows.length===1?'编辑任务':'批量编辑'}</h2>${tool('collapse','close','取消编辑')}</div>
      <div class="editbody"><div class="spread"><b>已选 ${rows.length} 项任务</b><small>只修改勾选的字段</small></div>
      <div class="targets">${rows.map(j=>`<div class="inline g8">${avatar(j.name,26)}<span class="clip">${esc(j.name)}</span></div>`).join('')}</div>
      ${control('hm','执行时间',`<input data-mod="hm" type="time" class="inputfield" value="${esc(e.hm)}">`)}
      ${control('mode','执行方式',`<select data-mod="mode" class="inputfield">${options(e.set.has('mode')?['提醒','自动发送','暂停'].map(v=>[v,v]):[['','保持原方式']],e.mode)}</select>`)}
      ${control('preset','消息预设',`<select data-mod="preset" class="inputfield">${options(e.set.has('preset')?[['','选择消息预设'],...opts]:[['','保持原预设']],e.preset)}</select>`)}
      <div class="ruleline"></div><div id="preview">${result.html}</div></div><div class="footer">
      ${command('collapse','取消','btn')}${command('apply','确认修改 '+result.count+' 项','btn primary','','',result.invalid)}</div>`;
  }
  function taskView(){
    const focus=document.activeElement, key=focus?.id, pos=focus?.selectionStart, end=focus?.selectionEnd;
    const oldRows=page.querySelector('.hc-rows');
    const distance=oldRows&&oldRows.dataset.name===target?oldRows.scrollHeight-oldRows.scrollTop-oldRows.clientHeight:0;
    const saved=['.trows','.convs','.editbody'].map(s=>[s,page.querySelector(s)?.scrollTop||0]);
    const next=data.jobs.filter(j=>j.category==='待执行'&&j.status==='等待').map(j=>j.hm).sort();
    const warn=data.jobs.filter(j=>j.status==='待核实'||j.status==='部分发出');
    const narrow=!!pane&&innerWidth>=1210, drawer=!!pane&&!narrow;
    if(pane==='edit'&&(!editing||!editing.ids.every(byID))){pane='';editing=null}
    picked=new Set(Array.from(picked).filter(id=>byID(id)&&!busy(byID(id))));
    const opened=['chat','list'].includes(pane);
    page.innerHTML=`<div class="mainhead"><div class="inline g16"><h1>续火花</h1><i class="vline"></i>
      <div class="running">${I('clock',15)}${next.length?`下一批 ${next[0]}　·　${next.filter(h=>h===next[0]).length} 项`:'今天暂无待执行任务'}</div></div>
      <div class="inline g12">${command('toggle',I('chat',16)+(opened?'收起会话':'展开会话')+(!opened?`<span class="count">${data.recent.length}</span>`:''),'btn')}
      ${command('create',I('plus',18)+'新建任务','btn primary newtask')}</div></div>
      ${warn.length&&!pane?`<div class="taskalert">${I('alert',19)}<strong>${warn.length} 项待核实</strong><span class="clip">${esc(warn[0].name)} · ${warn[0].hm} 的发送结果需要确认，建议先查看会话，避免重复发送。</span>${command('talk','查看会话'+I('right',14),'bare','',warn[0].name)}</div>`:''}
      <div class="bodygrid ${pane==='edit'?'batch':''} ${drawer?'drawer':''}">${table(narrow)}
      ${drawer?'<button data-act="collapse" class="shade" aria-label="关闭侧栏"></button>':''}
      ${pane?`<aside class="panel chatpanel">${pane==='edit'?editor():pane==='list'?conversations():chat()}</aside>`:''}</div>`;
    for(const [sel,top] of saved){const el=page.querySelector(sel);if(el)el.scrollTop=top}
    if(['cq','q'].includes(key)){
      const el=document.getElementById(key);
      if(el){el.focus({preventScroll:true});el.setSelectionRange(pos,end)}
    }
    observer.disconnect();
    const slot=document.getElementById('native');
    if(slot)observer.observe(slot);
    const rows=page.querySelector('.hc-rows');
    if(rows){rows.dataset.name=target;rows.scrollTop=rows.scrollHeight-rows.clientHeight-distance}
    rect();
  }
  function closeModal(){modal.replaceChildren();rect()}
  function dialog(title,content,foot=''){
    park();
    modal.innerHTML=`<div class="scrim"><section class="panel tk-modal" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <div class="panehead"><h2>${esc(title)}</h2>${tool('cancel','close','关闭')}</div><div class="tk-dialogbody">${content}</div>
      ${foot?`<div class="footer">${foot}</div>`:''}</section></div>`;
    modal.querySelector('button')?.focus();
  }
  function detail(j){
    if(!j)return;
    const bad=presetUnavailable(j,data.catalog);
    dialog('任务详情',`<div class="inline g12">${avatar(j.name,43)}<div class="grow"><b>${esc(j.name)}</b><div class="sub">${esc(j.hm)} 每天 · ${esc(j.mode)} · ${esc(j.status)}</div></div>${streak(j.name)}</div>
      ${reminderOnly(j)?'<p class="sub">今天已按原计划提醒，未自动发送。新的自动发送计划从明天起生效。</p>':''}
      <div class="ruleline"></div><div class="spread"><b>${esc(j.title)}</b><small>${j.items.length} 条消息 ${bad?' · 不可用':''}</small></div>
      <div class="example">${j.items.map((m,i)=>`<div class="item-line"><small>${i+1}</small>${esc(itemName(m))}</div>`).join('')}</div>
      <div class="spread">${command('talk',I('chat',15)+'查看会话','bare hot','',j.name)}${command('test','测试定位（不发送）','bare','',j.id,busy(j))}</div>`,
      command('delete',I('bin',15)+'删除','bare hot','',j.id,busy(j))+`<div class="inline g8">${command('edit','编辑任务','btn','',j.id,busy(j))}${command('manual','立即发送一次','btn primary','',j.id,busy(j)||bad)}</div>`);
  }
  function catalogTarget(){
    const chats=data.recent.filter(r=>!r.ambiguous);
    if(!chats.length)return toast('尚无可用于读取表情的会话，请先同步好友和会话。');
    dialog('从抖音读取表情',`<p>请选择一个会话打开抖音表情面板。打开会话可能将未读消息标为已读，全程不会发送消息。</p>
      <select class="inputfield" id="source">${options([['','选择会话'],...chats.map(r=>[r.name,r.name])],'')}</select>`,
      command('cancel','取消','btn')+command('catalog','读取表情','btn primary'));
  }
  function talk(name){
    if(historyData?.name!==name)historyData=null;
    historyMode=false;
    closeModal();park();failure='';target=name;pane='chat';editing=null;
    if(view!=='tasks')navigate('tasks',{resume:true});
    else taskView();
  }
  function click(what,id){
    if(['toggle','list','collapse'].includes(what))leaveChat();
    switch(what){
      case 'nav':return navigate(id);
      case 'login':case 'refresh':return send(what);
      case 'cancel':return closeModal();
      case 'catalog':{
        const name=document.getElementById('source').value;
        if(!name)return toast('请先选择一个会话');
        closeModal();return send('syncStickers',{name});
      }
      case 'reset':return navigate('tasks');
      case 'create':return navigate('create');
      case 'createFor':return navigate('create',{names:[target]});
      case 'toggle':pane=['chat','list'].includes(pane)?'':'list';target='';editing=null;break;
      case 'list':pane='list';target='';break;
      case 'collapse':pane='';target='';editing=null;break;
      case 'history':historyMode=true;park();send('chatCache',{name:target});break;
      case 'live':historyMode=false;break;
      case 'talk':talk(id);return send('chat',{name:id});
      case 'streak':{
        const list=taskName(target);
        return dialog('火花详情',`<div class="inline g10">${avatar(target,42)}<b>${esc(target)}</b>${streak(target,true)}</div>
          <div class="example">${list.map(j=>`<div class="spread">${esc(j.hm)}　${esc(j.title)}<b>${esc(j.status)}</b></div>`).join('')||'未安排定时任务'}</div>
          <small>仅显示抖音在会话中提供的火花信息。发送记录不能证明双方已续上火花。</small>`,
          command('cancel','返回会话','btn')+command('createFor','为此人建任务','btn primary'));
      }
      case 'filter':filter=id;break;
      case 'cf':chatFilter=Number(id);break;
      case 'order':asc=!asc;break;
      case 'all':{
        const list=shown.filter(j=>!busy(j));
        const all=list.every(j=>picked.has(j.id));
        list.forEach(j=>all?picked.delete(j.id):picked.add(j.id));
        if(editing){pane='';editing=null}
        break;
      }
      case 'pick':picked.has(id)?picked.delete(id):picked.add(id);if(editing){pane='';editing=null}break;
      case 'none':picked.clear();if(editing){pane='';editing=null}break;
      case 'edit':closeModal();return newEditor(id?[id]:Array.from(picked));
      case 'detail':return detail(byID(id));
      case 'manual':case 'test':closeModal();return send(what,{id});
      case 'delete':closeModal();return send('deleteJobs',{ids:[id]});
      case 'apply':return send('saveJobs',modifications());
      case 'pause':return dialog('批量暂停',`确定暂停选中的 ${picked.size} 项任务吗？你可以通过批量编辑重新设置执行方式。`,command('cancel','取消','btn')+command('pausenow','确认暂停','btn primary'));
      case 'pausenow':closeModal();return send('saveJobs',{ids:Array.from(picked),mode:'暂停'});
      default:return;
    }
    taskView();
  }

  document.addEventListener('click',e=>{
    if(e.target.classList.contains('scrim'))return closeModal();
    const b=e.target.closest('[data-act]');
    if(b&&(side.contains(b)||modal.contains(b)||view==='tasks'))return click(b.dataset.act,b.dataset.key);
    if(view==='tasks'&&!e.target.closest('button,input,select')){
      const row=e.target.closest('[data-task]');
      if(row)detail(byID(row.dataset.task));
    }
  });
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape'){
      if(modal.childElementCount){e.preventDefault();closeModal()}
      else if(view==='tasks'&&pane)click('collapse');
    }
  });
  page.addEventListener('compositionstart',()=>{composing=true});
  page.addEventListener('compositionend',e=>{composing=false;onInput(e)});
  function onInput(e){
    if(view!=='tasks'||composing)return;
    const n=e.target;
    if(['q','cq'].includes(n.id)){
      if(n.id==='q')query=n.value;else chatQuery=n.value;
      taskView();
    }
    if(n.dataset.mod&&editing){
      editing[n.dataset.mod]=n.value;
      const pr=preview(),b=page.querySelector('[data-act="apply"]');
      document.getElementById('preview').innerHTML=pr.html;
      b.disabled=pr.invalid;b.textContent='确认修改 '+pr.count+' 项';
    }
  }
  page.addEventListener('input',onInput);
  page.addEventListener('change',e=>{
    if(view!=='tasks')return;
    const n=e.target;
    if(n.id==='method'){method=n.value;taskView()}
    if(n.dataset.field&&editing){
      n.checked?editing.set.add(n.dataset.field):editing.set.delete(n.dataset.field);
      taskView();
    }
  });
  let historyData=null,historyMode=false;
  let previousTasks='';
  function incoming({event,value:v}){
    switch(event){
      case 'snapshot':{
        const first=!data;
        data={...data,...v};
        directory=new Map();
        for(const r of [...data.friends,...data.recent]){
          const old=directory.get(r.name)||{};
          directory.set(r.name,{...old,...r,avatar:r.ambiguous?'':r.avatar||old.avatar});
        }
        if(first){navigate('home');break}
        if(view==='tasks'){
          const stamp=JSON.stringify([data.jobs,data.chat,data.ready,data.recent.map(x=>[x.name,x.time,x.streak,x.preview]),data.friends.map(x=>[x.name,x.avatar?.length]),data.presets,data.catalog.updated,data.account,data.syncNote]);
          if((stamp===previousTasks&&!v.recent&&!v.friends&&!v.catalog)||composing)break;
          previousTasks=stamp;
        }
        render();
        break;
      }
      case 'logs':if(view==='logs')renderLogs(page,v);break;
      case 'presetSaved':window.presetSaved(v);break;
      case 'presetFailed':window.presetFailed(v);break;
      case 'jobsSaved':navigate('tasks');break;
      case 'jobsFailed':if(view==='create')window.createFailed?.(v);else toast(v);break;
      case 'create':navigate('create',v);break;
      case 'catalogTarget':if(view==='presets')catalogTarget();break;
      case 'showChat':if(view!=='tasks'||pane!=='chat'||target!==v)talk(v);break;
      case 'chatFailed':failure=v;if(view==='tasks'&&pane==='chat')taskView();else toast(v);break;
      case 'chatClosed':if(view==='tasks'&&pane==='chat'){pane='list';target='';taskView()}break;
      case 'historyChanged':
        if(historyMode&&view==='tasks'&&pane==='chat'&&target===v)send('chatCache',{name:target});
        break;
      case 'chatCache':
        if(view==='tasks'&&pane==='chat'&&v.name===target){
          historyData=v;
          if(historyMode||!data.ready||data.chat!==target)taskView();
        }
        break;
      case 'forgetCache':
        historyData=null;historyMode=false;window.forgetStickerMedia?.();
        if(view==='tasks'&&pane==='chat')taskView();
        break;
      case 'stickerPreview':window.showStickerPreview(v);break;
      case 'stickerPixels':
        if(!data?.catalog)return;
        for(const row of data.catalog.items){
          const patch=v.changes[row.id];
          if(patch)Object.assign(row,patch);
        }
        data.catalog.revision=v.revision;
        data.catalogBusy=v.loading;
        if(['create','presets'].includes(view))render();
        break;
      case 'toast':toast(v);break;
    }
  }
  function size(){
    const shell=side.parentElement;
    shell.classList.toggle('small',innerWidth<1210);
    if(view==='tasks'&&data)taskView();
    rect();
  }
  size();
  window.addEventListener('resize',size);
  page.addEventListener('scroll',rect);
  window.chrome.webview.addEventListener('message',e=>incoming(e.data));
  send('ready');

})();
