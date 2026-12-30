/* Only text and known commands cross the release boundary. */
(() => {
  'use strict';
  const e = v => esc(String(v ?? ''));
  const bell = '<svg class="ic" aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8"><path d="M3 9h4l13-5v15L7 14H3a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1Zm4 0v5l2 6h4l-2-4.4M22 10v3"/></svg>';
  const ctl=(op,text,cls='')=>'<button type="button" data-rel="'+op+'" class="'+cls+'">'+text+'</button>';
  let active=null, latest=null;
  const titleFor=r=>'SparkMate '+e(r.version);
  function showModal(mode) {
    if(active)active.close();
    const dialog=document.createElement('dialog');
    active=dialog;
    dialog.className='rel-modal';
    const notices=latest.notices||[],u=latest.update;
    const listing=mode==='notices';
    const version=u?.version;
    const rows=notices.map(n=>'<article><div class="rel-when">'+e(n.date)+(n.read?'':'<i></i>未读')+'</div><h3>'+e(n.title)+'</h3><p>'+e(n.body)+'</p></article>').join('');
    dialog.innerHTML='<header><h2>'+(listing?'公告中心':'版本更新')+'</h2>'+ctl('close',I('close',18),'act')+'</header>'+
      '<div class="rel-copy">'+(listing?(rows||'<p>暂无公告</p>'):'<article><div class="rel-when">'+e(u.date)+'</div><h3>'+titleFor(u)+'</h3><strong>'+e(u.title)+'</strong><p>'+e(u.notes)+'</p></article>')+'</div>'+
      '<footer>'+(listing?ctl('close','知道了','btn primary'):ctl('ignore','忽略此版本','btn')+ctl('open',I('download',16)+' 前往下载','btn primary'))+'</footer>';
    dialog.querySelector('header button').setAttribute('aria-label','关闭');
    dialog.onclick=ev=>{
      const op=ev.target.closest('[data-rel]')?.dataset.rel;
      if(!op)return;
      if(op==='ignore')send('releaseIgnore',{version});
      if(op==='open')send('releaseOpen',{version});
      dialog.close();
    };
    dialog.onclose=()=>{if(dialog===active)active=null;dialog.remove()};
    document.body.append(dialog);dialog.showModal();
    if(listing&&latest.unread)send('releaseRead',{id:null});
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
    latest=r;
    const u=r.update&&!r.update.ignored?r.update:null;
    const first=r.notices.find(n=>!n.read)||r.notices[0];
    const html=ctl('notices',bell+'<b>公告</b>'+(r.unread?'<i aria-label="未读"></i>':'')+
      '<span class="clip">'+e(first?.title||'暂无公告')+'</span>'+I('right',15),'rel-news')+
      (u?ctl('version',I('download',15)+' 发现新版本 '+e(u.version)+I('right',14),'rel-new'):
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
    auto.checked=r.auto;auto.disabled=r.busy;
    const check=box.querySelector('[data-rel=check]');
    check.disabled=r.busy;
    check.classList.toggle('rel-checking',r.busy);
    const text=r.busy?'正在检查更新…':r.error||r.status;
    const result='<div><span>'+e(text)+'</span>'+(r.checked?'<small>上次成功检查　'+e(r.checked)+'</small>':'')+'</div>'+
      (r.update?ctl('version','查看 '+e(r.update.version)+' 版本','h-link'):'');
    if(box._result!==result){box.querySelector('.rel-result').innerHTML=result;box._result=result}
  };
})();
