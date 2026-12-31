/* SparkMate dashboard and local account preferences. */
(() => {
  'use strict';
  const E = v => esc(String(v ?? '')).replace(/"/g,'&quot;').replace(/'/g,'&#39;');
  const icon = (k,s=16) => I(k,s);
  const pad = n => String(n).padStart(2,'0');
  const button = (action,label,cl='btn',extra='') =>
    '<button type="button" class="'+cl+'" data-home="'+action+'" '+extra+'>'+label+'</button>';
  const brand = '<svg viewBox="0 0 24 24" aria-hidden="true">'+
    ['#36f2f0','#ff456c','#fff'].map((color,i)=>'<path fill="'+color+'" transform="translate('+[-1,1,0][i]+' '+[-1,1,0][i]+')" d="M15 3A6.7 6.7 0 0 0 21 9V12A10 10 0 0 1 15 10V16A6.1 6.1 0 1 1 9.9 10V13.3A3 3 0 1 0 11.7 16V3Z"/>').join('')+'</svg>';
  const watermark='<svg class="water" viewBox="0 0 256 256" aria-hidden="true"><path fill="#fffdf5" d="M109 36A79 79 0 0 1 109 148L55 202A79 79 0 0 1 55 90Z M168 78A79 79 0 0 1 168 190L136 222A79 79 0 0 1 136 110Z"/></svg>';
  let timer,chartObserver;

  function account(data) {
    const inside=data.account==='in', outside=data.account==='out';
    const label=inside?'已登录':outside?(data.remembered?'登录已失效':'未登录'):'待确认';
    const recheck=button('refresh',icon('refresh',15)+'重新检测','softbtn');
    const login=button(inside?'logout':'login',inside?'退出登录':outside&&data.remembered?'重新登录':'登录抖音',
                       'softbtn '+(inside?'':'emphasis'));
    const hint=data.syncNote||(outside?'登录后自动同步好友和会话':
      data.synced?'上次同步 '+data.synced:'正在检查登录状态');
    const amount=(list)=>inside?(list?.length||(data.synced?'0':'—')):'—';
    return '<div class="spread"><div class="inline g12"><div class="dy-mark">'+brand+'</div><div>'+
      '<div class="inline g12"><b>抖音账号</b><span class="account-pill '+(inside?'online':outside?'expired':'checking')+
      '"><i></i>'+label+'</span></div><small>上次检测　'+E(data.checked||'—')+'</small></div></div>'+
      '<div class="inline g10">'+recheck+login+'</div></div>'+
      '<div class="userfoot"><span>好友 <b>'+amount(data.friends)+'</b> 人</span><span>会话 <b>'+amount(data.recent)+
      '</b> 个</span><span class="sync-note" role="status" title="'+E(hint)+'">'+E(hint)+'</span></div>';
  }

  function clock(root) {
    clearTimeout(timer);
    function tick() {
      if(!root.isConnected)return;
      const d=new Date();
      const minute=pad(d.getHours())+':'+pad(d.getMinutes());
      const watch=root.querySelector('.watch');
      if(watch.dataset.minute!==minute) {
        watch.dataset.minute=minute;
        watch.innerHTML=pad(d.getHours())+'<span>:</span>'+pad(d.getMinutes())+'<em></em>';
        root.querySelector('.cal').innerHTML=icon('calendar',16)+' '+d.getFullYear()+' 年 '+(d.getMonth()+1)+' 月 '+
          d.getDate()+' 日　星期'+'日一二三四五六'[d.getDay()];
      }
      watch.querySelector('em').textContent=':'+pad(d.getSeconds());
      timer=setTimeout(tick,1010-d.getMilliseconds());
    }
    tick();
  }

  function groupJobs(jobs) {
    const groups=new Map();
    for(const job of jobs) {
      if(!groups.has(job.hm))groups.set(job.hm,[]);
      groups.get(job.hm).push(job);
    }
    return [...groups].sort(([a],[b])=>a.localeCompare(b));
  }

  function metrics(jobs,groups) {
    const sent=jobs.filter(j=>j.status==='已发出'||j.manualSent);
    const manual=sent.filter(j=>j.manualSent).length;
    const scheduled=sent.filter(j=>j.status==='已发出').length;
    const reminded=jobs.filter(j=>j.status==='已提醒');
    // A completed reminder stays a reminder after a change to tomorrow's mode.
    const automatic=jobs.filter(j=>j.status==='已发出'||(j.mode==='自动发送'&&j.status!=='已提醒'));
    const pending=jobs.filter(j=>j.category==='待执行');
    const needs=jobs.filter(j=>j.category==='需关注');
    const next=groups.find(([,rows])=>rows.some(r=>r.status==='等待'));
    const active=jobs.some(j=>['排队中','执行中'].includes(j.status));
    const sub=next?'下次执行　'+next[0]:active?'当前批次执行中':jobs.length?'今日暂无后续安排':'尚未安排任务';
    const percentage=automatic.length?Math.floor(100*scheduled/automatic.length):0;
    const ring='<div class="h-ring"><svg viewBox="0 0 106 106" fill="none" stroke="white" stroke-width="8" aria-hidden="true">'+
      '<circle opacity=".25" cx="53" cy="53" r="46"/>'+(percentage?'<circle cx="53" cy="53" r="46" transform="rotate(-90 53 53)" pathLength="100" stroke-dasharray="'+
      percentage+' 100" stroke-linecap="round"/>':'')+'</svg><div><b>'+(automatic.length?scheduled+'/'+automatic.length:'—')+'</b><small>'+(automatic.length?'自动发出':reminded.length&&reminded.length===jobs.length?'定时仅提醒':'无自动任务')+'</small></div></div>';
    const card=(label,items,cl,symbol,note)=>button('tasks',
      '<span class="cap"><span class="lead center '+cl+'">'+icon(symbol,18)+'</span>'+label+'</span><span class="num">'+items.length+
      '</span><small title="'+E(note)+'">'+E(note)+'</small><span class="corner">'+icon('right',15)+'</span>',
      'h-card metric','data-category="'+label+'"');
    const breakdown=(items,field,empty)=>{
      const map=new Map();
      for(const item of items)map.set(item[field],(map.get(item[field])||0)+1);
      return map.size?[...map].map(([name,n])=>name+' '+n+(map.size===1?' 项':'')).join(' · '):empty;
    };
    return button('tasks',watermark+'<div class="h-primary-text"><div class="h-cap">今日任务</div><div class="h-number num">'+
      jobs.length+'<span>项</span></div><div class="h-next">'+E(sub)+'</div></div>'+ring,'h-primary')+
      card('已发出',sent,'green','done',sent.length?[scheduled?'自动 '+scheduled:'',manual?'手动 '+manual:''].filter(Boolean).join(' · '):'暂无发送记录')+
      card('已提醒',reminded,'purple','bell',reminded.length?'定时提醒已触发':'暂无提醒记录')+
      card('待执行',pending,'blue','clock',breakdown(pending,'mode','暂无待执行任务'))+
      card('需关注',needs,'amber','alert',breakdown(needs,'status','暂无异常'));
  }

  function trend(series,sw=570,sh=195) {
    const values=series.slice(-7).map(t=>({day:t.day,n:Math.max(0,Number(t.count)||0)}));
    const total=values.reduce((n,t)=>n+t.n,0);
    let html='<div class="spread"><h2>任务触发趋势</h2><small class="inline g6">'+icon('calendar',15)+'近 7 天</small></div>'+
      '<div class="h-summary">累计触发 <b>'+total+'</b> 项任务</div>';
    if(!values.length)return html+'<div class="h-nochart">暂无触发记录</div>';
    const high=Math.max(4,...values.map(t=>t.n));
    const multiple=Math.pow(10,Math.floor(Math.log10(high/4)));
    const step=[1,2,2.5,3,4,5,6,8,10].map(x=>Math.ceil(x*multiple)).find(x=>x>=high/4);
    const left=19+String(step*4).length*8, width=sw-20-left;
    const bottom=sh-27,unit=(bottom-17)/4;
    const points=values.map((t,i)=>({...t,x:values.length>1?left+width*i/(values.length-1):sw-20,y:bottom-unit*t.n/step}));
    let line='M'+points[0].x+' '+points[0].y;
    for(let n=1;n<points.length;n++){
      const a=points[n-1],b=points[n],cx=(a.x+b.x)/2;
      line+=' C'+cx+' '+a.y+' '+cx+' '+b.y+' '+b.x+' '+b.y;
    }
    const grid=[0,1,2,3,4].map(i=>'<path class="gridline" d="M'+left+' '+(bottom-unit*i)+'h'+width+'"/>'+
      '<text class="ticks" x="3" y="'+(bottom+4-unit*i)+'">'+i*step+'</text>').join('');
    const labels=points.map(({x,y,n,day},i)=>{
      const last=i===points.length-1;
      return '<g class="h-pt" tabindex="0" role="img" aria-label="'+E(day)+'，触发 '+n+' 项">'+
        '<title>'+E(day)+' 触发 '+n+' 项</title>'+
        (last?'<path d="M'+x+' '+y+'V'+bottom+'" stroke="#fcad8d" stroke-dasharray="3 3"/>'+
        '<circle cx="'+x+'" cy="'+y+'" r="10" fill="#ffe6d9"/>':'')+
        '<circle cx="'+x+'" cy="'+y+'" r="4.5" stroke="#fb5a2d" stroke-width="2.4" fill="'+(last?'#ff582e':'white')+'"/>'+
        '<text class="ticks '+(last?'today':'')+'" x="'+x+'" y="'+(sh-4)+'" text-anchor="middle">'+(last?'今天':E(day))+'</text>'+
        '<rect x="'+(x-17)+'" y="6" width="34" height="'+bottom+'" fill="transparent"/>'+
        '<text class="hover-value" x="'+x+'" y="'+(y-13)+'" text-anchor="middle">'+n+'</text></g>';
    }).join('');
    return html+'<svg class="trend" viewBox="0 0 '+sw+' '+sh+'" preserveAspectRatio="none" aria-label="过去七天定时触发次数">'+
      '<defs><linearGradient id="sm-area" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#ff6635" stop-opacity=".18"/>'+
      '<stop offset="1" stop-color="#ff6635" stop-opacity=".01"/></linearGradient></defs>'+
      grid+'<path d="'+line+'V'+bottom+'H'+left+'Z" fill="url(#sm-area)"/><path d="'+line+
      '" stroke="#fb5a2d" fill="none" stroke-width="3.2" stroke-linecap="round"/>'+labels+'</svg>';
  }

  function drawChart(chart) {
    const svg=chart.querySelector('.trend');
    replaceIfChanged(chart,trend(chart.series,svg?.clientWidth||570,svg?.clientHeight||195));
  }

  function streaks(recent) {
    const counts=[0,0,0,0,0], colors=['#fa5b2d','#ffbf61','#db667d','#b3bdce','#e7eaf1'];
    const labels=['有火花','重燃中','即将消失','未点亮','未识别'];
    let canRecover=false;
    for(const item of recent) {
      const value=String(item.streak??'').trim();
      const category=item.ambiguous||!value?4:/\d+\s*天后消失|即将消失|即将熄灭/.test(value)?2:
        isRecoveringStreak(value)?1:
        /灰|未点亮|待点亮|已熄灭|已断|已中断|未开启|没有|无火花/.test(value)?3:
        /^(?:火花\s*)?[1-9]\d*\s*(?:天)?$/.test(value)||
        /已点亮|持续中|已燃起|已恢复|已重燃|已复燃|已续|橙色火花|待续火花/.test(value)?0:4;
      if(category===1&&/可恢复/.test(value))canRecover=true;
      counts[category]++;
    }
    if(canRecover)labels[1]='重燃 / 可恢复';
    const density=counts[2]&&counts[3]?' five':counts[2]||counts[3]?' four':'';
    let offset=0;
    const segments=counts.map((n,i)=>{
      if(!n)return '';
      const part=100*n/recent.length;
      const draw='<circle cx="80" cy="80" r="67" stroke="'+colors[i]+'" pathLength="100" stroke-dasharray="'+
        (part===100?100:Math.max(part-.65,part*.65))+' 100" stroke-dashoffset="-'+offset+'"/>';
      offset+=part;
      return draw;
    }).join('');
    return '<div class="spread"><h2>火花状态</h2><small>最近会话</small></div>'+
      '<div class="h-legend"><div class="h-donut center"><svg viewBox="0 0 160 160" fill="none" stroke-width="17" aria-hidden="true" transform="rotate(-90)">'+
      (segments||'<circle cx="80" cy="80" r="67" stroke="#e7eaf1"/>')+'</svg><div><b>'+recent.length+
      '</b><small>个会话</small></div></div><div class="h-key'+density+'">'+counts.map((n,i)=>(i===2||i===3)&&!n?'':
      '<div class="spread"><i style="background:'+colors[i]+'"></i><span>'+labels[i]+'</span><b>'+n+'</b></div>').join('')+
      '</div></div><p class="h-foot">'+icon('info',14)+'未识别表示会话中没有读到明确的火花信息</p>';
  }

  function timeline(groups,jobs) {
    const heading='<div class="spread"><h2>今日执行安排</h2>'+button('tasks','查看全部任务 '+icon('right',15),'h-link')+'</div>';
    if(!groups.length)return heading+'<div class="h-noschedule"><span>'+ (jobs.length?'任务均已暂停':'今天还没有安排任务')+
      '</span>'+button(jobs.length?'tasks':'create',jobs.length?'管理任务':'新建任务','btn accent')+'</div>';
    const next=groups.findIndex(([,rows])=>rows.some(j=>j.status==='等待'));
    const points=groups.map(([hm,rows],i)=>{
      const warn=rows.filter(j=>j.category==='需关注');
      const busy=rows.find(j=>['排队中','执行中'].includes(j.status));
      const done=rows.every(j=>j.category==='已完成');
      const reminded=rows.filter(j=>j.status==='已提醒').length;
      const title=warn.length?(warn.every(x=>x.status===warn[0].status)?warn[0].status:'需关注'):
        busy?busy.status:!done?'待执行':reminded===rows.length?'仅提醒':
        reminded?'含 '+reminded+' 项提醒':rows.every(j=>j.status==='已发出')?'已发出':'已执行';
      const status=warn.length?'warn':busy?'now':done?(reminded===rows.length?'reminded':'done'):i===next?'next':'wait';
      return button('time','<b>'+E(hm)+(i===next?'<span class="next-label">下一批</span>':'')+
        '</b><i class="mini">'+(status==='reminded'?icon('bell',11):done?icon('check',12):warn.length?'!':'')+'</i><small>'+rows.length+
        ' 项任务 <span class="divider">·</span><span>'+E(title)+'</span></small>','h-point '+status,
        'data-hm="'+E(hm)+'" aria-label="查看 '+E(hm)+' 的 '+rows.length+' 项任务"');
    }).join('');
    return heading+'<div class="h-timeline" style="--points:'+Math.max(4,groups.length)+'">'+points+'</div>';
  }

  function action(event) {
    const target=event.target.closest('button[data-home]');
    if(!target||target.disabled)return;
    const {home,category,hm}=target.dataset;
    switch(home) {
      case 'tasks':navigate('tasks',category?{category}:{});break;
      case 'time':navigate('tasks',{q:hm});break;
      case 'create':case 'presets':case 'logs':navigate(home);break;
      case 'login':case 'logout':case 'refresh':case 'openData':case 'clearCache':case 'pauseAll':send(home,{});break;
    }
  }

  function replaceIfChanged(node, value) {
    if(node._lastView!==value) {
      node.innerHTML=value;
      node._lastView=value;
      return true;
    }
    return false;
  }

  window.renderHome=(page,data)=>{
    let root=page.querySelector('.sm-home');
    if(!root){
      page.innerHTML='<div class="sm-home"><div class="h-mast"><div class="timebox">'+
        '<div class="watch" role="timer"></div><div class="cal"></div></div><div class="sm-account h-card"></div></div>'+
        '<div class="rel-bar" hidden></div><div class="h-hero"></div><div class="h-plots"><section class="h-card h-chart"></section>'+
        '<section class="h-card h-ratio"></section></div><section class="h-card h-schedule"></section>'+
        '<p class="h-meta">'+icon('info',14)+'这里只统计定时任务。提醒不会发送消息，手动发送结果请查看运行日志。</p></div>';
      root=page.querySelector('.sm-home');
      root.onclick=action;
      clock(root);
      const chart=root.querySelector('.h-chart');
      chartObserver?.disconnect();
      chartObserver=new ResizeObserver((_,observer)=>{
        if(!chart.isConnected)observer.disconnect();
        else drawChart(chart);
      });
      chartObserver.observe(chart);
    }
    const jobs=(data.jobs||[]).filter(j=>j.mode!=='暂停');
    const groups=groupJobs(jobs);
    replaceIfChanged(root.querySelector('.sm-account'),account(data));
    window.releaseHome?.(root.querySelector('.rel-bar'),data.release);
    replaceIfChanged(root.querySelector('.h-hero'),metrics(jobs,groups));
    const chart=root.querySelector('.h-chart');
    chart.series=data.trend||[];
    drawChart(chart);
    replaceIfChanged(root.querySelector('.h-ratio'),streaks(data.account==='in'?data.recent||[]:[]));
    if(replaceIfChanged(root.querySelector('.h-schedule'),timeline(groups,data.jobs||[]))){
      const line=root.querySelector('.h-timeline'), next=line?.querySelector('.h-point.next,.h-point.now');
      if(next&&next.getBoundingClientRect().right>line.getBoundingClientRect().right)
        line.scrollLeft=Math.max(0,next.getBoundingClientRect().left-line.getBoundingClientRect().left-next.offsetWidth);
    }
  };

  const policies=[
    ['仅主消息','每天使用主消息。'],
    ['每日轮换','主消息和备选文字每天轮换，一天使用一条。'],
    ['表情不可用时备选','仅在提交前找不到续火花表情时，改发第一条备选文字。发送结果不明时不会重试。']
  ];
  function readPrefs(data) {
    const [primary='[续火花]',backup='',policy='仅主消息']=data.legacy||[];
    return {primary,backup,policy};
  }
  function settingsMarkup(){
    return '<div class="mainhead"><h1>设置</h1></div><div class="pref-grid"><div class="pref-main">'+
      '<section class="panel pref-account"><h2>抖音账号</h2><div class="sm-account"></div></section>'+
      '<section class="panel rel-settings" hidden></section>'+
      '<form class="panel old-prefs" autocomplete="off"><div class="spread"><h2>旧任务消息设置</h2>'+button('presets','管理消息预设 '+icon('right',15),'h-link')+'</div>'+
      '<p class="pref-desc">仅影响使用旧版默认消息的任务。已绑定消息预设的任务保留原内容。</p>'+
      '<div class="pref-field"><div class="spread"><label for="pref-primary">主消息</label>'+
      button('sticker','使用续火花表情','h-link')+'</div><input id="pref-primary" name="primary" type="text" required placeholder="输入文字或选择续火花表情"></div>'+
      '<div class="pref-field"><label for="pref-policy">发送策略</label><div class="pref-select">'+
      '<select id="pref-policy" name="policy">'+policies.map(([v])=>'<option>'+v+'</option>').join('')+'</select>'+icon('down',14)+'</div>'+
      '<small class="pref-hint"></small></div>'+
      '<div class="pref-field"><label for="pref-backup">备选文字</label><input id="pref-backup" name="backup" type="text" placeholder="多条备选文字用 | 隔开">'+
      '<small>每条填写单行文字，多条用半角竖线 | 隔开。</small></div>'+
      '<div class="pref-save spread"><span role="status" class="pref-state"></span><div class="inline g10">'+
      button('reset','还原更改')+'<button class="btn primary" type="submit">保存设置</button></div></div></form></div>'+
      '<div class="pref-side"><section class="panel"><h2>定时执行</h2>'+
      '<div class="pref-list"></div><p class="pref-desc">按本机时间运行。请保持电脑开机、助手运行，错过的计划不会补发。</p>'+
      '<div class="pref-actions">'+button('pauseAll',icon('stop',16)+'暂停全部任务','btn pref-pause')+
      button('logs','查看运行日志 '+icon('right',15),'h-link')+'</div></section>'+
      '<section class="panel pref-data"><h2>本机数据</h2>'+
      '<p class="pref-desc">缓存好友头像、会话列表和表情图片。已打开的会话各保留近 30 天内最新 200 条消息，正文加密保存。</p>'+
      '<p class="pref-desc">清除缓存不会影响定时计划和登录状态。</p>'+
      '<div class="pref-actions">'+button('openData',icon('bag',16)+'打开数据目录')+
      button('clearCache',icon('bin',16)+'清除缓存','btn pref-clear')+'</div></section></div></div>';
  }
  function readForm(form){
    return {primary:form.elements.primary.value.trim(),
      backup:form.elements.backup.value.trim().split('|').map(v=>v.trim()).join('|'),
      policy:form.elements.policy.value};
  }
  function syncForm(form,reset=false){
    if(reset)for(const [key,value] of Object.entries(form._prefs))form.elements[key].value=value;
    const current=readForm(form);
    const changed=JSON.stringify(current)!==JSON.stringify(form._prefs);
    form.querySelector('.pref-state').textContent=changed?'有未保存的更改':'';
    form.querySelector('.pref-hint').textContent=policies.find(([p])=>p===current.policy)?.[1]||'';
    form.querySelector('button[type=submit]').disabled=!changed;
    form.querySelector('[data-home=reset]').disabled=!changed;
    form.elements.backup.required=current.policy!=='仅主消息';
  }
  function submitSettings(event){
    event.preventDefault();
    const form=event.target;
    const prefs=readForm(form);
    const {primary,backup,policy}=prefs;
    let error='',key='primary';
    if(!primary)error='请填写主消息';
    else if(policy==='表情不可用时备选'&&primary!=='[续火花]')error='该策略要求主消息为 [续火花]';
    else if((policy!=='仅主消息'&&!backup)||(backup&&backup.split('|').some(v=>!v||v==='[续火花]'))){
      error='请填写非空的备选文字，不可使用续火花表情';key='backup';
    }else if(/[\x00-\x1f]/.test(primary+backup))error='消息不能包含换行或控制字符';
    if(error){toast(error);form.elements[key].focus();return;}
    if(JSON.stringify(prefs)===JSON.stringify(form._prefs))return;
    send('settings',prefs);
  }
  window.renderSettings=(page,data,first)=>{
    let root=page.querySelector('.sm-settings');
    const fresh=first||!root;
    if(fresh) {
      page.innerHTML='<div class="sm-settings">'+settingsMarkup()+'</div>';
      root=page.querySelector('.sm-settings');
      const form=root.querySelector('form');
      root.onclick=event=>{
        const op=event.target.closest('button[data-home]')?.dataset.home;
        if(op==='sticker'){form.elements.primary.value='[续火花]';syncForm(form);}
        else if(op==='reset')syncForm(form,true);
        else action(event);
      };
      form.onsubmit=submitSettings;
      form.oninput=form.onchange=()=>syncForm(form);
    }
    const form=root.querySelector('form');
    window.releaseSettings?.(root.querySelector('.rel-settings'),data.release);
    const values=readPrefs(data),wasClean=!fresh&&JSON.stringify(readForm(form))===JSON.stringify(form._prefs);
    const changed=JSON.stringify(values)!==JSON.stringify(form._prefs);
    form._prefs=values;
    if(changed)syncForm(form,fresh||wasClean);
    replaceIfChanged(root.querySelector('.sm-account'),account(data));
    const enabled=(data.jobs||[]).filter(j=>j.mode!=='暂停');
    const pause=root.querySelector('[data-home=pauseAll]');
    pause.disabled=!enabled.length&&!data.queued;
    pause.title=pause.disabled?'当前没有可暂停的任务':'暂停所有计划并取消排队中的任务，正在发送的消息会继续执行';
    const list=[['自动发送',enabled.filter(j=>j.mode==='自动发送').length+' 项'],
      ['到点提醒',enabled.filter(j=>j.mode==='提醒').length+' 项'],['队列中',(data.queued||0)+' 项']];
    replaceIfChanged(root.querySelector('.pref-list'),list.map(([k,v])=>
      '<div class="spread"><span>'+k+'</span><b>'+E(v)+'</b></div>').join(''));
  };
})();
