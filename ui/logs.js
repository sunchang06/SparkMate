/* Local logbook. The Python journal owns filtering, sorting and pagination. */
(() => {
  'use strict';
  const ui = {params:{}, open:new Set(), limits:{}, top:0, picked:null, draft:null};
  const E = v => esc(String(v ?? '')).replace(/"/g,'&quot;').replace(/'/g,'&#39;');
  const icon = (name,size=16) => I(name,size);
  const bt = (act,label,cls='',extra='') =>
    '<button type="button" class="'+cls+'" data-log="'+act+'" '+extra+'>'+label+'</button>';
  const day = s => s ? s.slice(5,10).replace('-',' 月 ')+' 日' : '未知日期';
  const clock = (s,ms=false,multi=false) => s ?
    (multi ? s.slice(5,10)+' ' : '')+s.slice(11,ms&&!multi?23:19) : '时间未知';
  const tone = s => /未发出|失败|错误/.test(s) ? 'failure' :
    /待核实|需关注|部分发出|已错过|已失效|未登录|异常/.test(s) ? 'partial' :
    /已发出|已执行|已完成|已提醒|已保存|成功|正常|已登录|定位通过/.test(s) ? 'success' : '';
  const badge = s => '<span class="lstatus '+tone(s)+'">'+E(s||'记录')+'</span>';
  const duration = ms => ms==null || !Number.isFinite(+ms) ? '—' :
    +ms>=1000 ? (+ms/1000).toFixed(3).replace(/\.?0+$/,'')+' 秒' : Math.round(+ms)+' 毫秒';
  const kindIcon = s => icon(({'任务执行':'fire','好友同步':'users','登录检测':'shield',
    '消息预设':'message','表情同步':'smile','系统运行':'power','设置':'settings','任务管理':'clock'})[s]||'logs',16);

  function mark(value,q) {
    const text=String(value ?? ''), pos=q ? text.toLowerCase().indexOf(q.toLowerCase()) : -1;
    if(pos<0)return E(text);
    return E(text.slice(0,pos))+'<mark class="match">'+E(text.slice(pos,pos+q.length))+'</mark>'+E(text.slice(pos+q.length));
  }
  function options(items, value, caption) {
    return '<option value="">'+caption+'</option>'+items.map(v =>
      '<option value="'+E(v)+'" '+(v===value?'selected':'')+'>'+E(v)+'</option>').join('');
  }
  function select(k,items,value,caption) {
    return '<div class="fieldv lsel"><select name="'+k+'">'+options(items,value,caption)+'</select>'+icon('down',14)+'</div>';
  }
  function dateCaption(p) {
    const same=p.start.slice(0,10)===p.end.slice(0,10);
    const key=({today:'今天',yesterday:'昨天',week:'最近 7 天',all:'全部时间'})[p.range];
    if(p.range==='all')return '<b>全部时间</b>';
    const value=same ? clock(p.start)+' — '+clock(p.end) : p.start.slice(5,10)+' — '+p.end.slice(5,10);
    return '<b>'+E(key || (same?day(p.start):'自定义'))+'</b><span class="vline"></span>'+E(value);
  }
  function localDate(d) {
    return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
  }
  function rangePreset(range) {
    const d=new Date(), end=new Date();
    if(range==='week')d.setDate(d.getDate()-6);
    if(range==='yesterday'){d.setDate(d.getDate()-1);end.setDate(end.getDate()-1);}
    return {range,start:localDate(d)+' 00:00:00',end:localDate(end)+' 23:59:59'};
  }
  function datePop(p) {
    const defaults=rangePreset('today');
    return '<div class="ldatepop" role="group" aria-label="时间范围">'+
      '<div class="spread">'+[['today','今天'],['yesterday','昨天'],['week','近 7 天'],['all','全部时间']]
        .map(([k,name])=>bt('period',name,'btn '+(k===p.range?'accent':''),'data-range="'+k+'"')).join('')+'</div>'+
      ['start','end'].map((k,i)=>'<label>'+(i?'结束':'开始')+'<input type="datetime-local" step="1" name="'+k+
        '" value="'+E((p[k]||defaults[k]).replace(' ','T'))+'"></label>').join('')+
      '<div class="inline end g10"><span class="range-error" role="alert"></span>'+
      bt('cancelDate','取消','btn')+bt('setDate','确定','btn primary')+'</div></div>';
  }
  function filters(data,p) {
    return '<form class="panel lfilters" autocomplete="off">'+
      '<div class="fg datefg"><span>时间范围</span>'+bt('date','<span class="date">'+icon('calendar')+dateCaption(p)+'</span>'+icon('down',13),'fieldv','aria-label="选择时间范围"')+'</div>'+
      '<label class="fg typefg"><span>日志种类</span>'+select('kind',data.kinds,p.kind,'全部种类')+'</label>'+
      '<label class="fg levelfg"><span>执行结果</span>'+select('status',data.statuses,p.status,'全部结果')+'</label>'+
      '<label class="fg searchfg"><span>日志内容</span><span class="fieldv">'+icon('search')+
      '<input name="q" type="search" maxlength="240" value="'+E(p.q)+'" placeholder="搜索好友、预设、内容或任务编号"></span></label>'+
      '<button type="submit" class="btn primary">查询</button>'+bt('reset','重置','clear')+'</form>';
  }
  function sw(k,label,on) {
    return bt(k,'<span class="switchlog '+(on?'':'off')+'"></span>'+label,'lswt',
              'role="switch" aria-checked="'+on+'"');
  }
  function detailRow(row,p,repeat=false,withName=false) {
    const multi=p.start.slice(0,10)!==p.end.slice(0,10)||p.range==='all';
    const name=withName && row.name && !row.summary.includes(row.name) ? row.name+' · ' : '';
    const flag=tone(row.status);
    return '<div class="ev '+(['partial','failure'].includes(flag)?'highlight':'')+'" role="button" tabindex="0" data-log="detail" data-id="'+row.id+'">'+
      '<span class="timec" title="'+E(row.at)+'">'+E(clock(row.at,true,multi))+'</span>'+
      '<span class="stepname" title="'+E(row.kind)+'">'+E(repeat?duration(row.duration):row.step||row.kind)+'</span>'+
      '<span class="eventsummary" title="'+E(name+row.summary)+'">'+mark(name+row.summary,p.q)+'</span>'+
      badge(row.status)+'<span class="evdetail">详情'+icon('right',13)+'</span></div>';
  }
  function more(key,count,limit) {
    const rest=count-limit;
    return rest>0 ? bt('more','再展开 '+Math.min(50,rest)+' 条记录 '+icon('down',13),'rfooter',
        'data-key="'+key+'" data-size="'+(limit+Math.min(50,rest))+'"') : '';
  }
  function repeat(item,p) {
    const interval=item.interval>=60 && item.interval%60===0 ? item.interval/60+' 分钟' : item.interval+' 秒';
    const stats=[['首次出现',clock(item.first)],['最近出现',clock(item.last)],['出现次数',item.count+' 次'],
      ['平均间隔',item.first?interval:'—'],['平均耗时',duration(item.avg)]];
    return '<div class="rdeck">'+stats.map(([k,v])=>'<span>'+k+'<b>'+E(v)+'</b></span>').join('<i class="rsep"></i>')+'</div>'+
      '<div class="flatlist repeated"><div class="ev evtop"><span>发生时间 '+(p.asc?'↑':'↓')+'</span><span>耗时</span><span>原始日志内容</span><span>检测结果</span><span style="text-align:right">操作</span></div>'+
      item.events.map(r=>detailRow(r,p,true,true)).join('')+'</div>'+more(item.key,item.count,item.events.length);
  }
  function branches(item,p) {
    return '<div class="nested">'+item.branches.map(b=>{
      const opened=ui.open.has(b.key);
      return '<div class="branch '+(opened?'open':'')+'"><div class="branchheader" data-log="branch" data-key="'+b.key+'" role="button" tabindex="0" aria-expanded="'+opened+'">'+
        '<span class="dim">'+icon(opened?'down':'right',15)+'</span>'+(b.name?avatar(b.name,32):kindIcon(item.kind))+
        '<b>'+mark(b.name||item.kind,p.q)+'</b><i class="vline"></i><span class="sub">'+E(b.summary)+'</span><span class="grow"></span>'+
        badge(b.status)+'<span class="howmany">'+b.count+' 条记录</span></div>'+
        (opened?'<div class="branchbody">'+b.events.map(r=>detailRow(r,p)).join('')+more(b.key,b.count,b.events.length)+'</div>':'')+'</div>';
    }).join('')+'</div>';
  }
  function summary(row,p) {
    const opened=ui.open.has(row.key), grouped=row.count>1, flag=tone(row.status);
    const multi=p.range==='all'||p.start.slice(0,10)!==p.end.slice(0,10);
    const modes={repeat:'重复',batch:'批次',set:'分组'};
    const chip=grouped?'<span class="lchip '+(row.mode==='batch'?'batchc':'')+'">'+
      icon(row.mode==='repeat'?'repeat':'layers',12)+modes[row.mode]+'</span>':'';
    let note=row.description || [row.step,row.task&&('任务编号 '+row.task)].filter(Boolean).join('  ·  ');
    if(row.mode==='repeat')note='相同记录连续出现 '+row.count+' 次';
    if(row.mode==='batch'){
      const n=row.branches.filter(b=>b.name).length;
      if(n)note=n+' 位好友  ·  '+note;
    }
    const title=(row.name&&!row.summary.includes(row.name)?row.name+' · ':'')+row.summary;
    return '<div class="litem '+(opened?'logfocus':flag==='partial'?'warnrow':flag==='failure'?'failrow':'')+
      '" role="button" tabindex="0" data-log="'+(grouped?'fold':'detail')+'" data-id="'+row.id+'" data-key="'+row.key+'" '+
      (grouped?'aria-expanded="'+opened+'"':'')+'>'+
      '<div class="chv '+(opened?'opened':'')+'">'+icon(opened?'down':'right',16)+'</div>'+
      '<div class="ts" title="'+E(row.first)+'">'+E(clock(row.first,false,multi))+
      (grouped?'<small>至 '+E(clock(row.last,false,multi))+'</small>':'')+'</div>'+
      '<div class="ltype">'+kindIcon(row.kind)+E(row.kind)+'</div>'+
      '<div class="ldesc"><div class="inline"><b title="'+E(title)+'">'+mark(title,p.q)+'</b>'+chip+'</div>'+
      (note?'<small title="'+E(note)+'">'+mark(note,p.q)+'</small>':'')+'</div>'+badge(row.status)+
      '<div class="howmany">'+row.count+' 条</div></div>'+
      (opened&&grouped?(row.mode==='repeat'?repeat(row,p):branches(row,p)):'');
  }
  function footer(data,p) {
    const caption=p.q?'匹配「'+p.q+'」的 '+data.total+' 条原始记录':
      (p.range==='all'?'全部时间':p.start.slice(0,10)===p.end.slice(0,10)?day(p.start):day(p.start)+' — '+day(p.end))+
      '　·　按'+(p.asc?'最早':'最近')+'发生时间排序';
    return '<div class="lfoot"><span class="lcaption">'+E(caption)+'</span><div class="gapless">'+
      '<select class="sort" name="size" aria-label="每页行数">'+[10,20,50,100].map(n=>'<option value="'+n+'" '+(n===p.size?'selected':'')+'>每页 '+n+' 条</option>').join('')+'</select>'+
      bt('prev',icon('left',13),'square','aria-label="上一页" '+(p.page===1?'disabled':''))+
      '<span class="square page">'+p.page+(data.pages>1?' / '+data.pages:'')+'</span>'+
      bt('next',icon('right',13),'square','aria-label="下一页" '+(p.page===data.pages?'disabled':''))+'</div></div>';
  }
  function drawer(r) {
    const d=r.details, times=r.trace.map(x=>x.at).filter(Boolean);
    const first=times[0],last=times.at(-1);
    const code='LOG-'+(r.at?r.at.slice(0,10).replaceAll('-','')+'-':'')+String(r.id).padStart(4,'0');
    const info=[['发送对象',r.name],['触发方式',d.trigger],['计划时间',d.planned],
      ['消息预设',[d.preset,d.version&&'第 '+d.version+' 版'].filter(Boolean).join(' · ')],
      ['任务编号',r.task],['批次编号',r.batch],['执行区间',times.length>1?clock(first)+' 至 '+clock(last):''],
      ['记录耗时',d.duration_ms!=null?duration(d.duration_ms):''],
      [r.task?'任务耗时':'分组耗时',r.elapsed!=null?duration(r.elapsed):'']];
    const used=new Set(['trigger','planned','preset','version','duration_ms','description','code','messages','batch_title','index','message']);
    Object.entries(d).forEach(([k,v])=>{if(!used.has(k)&&v!=null)info.push([k,typeof v==='object'?JSON.stringify(v):String(v)]);});
    const attrs=info.filter(([,v])=>v!==''&&v!=null);
    const warn=['failure','partial'].includes(tone(r.status));
    const note=d.description|| (r.status==='待核实'?'请先查看会话，确认发送结果后再决定是否重试。':'');
    return '<div class="dimback" data-log="close"></div><aside class="detailtray" role="dialog" aria-modal="true" aria-label="日志详情">'+
      '<div class="dhead"><div class="spread"><div class="inline g10"><h2>日志详情</h2>'+badge(r.status)+'</div>'+
      bt('close',icon('close',18),'dim center','aria-label="关闭详情"')+'</div>'+
      '<div class="sub">'+E([r.at||'时间未知',r.kind,r.step].filter(Boolean).join('　·　'))+'</div></div>'+
      '<div class="dscroll"><div class="dblock"><div class="errbox '+(warn?'warn':'pass')+'"><b>'+E(r.summary)+'</b>'+
      (note?'<p>'+E(note)+'</p>':'')+'</div></div>'+
      (attrs.length?'<div class="dblock"><div class="dtitle">'+(r.task?'任务信息':'记录信息')+'</div><div class="dgrid">'+
        attrs.map(([k,v])=>'<div class="datum"><span>'+E(k)+'</span><span '+(k.includes('编号')?'class="mono"':'')+'>'+(k==='发送对象'?avatar(v,22):'')+E(v)+'</span></div>').join('')+'</div></div>':'')+
      (r.messages.length?'<div class="ddiv"></div><div class="dblock"><div class="dtitle">本组消息 <small>共 '+r.messages.length+
      ' 条</small></div><div class="dmsgtable">'+r.messages.map((m,i)=>'<div class="dmsg"><span class="idx2">'+E(String(m.index||i+1).padStart(2,'0'))+
      '</span><span class="msghint">'+E(m.text||m.message||m.label||m.name||'未记录内容')+'</span><span class="mtime">'+E(m.time||'—')+'</span>'+badge(m.status)+'</div>').join('')+'</div></div>':'')+
      (r.trace.length>1||d.code?'<div class="ddiv"></div><div class="dblock"><div class="spread"><div class="dtitle">执行过程</div><small class="mono dim">'+E(d.code)+'</small></div>'+
        r.trace.map(t=>'<div class="dtrace '+(['failure','partial'].includes(tone(t.status))?'warn':'')+'"><i class="lc '+(tone(t.status)==='success'?'green':'')+
          '"></i><span class="mono">'+E(clock(t.at,true))+'</span><span>'+E(t.summary)+'</span></div>').join('')+'</div>':'')+
      '</div><div class="df"><span class="sub">记录编号　<span class="mono">'+code+'</span></span><div class="inline g10">'+
      bt('copy',icon('copy')+'复制详情','btn')+(r.name?bt('chat',icon('message')+'查看会话','btn primary'):'')+'</div></div></aside>';
  }

  async function copy(tray,button) {
    const text=tray.querySelector('.dhead').innerText+'\n'+tray.querySelector('.dscroll').innerText+'\n'+tray.querySelector('.df>.sub').innerText;
    let ok=false;
    try{await navigator.clipboard.writeText(text);ok=true;}catch{
      const source=document.createElement('textarea');
      source.value=text;source.style.cssText='position:fixed;left:-10000px;top:0';
      tray.append(source);source.select();
      try{ok=document.execCommand('copy');}catch{}
      source.remove();button.focus();
    }
    button.textContent=ok?'已复制':'复制失败';
    setTimeout(()=>{if(button.isConnected)button.innerHTML=icon('copy')+'复制详情';},1400);
  }

  window.renderLogs = (page,data) => {
    if(!data?.params) {
      page.innerHTML='<div class="logpage"><div class="mainhead"><h1>运行日志</h1></div><div class="panel lempty">正在读取本机日志…</div></div>';
      ui.draft=null;ui.top=0;ui.open.clear();ui.limits={};
      send('logs',{});return;
    }
    const p=data.params;
    ui.params=p;
    const flat=!p.merge&&!p.group;
    const filtered=!!(p.q||p.kind||p.status||p.range!=='today');
    const multi=p.range==='all'||p.start.slice(0,10)!==p.end.slice(0,10);
    const keys=data.rows.filter(r=>r.count>1).flatMap(r=>[r.key,...(r.branches||[]).map(b=>b.key)]);
    const all=keys.length&&keys.every(k=>ui.open.has(k));
    const draft={...p,...ui.draft};
    const table='<div class="lcols '+(flat?'lflat':'')+'"><span></span>'+
      bt('sort',(flat?'发生时间':'时间范围')+'　'+(p.asc?'↑':'↓'))+
      (flat?'<span>执行步骤</span><span>日志内容</span><span>执行结果</span><span>操作</span>':
            '<span>日志种类</span><span>内容摘要</span><span>执行结果</span><span>原始记录</span>')+'</div>';
    page.innerHTML='<section class="logpage '+(multi?'multi-day':'')+'">'+
      '<div class="mainhead"><div class="inline g16"><h1>运行日志</h1><i class="vline"></i><span class="running">最后更新　'+E(data.updated)+'</span></div><div class="inline g10">'+
      bt('refresh',icon('refresh')+'刷新','btn')+bt('export',icon('download')+'导出查询结果','btn',data.total?'':'disabled')+'</div></div>'+
      filters(data,draft)+'<div class="panel lpanel"><div class="spread ltitle"><div class="inline g12"><h2>'+(filtered?'查询结果':'全部日志')+
      '</h2><span class="sub">'+data.total+' 条记录'+(flat?'':' · '+data.groups+' 行摘要')+'</span></div>'+
      '<div class="inline g20">'+sw('group','按批次分组',p.group)+sw('merge','合并重复',p.merge)+'<i class="vline"></i>'+
      (keys.length?bt('expand',icon(all?'up':'down',14)+(all?'全部收起':'全部展开'),'lswt'):
        bt('sort',icon(p.asc?'up':'down',14)+(p.asc?'时间正序':'时间倒序'),'lswt'))+
      '</div></div>'+table+'<div class="logbody">'+
      (data.rows.length?(flat?'<div class="flatlist">'+data.rows.map(r=>detailRow(r,p,false,true)).join('')+'</div>':
        data.rows.map(r=>summary(r,p)).join('')):'<div class="lempty">'+icon('logs',34)+'<b>'+(filtered?'没有匹配的日志':'今天还没有日志')+
        '</b><span class="sub">'+(filtered?'调整查询条件或时间范围后再试':'可以选择其他日期查看历史记录')+'</span>'+bt('allTime','查看全部时间','btn')+'</div>')+
      '</div>'+footer(data,p)+'</div></section>';
    const root=page.querySelector('.logpage'), form=root.querySelector('form'), body=root.querySelector('.logbody');
    const readForm=()=>({range:draft.range,start:draft.start,end:draft.end,
      q:form.elements.q.value,kind:form.elements.kind.value,status:form.elements.status.value});
    body.scrollTop=ui.top;
    const request=(changes,reset=false,keepDraft=true)=>{
      ui.draft=keepDraft?readForm():null;
      ui.top=reset?0:body.scrollTop;
      if(reset){ui.open.clear();ui.limits={};}
      send('logs',{...p,...changes,limits:ui.limits});
    };
    const redraw=()=>{ui.top=body.scrollTop;ui.draft=readForm();window.renderLogs(page,{...data,detail:null});};
    function hideDetail() {
      root.querySelector('.detailtray')?.remove();root.querySelector('.dimback')?.remove();
      for(const el of root.children)el.inert=false;
      if(ui.picked)root.querySelector('[data-id="'+ui.picked+'"]')?.focus({preventScroll:true});
    }
    if(data.detail){
      for(const el of root.children)el.inert=true;
      root.insertAdjacentHTML('beforeend',drawer(data.detail));
      root.querySelector('.detailtray button').focus({preventScroll:true});
    }
    const closeDate=()=>root.querySelector('.ldatepop')?.remove();
    function changeDate(value){
      Object.assign(draft,value);
      form.querySelector('.date').innerHTML=icon('calendar')+dateCaption(draft);
      closeDate();
    }
    form.onsubmit=e=>{e.preventDefault();request({...readForm(),page:1},true,false);};
    root.onchange=e=>{if(e.target.name==='size')request({page:1,size:+e.target.value},true);};
    root.onkeydown=e=>{
      if(e.key==='Escape'){
        if(root.querySelector('.detailtray'))hideDetail();else closeDate();
        e.stopPropagation();
      }
      if((e.key===' '||e.key==='Enter')&&e.target.matches('[role=button]')){e.preventDefault();e.target.click();}
      if(e.key==='Tab'&&root.querySelector('.detailtray')){
        const list=root.querySelectorAll('.detailtray button'), first=list[0], last=list[list.length-1];
        if(e.shiftKey&&e.target===first){e.preventDefault();last.focus();}
        if(!e.shiftKey&&e.target===last){e.preventDefault();first.focus();}
      }
    };
    root.onclick=e=>{
      const target=e.target.closest('[data-log]'), action=target?.dataset.log;
      if(!e.target.closest('.ldatepop')&&action!=='date')closeDate();
      if(!target)return;
      const {key,id,range}=target.dataset;
      switch(action){
        case 'date':
          if(root.querySelector('.ldatepop'))closeDate();
          else form.insertAdjacentHTML('beforeend',datePop(draft));
          break;
        case 'cancelDate':closeDate();break;
        case 'period':changeDate(rangePreset(range));break;
        case 'setDate':{
          const full=s=>s.replace('T',' ')+(s.length===16?':00':'');
          const a=form.elements.start.value,b=form.elements.end.value;
          if(!a||!b||full(a)>full(b)){
            root.querySelector('.range-error').textContent='请检查起止时间';break;
          }
          changeDate({range:'custom',start:full(a),end:full(b)});break;
        }
        case 'refresh':request({});break;
        case 'reset':ui.draft=null;ui.limits={};ui.open.clear();ui.top=0;send('logs',{});break;
        case 'allTime':request({range:'all',kind:'',q:'',status:'',page:1},true,false);break;
        case 'export':send('logsExport',{...p});break;
        case 'sort':request({asc:!p.asc,page:1},true);break;
        case 'merge':case 'group':request({[action]:!p[action],page:1},true);break;
        case 'prev':case 'next':request({page:p.page+(action==='prev'?-1:1)},true);break;
        case 'expand':for(const k of keys){if(all)ui.open.delete(k);else ui.open.add(k);}redraw();break;
        case 'branch':case 'fold':if(ui.open.has(key))ui.open.delete(key);else ui.open.add(key);redraw();break;
        case 'more':ui.limits[key]=+target.dataset.size;request({});break;
        case 'detail':ui.picked=id;request({detail:+id});break;
        case 'close':hideDetail();break;
        case 'chat':if(data.detail?.name){hideDetail();send('chat',{name:data.detail.name});}break;
        case 'copy':copy(root.querySelector('.detailtray'),target);break;
      }
    };
  };
})();
