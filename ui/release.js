/* Only text and known commands cross the release boundary. */
(() => {
  'use strict';
  const e = v => esc(String(v ?? ''));
  const bell = '<svg class="ic" aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8"><path d="M3 9h4l13-5v15L7 14H3a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1Zm4 0v5l2 6h4l-2-4.4M22 10v3"/></svg>';
  const ctl=(op,text,cls='')=>'<button type="button" data-rel="'+op+'" class="'+cls+'">'+text+'</button>';
  let active=null, latest=null, manual=0;
  const prompted=new Set();
  const status={downloading:'正在下载',verifying:'正在校验安装包',preparing:'正在准备安装',
    cancelling:'正在取消',ready:'安装并重启',installing:'正在重启',error:'更新失败'};
  const job=r=>r.install?.version===r.update?.version?r.install||{}:{};
  const locked=r=>!['idle','error',undefined].includes(job(r).phase);
  const dirty=()=>!!document.querySelector('.pref-state')?.textContent ||
    [...document.querySelectorAll('.rel-source')].some(el=>el.value.trim()!==latest.source);
  const mb=n=>(n/1048576).toFixed(1)+' MB';
  function apply(dialog){
    dialog.proceed=false;
    if(dirty()){
      dialog.querySelector('.rel-hint').textContent='请先保存或放弃设置中的更改，再安装并重启。';
      return;
    }
    send('releaseApply',{version:dialog.version});
    dialog.querySelectorAll('button').forEach(b=>b.disabled=true);
  }
  function paint(dialog){
    const r=latest,u=r.update;
    if(!u||u.version!==dialog.version){dialog.close();return}
    const j=job(r),phase=j.phase||'idle', direct=r.install?.available;
    const bar=dialog.querySelector('.rel-hint'),foot=dialog.querySelector('footer');
    const downloading=['downloading','verifying','preparing','cancelling'].includes(phase);
    const installing=phase==='installing';
    const warn=!!j.error;
    let text=j.error||r.install?.reason||'下载并校验后将自动重启，已有数据和任务会保留。';
    let buttons='';
    if(downloading){
      const received=Number(j.received)||0,total=Number(j.total)||0;
      const percent=total?Math.min(100,Math.floor(100*received/total)):0;
      const detail=total?mb(received)+' / '+mb(total)+'　'+percent+'%':received?mb(received):'正在连接…';
      bar.innerHTML='<div class="spread"><b>'+status[phase]+'</b><span>'+detail+'</span></div>'+
        '<progress aria-label="更新进度" max="100" '+(total?'value="'+percent+'"':'')+'></progress>';
      buttons=(phase==='cancelling'?'':ctl('cancel','取消下载','btn'))+ctl('close','转到后台','btn primary');
    }else{
      if(phase==='ready'){
        text=j.error||'安装包已通过校验。安装时助手会自动重启。';
        buttons=ctl('cancel','取消更新','btn')+ctl('close','稍后','btn')+
          ctl('apply',I('refresh',16)+' 安装并重启','btn primary');
      }else if(installing){
        text='正在切换到新版本，请稍候…';
        buttons='<button type="button" disabled class="btn primary">正在重启…</button>';
      }else{
        buttons=ctl('close','取消','btn')+ctl('ignore','跳过此版本','btn')+
          (direct?ctl('install',I('download',16)+(warn?' 重新下载':' 立即更新'),'btn primary'):
          ctl('open',I('link',16)+' 查看发布页','btn primary'));
      }
      bar.innerHTML=I(warn?'alert':phase==='ready'?'done':'info',15)+'<span>'+e(text)+'</span>';
    }
    bar.className='rel-hint'+(warn?' rel-error':downloading?' rel-progress':'');
    if(foot._html!==buttons){foot.innerHTML=buttons;foot._html=buttons}
    dialog.querySelector('header button').disabled=installing;
    foot.querySelectorAll('button[data-rel]').forEach(b=>b.disabled=!!r.busy&&b.dataset.rel!=='close');
    if(phase==='error'||phase==='cancelling')dialog.proceed=false;
    if(phase==='ready'&&dialog.open&&dialog.proceed&&!warn)apply(dialog);
  }
  function showModal(mode){
    const listing=mode==='notices', u=latest.update;
    if(!listing&&!u)return;
    if(active)active.close();
    const dialog=active=document.createElement('dialog');
    dialog.className='rel-modal'+(listing?'':' rel-upgrade');
    dialog.setAttribute('aria-labelledby','rel-heading');
    const header='<header><div class="inline g12">'+(listing?'':'<div class="rel-app">'+mark+'</div>')+
      '<h2 id="rel-heading">'+(listing?'公告中心':'发现新版本')+'</h2></div>'+ctl('close',I('close',18),'act')+'</header>';
    if(listing){
      const rows=(latest.notices||[]).map(n=>'<article><div class="rel-when">'+e(n.date)+(n.read?'':'<i></i>未读')+'</div><h3>'+e(n.title)+'</h3><p>'+e(n.body)+'</p></article>').join('');
      dialog.innerHTML=header+'<div class="rel-copy">'+(rows||'<p>暂无公告</p>')+'</div><footer>'+ctl('close','知道了','btn primary')+'</footer>';
    }else{
      dialog.version=u.version;
      prompted.add(u.version);
      const groups=(u.changes||[]).map(g=>'<section><h4>'+e(g.title)+'</h4><ul>'+
        g.items.map(s=>'<li>'+e(s)+'</li>').join('')+'</ul></section>').join('');
      dialog.innerHTML=header+'<div class="rel-copy" tabindex="0"><article>'+
        '<div class="rel-versions"><div><small>当前版本</small><b>v'+e(latest.version)+'</b></div>'+I('arrow',21)+
        '<div class="rel-target"><small>新版本</small><b>v'+e(u.version)+'</b></div><time>'+e(u.date)+'</time></div>'+
        '<h3>'+e(u.title||'更新内容')+'</h3>'+(u.notes?'<p>'+e(u.notes)+'</p>':'')+groups+'</article></div>'+
        '<div class="rel-hint" role="status"></div><footer></footer>';
      paint(dialog);
    }
    dialog.querySelector('header button').setAttribute('aria-label','关闭');
    dialog.oncancel=ev=>{if(dialog.version&&job(latest).phase==='installing')ev.preventDefault()};
    dialog.onclick=ev=>{
      const button=ev.target.closest('[data-rel]'),op=button?.dataset.rel;
      if(!op||button.disabled)return;
      const version=dialog.version;
      if(op==='install'){
        if(dirty()){
          dialog.querySelector('.rel-hint').textContent='请先保存或放弃设置中的更改，再开始更新。';
          return;
        }
        dialog.proceed=true;
        button.disabled=true;
        send('releaseInstall',{version});
        return;
      }
      if(op==='apply'){apply(dialog);return}
      dialog.proceed=false;
      if(op==='cancel')send('releaseCancel');
      if(op==='ignore')send('releaseIgnore',{version});
      if(op==='open')send('releaseOpen',{version});
      dialog.close();
    };
    dialog.onclose=()=>{dialog.proceed=false;if(dialog===active)active=null;dialog.remove()};
    document.body.append(dialog);
    dialog.showModal();
    if(listing&&latest.unread)send('releaseRead',{id:null});
  }
  function sync(r){
    latest=r;
    const manualCheck=(r.manual||0)>manual;
    manual=r.manual||0;
    if(active?.version&&active.open)paint(active);
    const u=r.update;
    if(!u||u.ignored||r.busy||r.error||!r.canPrompt||active||locked(r)||dirty())return;
    if(manualCheck||(r.auto&&!prompted.has(u.version)))showModal('version');
  }
  function bind(box){
    box.addEventListener('click',ev=>{
      const op=ev.target.closest('[data-rel]')?.dataset.rel;
      if(!op)return;
      if(op==='check')send('releaseCheck');
      if(op==='notices'||op==='version')showModal(op);
      if(op==='default')box.querySelector('.rel-source').value=latest.defaultSource;
      if(op==='save')send('releaseSettings',{url:box.querySelector('.rel-source').value.trim(),auto:box.querySelector('.rel-auto').checked});
    });
  }
  window.releaseHome=(box,r)=>{
    if(!r){box.hidden=true;return}
    sync(r);
    const u=r.update&&(!r.update.ignored||locked(r))?r.update:null;
    const first=r.notices.find(n=>!n.read)||r.notices[0];
    const html=ctl('notices',bell+'<b>公告</b>'+(r.unread?'<i aria-label="未读"></i>':'')+
      '<span class="clip">'+e(first?.title||'暂无公告')+'</span>'+I('right',15),'rel-news')+
      (u?ctl('version',I('download',15)+' '+(status[job(r).phase]||'发现新版本')+' '+e(u.version)+I('right',14),'rel-new'):
       '<time>'+e(first?.date||'')+'</time>');
    box.hidden=false;
    if(!box._bound){box._bound=true;bind(box)}
    if(box._content!==html){box.innerHTML=html;box._content=html}
  };
  window.releaseSettings=(box,r)=>{
    if(!r){box.hidden=true;return}
    latest=r;box.hidden=false;
    if(!box._bound){
      box._bound=true;
      box.innerHTML='<div class="rel-title"><div class="rel-app">'+mark+'</div><div><h2>版本与更新</h2><small>当前版本 '+e(r.version)+'</small></div>'+
        ctl('check',I('refresh',15)+' 检查更新','btn')+'</div><div class="rel-result" role="status"></div>'+
        '<div class="rel-options"><label><input class="rel-auto" type="checkbox" role="switch">自动检查更新和公告</label>'+
        ctl('notices','查看公告 '+I('right',14),'h-link')+'</div>'+
        '<details><summary>更新源设置</summary><label>发布文件地址<input class="rel-source" type="url" autocomplete="off" spellcheck="false" placeholder="https://…/feed.json"></label>'+
        '<div class="rel-save">'+ctl('default','恢复官方地址','h-link')+ctl('save','保存地址','btn')+'</div></details>';
      bind(box);
      box.querySelector('.rel-auto').onchange=ev=>send('releaseSettings',{url:latest.source,auto:ev.target.checked});
    }
    const source=box.querySelector('.rel-source');
    if(box._url!==r.source){source.value=r.source;box._url=r.source}
    const auto=box.querySelector('.rel-auto');
    const disabled=r.busy||locked(r);
    auto.checked=r.auto;auto.disabled=disabled;
    box.querySelectorAll('.rel-source,[data-rel=save],[data-rel=default]').forEach(el=>el.disabled=disabled);
    const check=box.querySelector('[data-rel=check]');
    check.disabled=disabled;
    check.classList.toggle('rel-checking',r.busy);
    const text=r.busy?'正在检查更新…':status[job(r).phase]||r.error||r.status;
    const result='<div><span>'+e(text)+'</span>'+(r.checked?'<small>上次成功检查　'+e(r.checked)+'</small>':'')+'</div>'+
      (r.update?ctl('version',(locked(r)?'查看进度':'查看 v'+e(r.update.version))+I('right',14),'h-link'):'');
    if(box._result!==result){box.querySelector('.rel-result').innerHTML=result;box._result=result}
    sync(r);
  };
})();
