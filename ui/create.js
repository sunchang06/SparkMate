/* Creation form for saved message groups. Only the backend can create jobs. */
(() => {
  'use strict';
  let data, root, state, picker, people, catalog, lastSnapshot, lastMedia;
  const $ = selector => root.querySelector(selector);
  const safe = text => esc(String(text ?? ''));
  const match = text => String(text || '').trim().toLocaleLowerCase();
  const selected = () => data.presets.find(p => p.id === state.preset);
  const unavailable = p => !p.items?.length || presetUnavailable(p, data.catalog);
  const button = (cmd, label, style='', attrs='') =>
    `<button type="button" class="${style}" data-ct="${cmd}" ${attrs}>${label}</button>`;
  const search = (id, name) => `<label class="ct-search">${I('search',16)}
    <input type="search" id="${id}" placeholder="${name}" aria-label="${name}" autocomplete="off"></label>`;
  const link = (cmd, label) => button(cmd,label,'ct-link');
  const title = (index, label) => `<div class="inline g10"><span class="ct-step">${index}</span><h2>${label}</h2></div>`;
  const validTime = hm => /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(hm);

  function roster() {
    const result = new Map();
    for (const list of [data.friends, data.recent]) {
      const seen = new Set();
      for (const row of list || []) {
        const n = row.name;
        if (!n) continue;
        result.set(n, {name:n, ambiguous:!!(row.ambiguous || result.get(n)?.ambiguous || seen.has(n))});
        seen.add(n);
      }
    }
    return result;
  }

  function mount(page, seed) {
    const time = new Date(Date.now()+600000);
    const hm = [time.getHours(),time.getMinutes()].map(v=>String(v).padStart(2,'0')).join(':');
    state = {
      names:[...new Set((seed.names || []).filter(n=>typeof n==='string' && n.trim()))],
      hm:validTime(seed.hm) ? seed.hm : hm,
      mode:['提醒','自动发送','暂停'].includes(seed.mode) ? seed.mode : '提醒',
      preset:seed.preset || '', version:null, preview:'', pending:false, error:''
    };
    picker = null;
    const modes = [['提醒','bell','仅提醒'],['自动发送','bolt','自动发送']];
    if (state.mode==='暂停') modes.push(['暂停','stop','暂停']);
    page.innerHTML = `<div class="ct-app">
      <header class="mainhead"><div class="inline g12">
        ${button('cancel',I('back',19),'ct-back','aria-label="返回任务列表"')}<h1>新建任务</h1></div>
        <div class="inline g12">${button('cancel','取消','btn')}${button('save','创建任务','btn primary newtask','disabled')}</div>
      </header>
      <div class="ct-layout">
        <div class="ct-left">
          <section class="panel ct-slot ct-settings">${title(1,'任务设置')}
            <div class="ct-group"><span class="ct-label">发送对象</span>
              <div class="ct-targets"><div class="ct-chips"></div>
                ${link('choose',I('adduser',17)+'选择好友')}
              </div>
            </div>
            <div class="ct-fields ct-group">
              <label><span class="ct-label">执行时间</span><span class="ct-time">
                <span class="sub">每天</span><input type="time" lang="zh-CN" id="ct-time" aria-label="执行时间" required value="${state.hm}">
                ${I('clock',16)}</span></label>
              <div><span class="ct-label">执行方式</span>
                <div class="ct-modes" role="group" aria-label="执行方式">
                  ${modes.map(([mode,key,label])=>button('mode',I(key,15)+label,'',`data-mode="${mode}"`)).join('')}
                </div>
              </div>
            </div>
          </section>
          <section class="panel ct-slot ct-presets">
            <div class="spread">${title(2,'选择消息预设')}${link('manage','管理预设'+I('link',14))}</div>
            ${search('ct-query','搜索已保存的预设')}
            <div class="ct-cards" role="group" aria-label="已保存的预设"></div>
          </section>
        </div>
        <section class="panel ct-preview">
          <div class="spread ct-preview-title"><h2>发送预览</h2><span class="ct-counter"></span></div>
          <div class="spread ct-preview-target"></div>
          <div class="ct-scene"><div class="ct-date"></div><div class="ct-messages"></div></div>
          <footer class="ct-summary">
            <div class="spread"><span class="sub">所选预设</span><b class="ct-selected"></b></div>
            <div class="spread"><span class="sub ct-multiply"></span><b class="hot ct-total"></b></div>
            <div class="ct-notice" role="status">${I('info',15)}<span></span></div>
          </footer>
        </section>
      </div>
      <dialog class="ct-dialog" aria-labelledby="ct-dialog-title">
        <header class="spread"><h2 id="ct-dialog-title">选择好友</h2>
          ${button('dismiss',I('close',19),'ct-close','aria-label="关闭选择好友"')}</header>
        ${search('ct-people-query','搜索好友或最近会话')}
        <div class="spread ct-picker-tools"><small></small><div class="inline g16">
          ${link('all','全选结果')}${link('clear','清空')}</div></div>
        <div class="ct-people"></div>
        <footer class="spread"><span class="ct-count" aria-live="polite"></span><div class="inline g10">
          ${button('dismiss','取消','btn')}${button('confirm','确认选择','btn primary')}</div></footer>
      </dialog>
    </div>`;
    root=page.firstElementChild;
    root.addEventListener('click',act);
    $('#ct-query').addEventListener('input',drawPresets);
    $('#ct-time').addEventListener('input',e=>{
      state.hm=e.target.value;
      state.error='';
      updateSummary();
    });
    $('#ct-people-query').addEventListener('input',()=>{
      $('.ct-people').scrollTop=0;
      picker.limit=60;
      drawPeople();
    });
    $('.ct-dialog').addEventListener('close',e=>{if (!e.target.open) picker=null;});
    $('.ct-people').addEventListener('scroll',e=>{
      const list=e.target;
      if (picker && picker.limit<picker.matches.length && list.scrollTop+list.clientHeight>list.scrollHeight-160) {
        picker.limit+=60;
        drawPeople();
      }
    });
    root.addEventListener('change',e=>{
      if (e.target.id==='ct-preview-name') {
        state.preview=e.target.value;
        drawTarget();
        $('#ct-preview-name')?.focus({preventScroll:true});
      } else if (picker && e.target.matches('input[data-person]')) {
        const n=e.target.dataset.person;
        if (e.target.checked) picker.names.add(n);
        else picker.names.delete(n);
        updatePicker();
      }
    });
  }

  function drawTargets() {
    const names=state.names;
    const first=names.slice(0,2);
    $('.ct-chips').innerHTML=first.map(n=>`<span class="ct-chip" title="${safe(n)}">
      ${avatar(n,27)}<span class="ct-clip">${safe(n)}</span>
      ${button('remove',I('close',14),'ct-remove',`data-name="${safe(n)}" aria-label="移除 ${safe(n)}"`)}
    </span>`).join('')+(names.length>first.length ? button('choose','+'+(names.length-first.length),'ct-extra','aria-label="查看全部已选好友"'):'') ||
      button('choose','可选择多位好友','ct-empty-targets');
  }

  function drawPresets() {
    const needle=match($('#ct-query').value);
    const rows=data.presets.filter(p=>!needle || [p.title,...p.items.map(i=>i.text ?? i.name)].some(s=>match(s).includes(needle)));
    const cards=$('.ct-cards');
    const focus=cards.contains(document.activeElement) ? document.activeElement.dataset.id : null;
    cards.innerHTML=rows.map(p=>{
      const bad=unavailable(p);
      const chosen=p.id===state.preset && !bad && p.version===state.version;
      const suffix=bad?'不可用':chosen?'已选':p.id===state.preset?'已更新':'';
      return button('preset',`<span class="grow"><b class="ct-clip">${safe(p.title)}</b><small>${p.items.length} 条消息</small></span>
        ${suffix?`<span class="ct-mark">${suffix}</span>`:''}`,'ct-card',
        `title="${safe(p.title)}" data-id="${safe(p.id)}" aria-pressed="${chosen}" ${bad?'disabled':''}`);
    }).join('') || `<div class="ct-empty">${data.presets.length?'没有匹配的预设':`还没有消息预设${link('manage','去创建预设')}`}</div>`;
    if (focus) [...cards.children].find(card=>card.dataset.id===focus)?.focus({preventScroll:true});
  }

  function drawTarget() {
    const names=state.names;
    if (!names.includes(state.preview)) state.preview=names[0] || '';
    const index=names.indexOf(state.preview);
    const control=names.length>1 ? `${I('down',15)}<select id="ct-preview-name" aria-label="切换预览对象">
        ${names.map(n=>`<option ${n===state.preview?'selected':''} value="${safe(n)}">${safe(n)}</option>`).join('')}</select>`:'';
    $('.ct-preview-target').innerHTML = names.length ? `<label class="inline g8 ct-who">
        ${avatar(state.preview,30)}<b class="ct-clip">${safe(state.preview)}</b>${control}</label>
        <span class="sub">预览对象 ${index+1} / ${names.length}</span>` :
      `<span class="sub">尚未选择好友</span>${link('choose','选择好友'+I('right',14))}`;
  }

  function sticker(item) {
    return `<span class="ct-sticker-item">${stickerMedia.html(item,catalog,'task',data.catalogBusy)}
      <span class="ct-clip">${safe(item.name)}</span></span>`;
  }

  function drawMessages() {
    const p=selected();
    $('.ct-counter').textContent=`每人 ${p?.items.length||0} 条`;
    $('.ct-messages').innerHTML=p?.items.map((item,i)=>`<div class="ct-message">
      <span class="ct-index">${i+1}</span>
      ${item.type==='sticker'?sticker(item):`<div class="ct-bubble">${safe(item.text)}</div>`}
      <span class="ct-me" aria-label="我">我</span></div>`).join('') ||
      '<div class="ct-empty">选择消息预设后，在这里预览发送顺序</div>';
  }

  function problem() {
    const p=selected();
    if (!validTime(state.hm)) return '请选择有效的执行时间。';
    if (state.preset && !p) return '所选预设已删除，请重新选择。';
    if (p && unavailable(p)) return '所选预设含不可用的表情，请更换预设。';
    if (p && p.version!==state.version) return '预设内容已更新，请核对预览后重新点选。';
    const invalid=state.names.find(n=>!people.has(n)||people.get(n).ambiguous);
    if (invalid) return `「${invalid}」${people.has(invalid)?'有同名对象，请设置唯一备注。':'不在当前名单中，请刷新后重新选择。'}`;
    if (state.names.includes('续火花') && p?.items.some(i=>i.type==='sticker'))
      return '好友与表情重名，请先设置唯一备注。';
    const names=new Set(state.names);
    const existing=data.jobs?.find(j=>j.hm===state.hm && names.has(j.name));
    if (existing) return `${existing.name} 在 ${state.hm} 已有任务，请调整时间。`;
    return '';
  }

  function updateSummary() {
    const p=selected(), count=p?.items.length||0, n=state.names.length;
    $('.ct-selected').textContent=p?.title || '未选择';
    $('.ct-selected').title=p?.title || '';
    $('.ct-date').textContent='每天　'+(state.hm||'--:--');
    $('.ct-multiply').textContent=`每人 ${count} 条 × ${n} 位好友`;
    $('.ct-total').textContent=state.mode==='自动发送'?`每天共 ${count*n} 条`:
      state.mode==='提醒'?`每天提醒 ${n} 次`:'已暂停';
    const issue=problem();
    const hint=state.mode==='自动发送'?'将为每位好友分别创建任务。发送结果不明确时，停止该组后续消息，等待核实。':
      state.mode==='暂停'?'任务以暂停状态创建，启用后按每天的执行时间运行。':'到点仅提醒你，不会自动发送预设中的消息。';
    const unsynced=p?.items.some(i=>i.type==='sticker' && i.id!=='builtin:fire' && !catalog.has(i.id));
    const info=$('.ct-notice');
    info.classList.toggle('ct-error',!!(issue||state.error));
    info.querySelector('span').textContent=state.error || issue ||
      (unsynced?'部分表情尚未同步，执行时会重新核对。':'')+hint;
    const submit=$('[data-ct="save"]');
    submit.textContent=state.pending?'正在创建…':n?`创建 ${n} 项任务`:'创建任务';
    submit.disabled=!!(state.pending||data.busy||issue||!p||!n);
    submit.title=issue || (!n?'请选择好友':!p?'请选择消息预设':data.busy?'正在执行其他操作，请稍候':'');
  }

  function updatePicker() {
    const {names,matches}=picker;
    const eligible=matches.filter(row=>!row.ambiguous);
    const all=$('[data-ct="all"]');
    all.disabled=!eligible.length;
    all.textContent=eligible.length && eligible.every(row=>names.has(row.name))?'取消全选':'全选结果';
    $('[data-ct="clear"]').disabled=!names.size;
    $('.ct-count').textContent=`已选 ${names.size} 人`;
    $('.ct-picker-tools small').textContent=`共 ${matches.length} 位好友`;
  }

  function drawPeople() {
    const q=match($('#ct-people-query').value);
    const names=picker.names;
    picker.matches=[...people.values()].filter(row=>match(row.name).includes(q));
    const list=$('.ct-people');
    const old=list.scrollTop, focus=list.contains(document.activeElement)?document.activeElement.dataset.person:null;
    list.innerHTML=picker.matches.slice(0,picker.limit).map(({name,ambiguous})=>
      `<label class="ct-person">
        <input type="checkbox" data-person="${safe(name)}" ${names.has(name)?'checked':''} ${ambiguous?'disabled':''}>
        ${avatar(name,34)}<span class="ct-clip" title="${safe(name)}">${safe(name)}</span>
        ${ambiguous?'<small>同名，请设置唯一备注</small>':''}
      </label>`).join('') ||
      `<div class="ct-empty">${people.size?'没有匹配的好友':data.loggedIn?'好友和最近会话尚未同步，请稍后再试':'请先登录抖音并同步好友'}</div>`;
    if (picker.matches.length>picker.limit) list.insertAdjacentHTML('beforeend',button('more','显示更多好友','ct-link ct-more'));
    list.scrollTop=old;
    if (focus) [...list.querySelectorAll('input')].find(i=>i.dataset.person===focus)?.focus({preventScroll:true});
    updatePicker();
  }

  function act(event) {
    const command=event.target.closest('[data-ct]');
    if (!command || command.disabled || state.pending) return;
    const {ct:action,id,name,mode}=command.dataset;
    state.error='';
    switch (action) {
      case 'cancel': return navigate('tasks');
      case 'manage': return navigate('presets');
      case 'choose':
        picker={names:new Set(state.names),limit:60,matches:[]};
        $('#ct-people-query').value='';
        drawPeople();
        $('.ct-dialog').showModal();
        $('.ct-people').scrollTop=0;
        return $('#ct-people-query').focus();
      case 'dismiss': return $('.ct-dialog').close();
      case 'more': picker.limit+=60; return drawPeople();
      case 'all': {
        const results=picker.matches.filter(row=>!row.ambiguous);
        const remove=results.every(row=>picker.names.has(row.name));
        for (const row of results) remove?picker.names.delete(row.name):picker.names.add(row.name);
        return drawPeople();
      }
      case 'clear': picker.names.clear(); return drawPeople();
      case 'confirm':
        state.names=[...picker.names];
        $('.ct-dialog').close();
        drawTargets();
        drawTarget();
        break;
      case 'remove':
        state.names=state.names.filter(n=>n!==name);
        drawTargets();
        drawTarget();
        break;
      case 'mode':
        state.mode=mode;
        drawMode();
        break;
      case 'preset': {
        const p=data.presets.find(row=>row.id===id);
        if (!p || unavailable(p)) return;
        state.preset=id;
        state.version=p.version;
        drawPresets();
        drawMessages();
        $('.ct-scene').scrollTop=0;
        break;
      }
      case 'save': {
        const p=selected(), issue=problem();
        if (data.busy || issue || !p || !state.names.length) return updateSummary();
        state.pending=true;
        updateSummary();
        try {
          send('saveJobs',{names:[...state.names],hm:state.hm,mode:state.mode,preset:p.id,version:state.version});
        } catch {
          window.createFailed('连接中断，未能提交任务。');
        }
        return;
      }
    }
    updateSummary();
  }

  function drawMode() {
    root.querySelectorAll('[data-mode]').forEach(btn=>btn.setAttribute('aria-pressed',String(state.mode===btn.dataset.mode)));
  }

  window.createFailed = message => {
    if (!root?.isConnected) return;
    state.pending=false;
    state.error=String(message || '任务创建失败，请检查后重试。');
    updateSummary();
  };

  window.renderCreate = (page,snapshot,seed) => {
    data=snapshot;
    const initial=seed!=null || !root || !page.contains(root);
    if (initial) mount(page,seed||{});
    // A timer/status snapshot must not close the native recipient dropdown
    // or rebuild a long picker while the user is selecting names.
    const stamp=JSON.stringify([data.presets,data.loggedIn,data.catalogBusy,data.catalog?.updated,data.catalog?.complete,
      data.catalog?.items?.map(i=>[i.id,i.name,i.available]),
      [data.friends,data.recent].map(list=>list?.map(i=>[i.name,i.ambiguous,i.avatar]))]);
    const media=stickerMedia.stamp(data.catalog);
    if (!initial && stamp===lastSnapshot) {
      if (lastMedia!==media) {
        catalog=stickerMedia.index(data.catalog);
        stickerMedia.refresh(root,catalog,data.catalogBusy);
        lastMedia=media;
      }
      return updateSummary();
    }
    lastMedia=media;
    lastSnapshot=stamp;
    people=roster();
    catalog=stickerMedia.index(data.catalog);
    if (!state.preset) state.preset=data.presets.find(p=>!unavailable(p))?.id||'';
    if (state.version==null && selected()) state.version=selected().version;
    drawMode();
    drawTargets();
    drawPresets();
    drawTarget();
    drawMessages();
    updateSummary();
    if (picker) drawPeople();
  };
})();
