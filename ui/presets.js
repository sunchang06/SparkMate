/* SparkMate message library. The editor owns its draft across bridge snapshots. */
(() => {
  'use strict';
  const state = {
    view: 'grid', query: '', filter: 'all', sort: 'recent', current: '',
    draft: null, picker: null, modal: null, pending: '', error: ''
  };
  let data = {}, host, root, signature, dragIndex = null, composition = false;
  let catalog = new Map(), timeout, lastMedia;
  let watchingPicker = false;
  window.watchPresetPicker = active => {
    active = !!(active && data.loggedIn && data.canCatalog);
    if (watchingPicker === active) return;
    watchingPicker = active;
    send('watchPicker',{visible:active});
  };
  const e = value => esc(String(value ?? '')).replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  const icon = (name, size = 17) => I(name, size);
  const btn = (action, label, css = '', attrs = '') =>
    `<button type="button" class="pr-btn ${css}" data-pr="${action}" ${attrs}>${label}</button>`;
  const tool = (action, label, symbol, attrs = '') =>
    btn(action, icon(symbol), 'pr-tool', `aria-label="${label}" title="${label}" ${attrs}`);
  const attr = id => `data-id="${e(id)}"`;
  const badge = '<span class="pr-bad">不可用</span>';
  const usage = item => item.usage ? `已用于 ${item.usage} 个任务` : '暂未使用';
  const normalize = str => String(str || '').trim().toLocaleLowerCase();
  const collection = () => data.presets || [];
  const find = key => collection().find(p => p.id === key);
  const visible = () => root?.isConnected && host?.contains(root);
  const copyItems = items => items.map(item => ({...item}));
  const label = item => item.type === 'text' ? item.text : '[表情] ' + item.name;
  const fire = {id:'builtin:fire', name:'续火花', group:'', available:true};

  function buildCatalog(source) {
    const entries = source?.items || [];
    const candidates = entries.filter(item => item.id === fire.id || item.name === fire.name);
    // The native shortcut can exist even when the dynamic catalog is incomplete.
    // Never assign a same-name dynamic sticker's identity to a scheduled shortcut.
    const available = !candidates.length || candidates.some(item => item.available !== false);
    const choices = candidates.filter(item => item.available !== false || !available);
    const media = choices.find(item => item.image) || choices[0];
    const index = new Map([[fire.id,{...fire,available,image:media?.image,animated:media?.animated,
                                    mediaId:media?.id || ''}]]);
    for (const item of entries) {
      if (item.id !== fire.id) index.set(item.id,item);
    }
    return index;
  }

  function unavailable(item, entries = catalog, complete = data.catalog?.complete) {
    if (item.type !== 'sticker') return false;
    const found = entries.get(item.id);
    return found ? found.available === false : item.id !== fire.id && complete === true;
  }
  const invalid = preset => preset.items.some(item => unavailable(item));
  window.presetUnavailable = (preset, source = data.catalog) => {
    const index = buildCatalog(source);
    return !!preset?.items?.some(item => unavailable(item, index, source?.complete === true));
  };

  // Only bridge-owned local images are eligible for display. Catalog ids, not
  // display names, select the animation and the independently saved message.
  function localImage(src) {
    return typeof src === 'string' && /^data:image\/(?:png|apng|webp|gif|jpeg|avif);base64,[a-z0-9+/]+={0,2}$/i.test(src);
  }
  const mediaClasses = {choice:'pr-image pr-choice-img',editor:'pr-image',preview:'pr-image pr-preview-img',task:'ct-sticker'};
  function mediaHTML(item, index, view, busy) {
    const entry = index.get(item.id), src = entry?.image;
    const id = entry?.mediaId ?? entry?.id;
    const play = entry?.available !== false && entry?.animated !== false && id && (src || entry?.animated);
    const waiting = busy && entry?.available !== false ? '加载中' : '暂无图片';
    return `<span class="sm-media sm-${view}" data-media-key="${e(item.id)}" data-view="${view}"
        data-preview-id="${play ? e(id) : ''}" title="${e(item.name)}">
      <img class="${mediaClasses[view]}" ${localImage(src) ? 'src="'+src+'"' : 'hidden'}
        alt="${e(item.name)}" draggable="false" loading="lazy">
      <span class="sm-image-state" role="img" aria-label="${e(item.name)}，${waiting}">${icon('img',15)}${waiting}</span>
    </span>`;
  }
  const picture = (item,view) => mediaHTML(item,catalog,view,data.catalogBusy);
  const pendingMedia = new Map(), clips = new Map();
  let hover = null;
  window.forgetStickerMedia = () => {
    restore();
    for (const request of pendingMedia.values()) clearTimeout(request.timer);
    pendingMedia.clear();
    clips.clear();
  };
  function restore() {
    if (!hover) return;
    clearTimeout(hover.timer);
    const {image,poster,hidden} = hover;
    hover = null;
    if (image.getAttribute('src') !== poster) {
      if (poster) image.src = poster;
      else image.removeAttribute('src');
    }
    image.hidden = hidden;
  }
  function play(id,src) {
    if (hover?.id !== id || !hover.box.isConnected || !src) return;
    hover.image.src = src;
    hover.image.hidden = false;
  }
  window.showStickerPreview = ({id,src} = {}) => {
    const request = pendingMedia.get(id);
    if (!request) return;
    pendingMedia.delete(id);
    clearTimeout(request.timer);
    const valid = localImage(src) ? src : '';
    // Keep a small, short-lived in-memory cache, including negative results.
    // A new poster invalidates the clip even if the catalog reused its id.
    clips.delete(id);
    if (valid.length < 4*1024*1024) clips.set(id, {src:valid,poster:request.poster,
                                                until:Date.now()+(valid ? 60000 : 3000)});
    while (clips.size > 8) clips.delete(clips.keys().next().value);
    if (request.poster === hover?.poster) play(id,valid);
  };
  function startHover(box) {
    if (hover?.box === box) return;
    restore();
    const id = box?.dataset.previewId;
    if (!id) return;
    const image = box.querySelector('img'), poster = image.getAttribute('src');
    hover = {box,id,image,poster,hidden:image.hidden};
    hover.timer = setTimeout(() => {
      if (hover?.box !== box || !box.isConnected) return;
      const cached = clips.get(id);
      if (cached && cached.poster === poster && cached.until > Date.now()) return play(id,cached.src);
      if (pendingMedia.has(id)) return;
      pendingMedia.set(id,{poster,timer:setTimeout(() => pendingMedia.delete(id),12000)});
      try { send('stickerPreview',{id}); }
      catch { window.showStickerPreview({id,src:''}); }
    },160);
  }
  function mediaAt(target) {
    const cell = target?.closest?.('.pr-choice,.pr-stickerfield,.pr-out,.ct-sticker-item');
    return cell?.querySelector('.sm-media');
  }
  document.addEventListener('pointerover',event => {
    if (event.pointerType !== 'touch') startHover(mediaAt(event.target));
  });
  document.addEventListener('pointerout',event => {
    if (hover && mediaAt(event.relatedTarget) !== hover.box) restore();
  });
  document.addEventListener('error',event => {
    const image = event.target;
    if (!image.matches?.('.sm-media img')) return;
    if (image === hover?.image && image.getAttribute('src') !== hover.poster) {
      clips.delete(hover.id);
      restore();
    } else image.hidden = true;
  },true);
  window.addEventListener('blur',restore);
  function mediaStamp(source) {
    return JSON.stringify([source?.revision,source?.items?.map(i => [i.id,i.image?.length,i.animated])]);
  }
  function refreshMedia(container, index, busy) {
    for (const box of container.querySelectorAll('.sm-media')) {
      const {mediaKey:id,view} = box.dataset, entry = index.get(id);
      const current = box === hover?.box ? hover.poster : box.querySelector('img').getAttribute('src');
      const playable = entry?.available !== false && entry?.animated !== false && (entry?.image || entry?.animated);
      const next = playable && (entry.mediaId ?? entry.id) || '';
      if (current === (entry?.image || null) && box.dataset.previewId === next) continue;
      const focused = box === hover?.box;
      if (focused) restore();
      const parent = box.parentElement;
      box.outerHTML = mediaHTML({id,name:box.title},index,view,busy);
      if (focused) startHover(parent.querySelector('.sm-media'));
    }
  }
  window.stickerMedia = {index:buildCatalog, html:mediaHTML, stamp:mediaStamp, refresh:refreshMedia};
  function search(key, value, placeholder) {
    return `<label class="pr-search">${icon('search')}<input type="search" autocomplete="off"
      data-field="${key}" value="${e(value)}" aria-label="${placeholder}" placeholder="${placeholder}"></label>`;
  }
  function matches(preset) {
    const q = normalize(state.query);
    return (!q || [preset.title, ...preset.items.map(label)].some(t => normalize(t).includes(q))) &&
      (state.filter === 'all' || (state.filter === 'bad' ? invalid(preset) : preset.usage > 0));
  }
  function card(p) {
    const bad = invalid(p), rows = p.items.slice(0, 3);
    return `<article class="pr-panel pr-card">
      <div class="pr-between"><h2 class="pr-clip" title="${e(p.title)}">${e(p.title)}</h2>
        <small>${p.items.length} 条消息</small></div>
      <div class="pr-lines">
        ${rows.map((item,i) => `<div class="pr-line"><span class="pr-index">${i+1}</span>
          ${item.type === 'sticker' ? '<span class="pr-kind">表情</span>' : ''}
          <span class="pr-clip" title="${e(label(item))}">${e(item.text ?? item.name)}</span>
          ${unavailable(item) ? badge : ''}</div>`).join('')}
        ${p.items.length > 3 ? `<small class="pr-extra">另有 ${p.items.length-3} 条消息 ${bad && !rows.some(item => unavailable(item)) ? badge : ''}</small>` : ''}
      </div>
      <footer class="pr-between"><small>${usage(p)}</small><div class="pr-inline">
        ${btn('edit','编辑','pr-link',attr(p.id))}
        ${btn(bad ? 'replace' : 'use',bad ? '更换表情' : '用此预设','pr-link pr-em',attr(p.id))}
      </div></footer></article>`;
  }
  function scene(items) {
    return `<div class="pr-scene" data-scroll="scene"><div class="pr-hint">消息顺序预览</div>
      <div class="pr-bubbles">${items.map((item,i) => {
        const sticker = item.type === 'sticker';
        const image = sticker && `<span class="pr-sticker-preview">${picture(item,'preview')}
          <span class="pr-clip">${e(item.name)}</span></span>`;
        return `<div class="pr-message"><span class="pr-index">${i+1}</span>
          <div class="pr-out">${image || `<span class="pr-bubble">${e(item.text || '输入文字后预览')}</span>`}
          ${unavailable(item) ? badge : ''}</div></div>`;
      }).join('') || '<div class="pr-empty">添加消息后在这里预览</div>'}</div></div>`;
  }
  function preview(p, editing) {
    const count = p.items.length, ntext = p.items.filter(item => item.type === 'text').length;
    const bad = invalid(p);
    return `<section class="pr-panel pr-preview">
      <div class="pr-between pr-panehead"><h2 class="pr-clip">${editing ? '发送预览' : e(p.title)}</h2>
        ${editing ? `<span class="pr-quiet">每人 ${count} 条</span>` : tool('delete','删除预设','bin',attr(p.id))}</div>
      <div class="pr-between pr-meta">${editing ?
        `<span>按左侧顺序逐条发送</span><span>文字 ${ntext} 条 · 表情 ${count-ntext} 个</span>` :
        `<span>共 ${count} 条消息</span><span>${usage(p)}</span>`}</div>
      ${scene(p.items)}
      ${editing ? (p.usage ? `<footer class="pr-sync"><label class="pr-between">
        <b>同步更新 ${p.usage} 个关联任务</b>
        <input type="checkbox" role="switch" aria-label="同步更新关联任务" data-field="sync" ${p.sync ? 'checked' : ''}></label>
        <small>默认保留已有任务的原消息。开启后可先预览改动。</small></footer>` : '') :
        `<footer class="pr-actions">${btn('edit','编辑预设','',attr(p.id))}
          ${btn(bad ? 'replace' : 'use',bad ? '更换表情' : '用此预设建任务','pr-primary',attr(p.id))}</footer>`}
    </section>`;
  }
  function list(items) {
    const current = items.find(p => p.id === state.current) || items[0];
    state.current = current.id;
    return `<div class="pr-split"><section class="pr-panel pr-list">
      <div class="pr-columns pr-colhead"><span>预设名称</span><span>消息数</span><span>关联任务</span></div>
      <div class="pr-listrows" data-scroll="list">${items.map(p => `<button type="button" class="pr-columns pr-row"
        data-pr="select" ${attr(p.id)} aria-pressed="${p.id === current.id}">
        <span class="pr-clip"><span class="pr-inline"><b class="pr-clip">${e(p.title)}</b>${invalid(p) ? badge : ''}</span>
          <small class="pr-clip">${e(label(p.items[0]))}</small></span>
        <span>${p.items.length} 条</span><span>${p.usage ? p.usage + ' 个任务' : '暂未使用'}</span>${icon('right',15)}</button>`).join('')}</div>
      <small class="pr-total">共 ${items.length} 个预设</small></section>${preview(current,false)}</div>`;
  }
  function library() {
    const all = collection(), items = all.filter(matches);
    if (state.sort === 'usage') items.sort((a,b) => b.usage - a.usage);
    if (state.sort === 'title') items.sort((a,b) => a.title.localeCompare(b.title, 'zh-CN'));
    const filters = [['all','全部预设',all.length],['bad','不可用',all.filter(invalid).length],
                     ['used','使用中',all.filter(p => p.usage > 0).length]];
    return `<header class="pr-between pr-head"><h1>消息预设</h1><div class="pr-inline">
      ${search('query',state.query,'搜索预设名称或消息内容')}${btn('create',icon('plus')+'新建预设','pr-primary')}</div></header>
      <div class="pr-between pr-scope"><div class="pr-inline pr-filters">${filters.map(([key,title,n]) =>
        btn('filter',`${title}<span>${n}</span>`,'pr-filter',`${attr(key)} aria-pressed="${key === state.filter}"`)).join('')}</div>
        <div class="pr-inline"><label class="pr-order"><select data-field="sort" aria-label="预设排序">
          ${[['recent','最近更新'],['usage','使用最多'],['title','名称排序']].map(([key,text]) =>
            `<option value="${key}" ${key === state.sort ? 'selected' : ''}>${text}</option>`).join('')}
        </select>${icon('down',14)}</label>
        <div class="pr-views">${tool('grid','卡片视图','grid',`aria-pressed="${state.view==='grid'}"`)}
          ${tool('list','列表视图','list',`aria-pressed="${state.view==='list'}"`)}</div></div>
      </div>
      ${!items.length ? `<div class="pr-panel pr-empty"><h2>${all.length ? '没有符合条件的预设' : '还没有消息预设'}</h2>
        ${all.length ? btn('clear','清除筛选') : btn('create','新建预设','pr-primary')}</div>` :
        state.view === 'grid' ? `<div class="pr-cards" data-scroll="cards">${items.map(card).join('')}</div>` : list(items)}
      ${state.view === 'grid' && data.catalog?.updated ? `<small class="pr-updated">表情已于 ${e(data.catalog.updated)} 同步</small>` : ''}`;
  }

  function editorRow(item, i) {
    const st = item.type === 'sticker', selected = state.picker?.index === i;
    const index = `data-index="${i}"`;
    return `<div class="pr-editrow ${selected ? 'pr-active' : ''}" ${index}>
      <div class="pr-grip" draggable="true" title="拖动调整顺序" ${index}>${icon('drag')}</div>
      <div class="pr-grow"><div class="pr-between">
        <b class="pr-inline"><span class="pr-number">${String(i+1).padStart(2,'0')}</span>${st ? '表情' : '文字'}</b>
        <div class="pr-rowtools">
          ${tool('up','上移','down',index+(i===0 ? ' disabled' : ''))}
          ${tool('down','下移','down',index+(i===state.draft.items.length-1 ? ' disabled' : ''))}
          ${tool('duplicate','复制这条消息','copy',index)}${tool('remove','删除这条消息','bin',index)}
        </div></div>
        ${st ? `<div class="pr-stickerfield">${picture(item,'editor')}<b class="pr-clip">${e(item.name)}</b>
          ${unavailable(item) ? badge : ''}${btn('choose','更换表情','pr-link pr-em',index)}</div>` :
          `<input type="text" class="pr-text" data-field="text-${i}" aria-label="第 ${i+1} 条文字消息"
            ${index} value="${e(item.text)}" placeholder="输入要发送的文字" autocomplete="off">`}
      </div></div>`;
  }
  function editor() {
    const p = state.draft;
    return `<header class="pr-between pr-head"><div class="pr-inline pr-grow">${tool('back','返回消息预设','back')}
      <h1>${p.id ? '编辑预设' : '新建预设'}</h1>${p.id ? `<span class="pr-origin pr-clip">${e(p.original)}</span>` : ''}</div>
      <div class="pr-inline">${p.id ? btn('saveAs','另存为新预设') : ''}
        ${btn('save',state.pending === 'save' ? '保存中…' : p.id ? '保存修改' : '保存预设','pr-primary')}</div></header>
      <div class="pr-split pr-editor ${state.picker ? 'pr-shelf' : ''}">
        <section class="pr-panel pr-fields" data-scroll="edit">
          <label class="pr-title">预设名称<input data-field="title" type="text" placeholder="请输入预设名称"
            aria-label="预设名称" value="${e(p.title)}" autocomplete="off"></label>
          <div class="pr-between"><h2>消息顺序</h2><small>拖动左侧图标调整顺序</small></div>
          ${p.items.map(editorRow).join('')}
          <div class="pr-add">${btn('addText',icon('plus')+'添加文字')}${btn('addSticker',icon('smile')+'添加表情')}</div>
          <div class="pr-between pr-editor-foot"><small>悬停预览动图。同步后会自动检查当前会话的表情变化。</small>
            ${p.id ? btn('delete','删除预设','pr-link',attr(p.id)) : ''}</div>
        </section>
        ${state.picker ? picker() : preview(p,true)}
      </div>`;
  }
  function picker() {
    const pick = state.picker, source = data.catalog || {};
    const entriesWithFire = [...catalog.values()];
    // The native shortcut and account-specific stickers have separate identities.
    // If the official panel already shows the same choice, keep its real id.
    if (entriesWithFire.some(item => item.id !== fire.id && item.name === fire.name)) {
      const pos = entriesWithFire.findIndex(item => item.id === fire.id);
      if (pos >= 0) entriesWithFire.splice(pos,1);
    }
    const groups = [...new Set(entriesWithFire.map(item => item.group).filter(Boolean))];
    if (!groups.includes(pick.group)) pick.group = '';
    const entries = entriesWithFire.filter(item => (!pick.group || pick.group === item.group) &&
      normalize(item.name).includes(normalize(pick.search)));
    const chosen = catalog.get(pick.id);
    const choose = chosen && chosen.available !== false;
    const message = data.catalogBusy ? '正在同步表情…' : source.error ||
      (!data.loggedIn ? '请先登录抖音，再同步当前账号表情。' :
       (pick.group ? pick.group + ' · ' : '共 ') + entries.length + ' 个表情');
    return `<section class="pr-panel pr-picker">
      <div class="pr-between pr-pickhead"><div class="pr-grow"><h2>选择表情</h2>
        <small>当前抖音账号${source.updated ? ' · 上次同步 ' + e(source.updated) : ''}</small></div>
        ${btn('refresh',icon('refresh',15)+'同步列表','',data.catalogBusy || !data.loggedIn ? 'disabled' : '')}
        ${tool('cancelPicker','关闭表情面板','close')}</div>
      ${search('stickerSearch',pick.search,'搜索表情名称')}
      <div class="pr-tabs" data-scroll="groups">${['',...groups].map(group =>
        btn('group',e(group || '全部'),'pr-link',`${attr(group)} aria-pressed="${group === pick.group}"`)).join('')}</div>
      <div class="pr-catalog-msg" role="status">${e(message)}</div>
      <div class="pr-stickers" data-scroll="stickers">${entries.map(item => {
        const selected = (item.id === pick.id || (pick.id === fire.id && item.id === chosen?.mediaId))
          && item.available !== false;
        const tags = (Array.isArray(item.tags) ? item.tags : []).filter(tag => typeof tag === 'string' && tag);
        return `<button type="button" class="pr-choice" data-pr="sticker" ${attr(item.id)}
          title="${e(item.name)}" aria-pressed="${selected}" ${item.available === false ? 'disabled' : ''}>
          ${item.available !== false && tags.length ? `<span class="pr-tag">${e(tags[0])}</span>` : ''}
          ${selected ? `<span class="pr-tick">${icon('check',12)}</span>` : ''}
          ${picture(item,'choice')}<span class="pr-clip">${e(item.name)}</span>
          ${item.available === false ? badge : ''}</button>`;
      }).join('') || `<div class="pr-noitem">${data.catalogBusy ? '正在读取表情' : pick.search ? '没有匹配的表情' : '暂无可选表情'}</div>`}</div>
      <footer class="pr-actions"><div class="pr-grow"><b class="pr-clip">${choose ? e(chosen.name) : '尚未选择'}</b></div>
        ${btn('cancelPicker','取消')}${btn('applySticker','使用此表情','pr-primary',choose ? '' : 'disabled')}</footer>
    </section>`;
  }

  function confirmation() {
    const m = state.modal;
    if (!m) return '';
    const p = state.draft;
    const sync = m.type === 'sync';
    const heading = sync ? '确认同步修改' : m.type === 'delete' ? '删除预设？' : '放弃未保存的修改？';
    const text = sync ? `将更新「${p.title}」关联的 ${p.usage} 个任务。自动发送任务下次执行时会按以下顺序发送。` :
      m.type === 'delete' ? `将删除「${m.title}」。已创建的任务保留原有消息，仍按原计划执行。` : '返回后将丢弃当前草稿。';
    return `<div class="pr-shade"><div role="dialog" aria-modal="true" aria-labelledby="pr-confirm" class="pr-panel pr-dialog">
      <h2 id="pr-confirm">${heading}</h2><p>${e(text)}</p>
      ${sync ? `<ol>${p.items.map(item => `<li>${e(label(item))}</li>`).join('')}</ol>` : ''}
      <div class="pr-actions">${btn('cancelConfirm','取消')}
        ${btn('confirm',sync ? '保存并同步' : m.type === 'delete' ? '删除预设' : '放弃修改','pr-primary')}</div>
    </div></div>`;
  }
  function draw(focus) {
    if (!visible()) return;
    window.watchPresetPicker(!!state.picker);
    const active = document.activeElement, selected = active?.dataset.field;
    const caret = selected && active.selectionStart != null && [active.selectionStart, active.selectionEnd];
    const scroll = new Map(Array.from(root.querySelectorAll('[data-scroll]'), el =>
      [el.dataset.scroll, [el.scrollLeft,el.scrollTop]]));
    const error = state.error ? `<div role="alert" class="pr-error">${e(state.error)}${tool('dismiss','关闭提示','close')}</div>` : '';
    root.innerHTML = `<div class="pr-content" ${state.modal || state.pending ? 'inert' : ''}>${state.draft ? editor() : library()}</div>${error}${confirmation()}`;
    for (const el of root.querySelectorAll('[data-scroll]')) {
      const old = scroll.get(el.dataset.scroll);
      if (old) el.scrollTo(...old);
    }
    if (state.modal) root.querySelector('[data-pr="cancelConfirm"]').focus({preventScroll:true});
    else if (!state.pending && (focus || selected)) {
      const input = Array.from(root.querySelectorAll('[data-field]')).find(el => el.dataset.field === (focus || selected));
      input?.focus({preventScroll: !focus});
      if (!focus && input && caret) input.setSelectionRange(...caret);
    }
  }

  function embeddedAction(action, payload = {}) {
    try {
      const result = send(action,payload);
      if (result === false) throw new Error('操作未提交，请稍后重试。');
      if (result?.catch) result.catch(err => window.presetFailed(err?.message));
    } catch (err) {
      window.presetFailed(err?.message);
    }
  }
  function submit(action, payload) {
    if (state.pending) return;
    state.modal = null;
    state.pending = action === 'savePreset' ? 'save' : payload.id;
    state.error = '';
    draw();
    clearTimeout(timeout);
    timeout = setTimeout(() => window.presetFailed('尚未收到保存结果，请先在列表核对，避免重复操作。'), 20000);
    embeddedAction(action, payload);
  }
  function save(asNew, confirmed = false) {
    const p = state.draft;
    const fail = (text,focus) => {state.error = text; draw(focus);};
    if (!p.title.trim()) return fail('请填写预设名称。','title');
    if (!p.items.length) return fail('请至少添加一条消息。');
    for (const [i,item] of p.items.entries()) {
      if (item.type === 'text' && !item.text.trim()) return fail(`第 ${i+1} 条消息不能为空。`, 'text-'+i);
      if (item.type === 'text' && item.text.trim() === '[续火花]') {
        return fail('请使用「添加表情」选择续火花。','text-'+i);
      }
      if (unavailable(item)) return fail(`第 ${i+1} 条消息中的表情不可用，请更换或移除。`);
    }
    if (!asNew && p.id && p.sync && p.usage && !confirmed) {
      state.modal = {type:'sync'};
      return draw();
    }
    const payload = {id: asNew ? '' : p.id, title: p.title.trim(), items: copyItems(p.items),
                     sync: !!(!asNew && p.id && p.sync && p.usage)};
    if (payload.id) payload.version = p.version;
    submit('savePreset', payload);
  }
  function reset() {
    clearTimeout(timeout);
    Object.assign(state, {draft:null,picker:null,modal:null,pending:'',error:''});
  }
  window.presetSaved = id => {
    reset();
    Object.assign(state,{current:id,filter:'all',query:''});
    draw();
    root?.querySelector('[data-scroll="cards"]')?.scrollTo(0,0);
  };
  window.presetFailed = message => {
    clearTimeout(timeout);
    state.pending = '';
    state.modal = null;
    state.error = String(message || '无法保存修改，请重试。');
    if (visible()) draw();
    else toast(state.error);
  };
  function begin(p) {
    reset();
    state.draft = {id: p?.id || '', version:p?.version, original:p?.title || '', title:p?.title || '',
      items:p ? copyItems(p.items) : [{type:'text',text:''}], sync:false, usage:p?.usage || 0, dirty:false};
  }
  function choose(index) {
    const item = state.draft.items[index];
    state.picker = {index, id:item?.id || '', search:'', group:''};
    draw('stickerSearch');
    if (data.loggedIn && !data.catalogBusy && !data.catalog?.fresh) embeddedAction('syncStickers');
  }
  function changed() {
    state.draft.dirty = true;
    state.error = '';
  }
  function move(from, to) {
    const items = state.draft?.items;
    if (!items || !items[from] || !items[to] || from === to) return;
    items.splice(to,0,items.splice(from,1)[0]);
    changed();
    state.picker = null;
    draw();
  }
  function act(event) {
    const button = event.target.closest('button[data-pr]');
    if (!button || state.pending || button.disabled) return;
    const {pr:action,id,index} = button.dataset, i = Number(index);
    const p = state.draft, items = p?.items, pick = state.picker;
    const item = find(id);
    state.error = '';
    switch (action) {
      case 'grid': case 'list': state.view = action; break;
      case 'clear': state.query = ''; state.filter = 'all'; break;
      case 'filter': state.filter = id; break;
      case 'select': state.current = id; break;
      case 'create': begin(); return draw('title');
      case 'edit': case 'replace':
        if (!item) return;
        begin(item);
        if (action === 'replace') return choose(item.items.findIndex(it => unavailable(it)));
        break;
      case 'use':
        if (!item || invalid(item)) return toast('预设中的表情不可用，请先更换。');
        return embeddedAction('newTask',{preset:id});
      case 'back':
        if (p.dirty) state.modal = {type:'discard'};
        else reset();
        break;
      case 'save': case 'saveAs':
        if (pick) return toast('请先确认或取消正在选择的表情。');
        return save(action === 'saveAs');
      case 'delete':
        if (!item) return toast('预设已被删除，请返回列表。');
        state.modal = {type:'delete',id,title:item.title};
        break;
      case 'confirm': {
        const modal = state.modal;
        state.modal = null;
        if (modal.type === 'sync') return save(false,true);
        if (modal.type === 'delete') return submit('deletePreset',{id:modal.id});
        reset();
        break;
      }
      case 'cancelConfirm': state.modal = null; break;
      case 'addText':
        items.push({type:'text',text:''});
        changed();
        state.picker = null;
        return draw('text-'+(items.length-1));
      case 'duplicate':
        items.splice(i+1,0,{...items[i]}); changed(); state.picker = null; break;
      case 'remove':
        items.splice(i,1); changed(); state.picker = null; break;
      case 'up': case 'down': return move(i, i+(action === 'up' ? -1 : 1));
      case 'addSticker': return choose(items.length === 1 && items[0].type === 'text' && !items[0].text ? 0 : items.length);
      case 'choose': return choose(i);
      case 'cancelPicker': state.picker = null; break;
      case 'group': pick.group = id; break;
      case 'sticker': pick.id = id; break;
      case 'refresh':
        if (!data.catalogBusy && data.loggedIn) embeddedAction('syncStickers');
        return;
      case 'applySticker': {
        const selected = catalog.get(pick.id);
        if (!selected || selected.available === false) return toast('表情不可用，请重新选择。');
        const {id,name,group} = selected;
        items[pick.index] = {type:'sticker',id,name,group:group || ''};
        state.picker = null;
        changed();
        draw();
        root.querySelectorAll('.pr-editrow')[pick.index]?.scrollIntoView({block:'nearest'});
        return;
      }
    }
    draw();
    if (action === 'group') root.querySelector('.pr-stickers').scrollTop = 0;
    if (action === 'select') root.querySelector('.pr-scene').scrollTop = 0;
  }
  function type(event) {
    const input = event.target, key = input.dataset.field;
    if (!key || state.pending) return;
    if (key === 'title') {
      state.draft.title = input.value;
      changed();
    } else if (key.startsWith('text-')) {
      state.draft.items[Number(input.dataset.index)].text = input.value;
      changed();
      const current = root.querySelector('.pr-scene');
      if (current) {
        const scroll = current.scrollTop;
        current.outerHTML = scene(state.draft.items);
        root.querySelector('.pr-scene').scrollTop = scroll;
      }
    } else if (key === 'sync') state.draft.sync = input.checked;
    else {
      if (key === 'query') state.query = input.value;
      if (key === 'stickerSearch') state.picker.search = input.value;
      if (key === 'sort') state.sort = input.value;
      if (event.isComposing || composition) return;
      draw();
      for (const box of root.querySelectorAll('.pr-cards,.pr-listrows,.pr-stickers')) box.scrollTop = 0;
    }
  }
  function bind() {
    root.addEventListener('click', act);
    root.addEventListener('input', type);
    root.addEventListener('compositionstart',() => {composition = true;});
    root.addEventListener('compositionend',event => {composition = false; type(event);});
    root.addEventListener('keydown',event => {
      if (event.key === 'Escape' && !composition && !state.pending) {
        if (state.modal) state.modal = null;
        else if (state.picker) state.picker = null;
        else return;
        event.preventDefault();
        event.stopPropagation();
        draw();
      }
      if (event.key === 'Tab' && state.modal) {
        const [cancel,confirm] = root.querySelectorAll('.pr-dialog button');
        if (event.shiftKey && document.activeElement === cancel) {event.preventDefault(); confirm.focus();}
        else if (!event.shiftKey && document.activeElement === confirm) {event.preventDefault(); cancel.focus();}
      }
    });
    root.addEventListener('dragstart',event => {
      const grip = event.target.closest('.pr-grip');
      if (!grip) return;
      dragIndex = Number(grip.dataset.index);
      event.dataTransfer.setData('text/plain',String(dragIndex));
      event.dataTransfer.effectAllowed = 'move';
    });
    root.addEventListener('dragover',event => {
      const row = event.target.closest('.pr-editrow');
      if (dragIndex === null || !row) return;
      event.preventDefault();
      root.querySelector('.pr-dropping')?.classList.remove('pr-dropping');
      row.classList.add('pr-dropping');
    });
    root.addEventListener('drop',event => {
      const row = event.target.closest('.pr-editrow');
      if (dragIndex === null || !row) return;
      event.preventDefault();
      const from = dragIndex;
      dragIndex = null;
      move(from,Number(row.dataset.index));
    });
    root.addEventListener('dragend',() => {
      dragIndex = null;
      root.querySelector('.pr-dropping')?.classList.remove('pr-dropping');
    });
  }

  window.renderPresets = (page,snapshot) => {
    data = snapshot;
    host = page;
    window.watchPresetPicker(!!state.picker);
    const source = data.catalog || {}, list = source.items || [];
    catalog = buildCatalog(source);
    if (state.pending && state.pending !== 'save' && !find(state.pending)) reset();
    const latest = state.draft?.id && find(state.draft.id);
    if (latest) state.draft.usage = latest.usage;
    const media = mediaStamp(source);
    const next = JSON.stringify([data.presets, data.catalogBusy, data.loggedIn, source.updated,
      source.complete, source.error,list.map(item => [item.id,item.name,item.group,item.available,item.tags])]);
    if (!visible()) {
      root = document.createElement('div');
      root.className = 'pr-app';
      host.replaceChildren(root);
      bind();
      composition = false;
      dragIndex = null;
    } else if (next === signature || composition || dragIndex !== null) {
      if (media !== lastMedia) refreshMedia(root,catalog,data.catalogBusy);
      lastMedia = media;
      return;
    }
    lastMedia = media;
    signature = next;
    draw();
  };
})();
