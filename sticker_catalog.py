"""Read the signed-in conversation's own sticker picker and submit one exact item.

The caller holds the normal WebView gate. Each item's private _media source is
for the in-memory image loader only. Strip it before logging, storage or UI IPC.
Reading never navigates to a person or requests a separate account endpoint.
"""
import time

import embedded
from adapters import MissingSticker
from embedded import BeforeSendError


_PICKER = r"""(ctx,step,opt)=>{
 const clean=s=>(s||'').replace(/[\u200b\ufeff]/g,'').replace(/\s+/g,' ').trim();
 // Keep only opaque keys. CDN signatures and image format suffixes can change.
 const hash=s=>{
   let a=2166136261,b=5381;
   for(let i=0;i<s.length;i++){
     const c=s.charCodeAt(i);a=Math.imul(a^c,16777619);b=Math.imul(b,33)^c;
   }
   return (a>>>0).toString(36)+'-'+(b>>>0).toString(36);
 };
 // Pick candidates only from this sticker's image or its dedicated image box.
 // Do not scrape links, scripts, chat content, cookies or the host page.
 const tiny=img=>img?.complete&&img.naturalWidth>0&&Math.min(img.naturalWidth,img.naturalHeight)<8;
 const placeholder=src=>/(?:^|[\/_.-])(?:blank|loading|placeholder|transparent|pixel|spacer|1x1)(?:[\/_.?~-]|$)/i.test(src.split(/[?#]/)[0]);
 const source=raw=>{
   if(!raw||typeof raw!=='string')return '';
   const src=raw.trim();
   if(/^data:/i.test(src))return src.length<=1024*1024&&
     /^data:image\/(?:png|gif|webp|jpe?g|avif);base64,[a-z0-9+/]+=*$/i.test(src)?src:'';
   if(src.length>8192||!/^https:\/\//i.test(src)&&!src.startsWith('//'))return '';
   try{
     const url=new URL(src.startsWith('//')?'https:'+src:src);
     if(url.protocol!=='https:'||url.username||url.password||placeholder(url.pathname))return '';
     for(const key of url.searchParams.keys()){
       if(/(?:^|[-_])(?:auth(?:orization)?|bearer|cookies?|(?:access|refresh|auth|id)?token|password|passwd|session(?:id)?|credential|sid|csrf|jwt|api[-_]?key)(?:$|[-_])/i.test(key))return '';
     }
     url.hash='';
     return url.href;
   }catch{return '';}
 };
 const media=img=>{
   if(!img)return '';
   const choices=[];
   const add=(raw,rank)=>{
     const value=source(raw);
     if(value)choices.push({value,rank:rank+(/\.gif(?:[?~]|$)|[?&](format|fmt)=gif(?:&|$)|^data:image\/gif;/i.test(value)?10:0)});
   };
   for(const e of [img,img.closest('.emojiEmojiItemimgBox')]){
     if(!e)continue;
     for(const k of ['animatedSrc','animatedUrl','gifSrc','gifUrl','gif'])add(e.dataset[k],20);
     for(const k of ['original','originalSrc','originSrc','lazySrc','src'])add(e.dataset[k],3);
   }
   // A lazy image can have a 1px data: currentSrc while src has already
   // changed. Keep the new src but never use the already decoded spacer.
   const attr=img.getAttribute('src');
   if(!tiny(img))add(img.currentSrc,2);
   if(attr&&!tiny(img))add(attr,1);
   else if(attr&&img.currentSrc&&img.src!==img.currentSrc)add(attr,1);
   return choices.sort((a,b)=>b.rank-a.rank)[0]?.value||'';
 };
 const identity=(item,img)=>{
   const id=clean(item?.dataset.stickerId||item?.dataset.emojiId||img?.dataset.stickerId||img?.dataset.emojiId);
   const loaded=img?.currentSrc||img?.getAttribute('src')||'';
   const src=!loaded||tiny(img)||placeholder(loaded)?media(img):loaded;
   let asset='';
   if(src.startsWith('data:image/'))asset=hash(src);
   else if(src&&!/^(?:blob|javascript|data):/i.test(src)){
     const file=src.split(/[?#]/)[0].split('/').pop().split('~')[0].replace(/\.(gif|png|webp|jpe?g|avif)$/i,'');
     if(file&&!/^(?:blank|default|loading|placeholder|transparent|pixel|spacer)$/i.test(file))asset=hash(file);
   }
   return {uid:id?hash(id):'',asset};
 };
 if(step==='receipt'){
   const imgs=ctx.body.querySelectorAll('img.MessageItemEmojiimage,.MessageItemEmojiemojiBox img,'+
     'img[data-sticker-name],img[data-sticker-id],img[data-emoji-id],[data-e2e=sticker] img');
   if(imgs.length!==1)return false;
   const img=imgs[0],value=identity(img.closest('[data-sticker-id],[data-emoji-id]'),img);
   if(opt.uid&&value.uid)return opt.uid===value.uid;
   return !!opt.asset&&value.asset===opt.asset;
 }
 const {pane,edit,all,label,highWater}=ctx;
 const block=blocked=>({blocked});
 const unsafe='[hidden],[aria-hidden=true],[inert],[data-message-server-id],article,[class*=comment i],'+
   '.messageMessageListlist,[contenteditable=true],textarea,[data-e2e=send],.messageMsgInputpublishBtn';
 const safe=e=>e&&!e.closest(unsafe)&&(!e.closest('.StackLayoutpagespageRoot')||pane.contains(e));
 const panels=all('.componentsemojiemojiPanel').filter(safe);
 const icons=()=>all('.messageMsgInputinputAction svg.messageMsgInputiconAction',pane).filter(safe);
 if(panels.length>1)return block('有多个表情面板，无法确认');
 if(!panels.length){
   if(step==='open'){
     const buttons=icons();
     if(buttons.length!==1)return block('无法确认当前会话的表情按钮');
     buttons[0].dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
     return {opened:true};
   }
   return {closed:true};
 }
 const panel=panels[0];
 if(step==='close'){
   const buttons=icons();
   if(buttons.length===1)buttons[0].dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
   return {closed:true};
 }
 const tile='.emojiEmojiItememojiItem,[data-e2e=sticker-item],[data-e2e=emoji-item],'+
   '[data-e2e=favorite-sticker],[data-e2e=custom-emoji-item]';
 const inPanel=sel=>all(sel,panel).filter(safe);
 const bar=inPanel('[role=tablist],.componentsemojitabs,.componentsemojitabBar,[class*=tabList i],'+
   '[class*=tabBar i],[class*=tabNav i],[data-sm-tabs]').find(e=>!e.querySelector(tile));
 const tabSel='[role=tab],[data-e2e=emoji-tab],[data-e2e=sticker-tab],.componentsemojitabItem,[class*=tabItem i]';
 let buttons=bar?all(tabSel+',button',bar):inPanel(tabSel);
 if(!buttons.length&&bar)buttons=[...bar.children].filter(e=>e.querySelector('svg,img')&&e.getClientRects().length);
 buttons=buttons.filter(e=>safe(e)&&!e.closest(tile+',a,input,form')&&!e.querySelector(tile+',input,a')&&
   !buttons.some(o=>o!==e&&o.contains(e)));
 const tabs=buttons.map((el,i)=>{
   const symbol=el.querySelector('img,svg');
   const title=clean(el.getAttribute('aria-label')||el.title||el.dataset.group||el.dataset.tabName||label(el)||
     symbol?.getAttribute('aria-label')||symbol?.getAttribute('alt')||symbol?.getAttribute('title')||
     symbol?.querySelector('title')?.textContent);
   const active=el.getAttribute('aria-selected')==='true'||el.dataset.active==='true'||el.dataset.state==='active'||
     el.matches('[aria-current=true],[aria-current=page],[aria-pressed=true]')||
     /active|selected|current/i.test((el.getAttribute('class')||'').replace(/inactive|unselected/ig,''));
   return {el,name:title||('分类 '+(i+1)),active,disabled:el.matches(':disabled,[aria-disabled=true]')||
     /添加|管理|上传|编辑|搜索|商店|商场|设置|^(\+|＋)$/.test(title)};
 });
 const grids=inPanel('.componentsemojitabPanel,[role=tabpanel],[data-sm-grid]').filter(e=>!e.closest(tile));
 const grid=grids.find(e=>grids.every(o=>e===o||e.contains(o)))||(!grids.length?panel:null);
 if(!grid)return block('当前表情分组不唯一，请稍后重试');
 const active=tabs.filter(t=>t.active);
 if(!active.length){
   const related=tabs.filter(t=>grid.id&&t.el.getAttribute('aria-controls')===grid.id||
     t.el.id&&grid.getAttribute('aria-labelledby')===t.el.id);
   if(related.length===1)active.push(related[0]);
 }
 const group=active.length===1?active[0].name:clean(grid.dataset.group||grid.getAttribute('aria-label'))||
   (tabs.length===1?tabs[0].name:tabs.length?'当前表情':'抖音表情');
 const groups=tabs.filter(t=>!t.disabled).map(t=>t.name);
 const known=!tabs.length||groups.includes(group);
 const ambiguous=new Set(groups).size!==groups.length||active.length>1;
 if(ambiguous)return block('无法区分同名表情分组');
 const rows=all(tile,grid).filter(e=>safe(e)&&!e.closest('a,form')&&!e.parentElement.closest(tile));
 const scrollable=e=>e.scrollHeight>e.clientHeight+1&&/auto|scroll|overlay/.test(getComputedStyle(e).overflowY);
 const scroller=[grid,...grid.querySelectorAll('[class*=scroll i],[style*=overflow],[class*=virtual i]')]
    .find(e=>scrollable(e)&&(!rows.length||e.contains(rows[0])))||grid;
 const max=Math.max(0,scroller.scrollHeight-scroller.clientHeight);
 const pos=scroller.scrollTop;
 const move=y=>{scroller.scrollTop=y;scroller.dispatchEvent(new Event('scroll'));};
 const busy=!!inPanel('[aria-busy=true],[role=progressbar],[class*=loading i]').length;
 const info={groups,group,known,pos,max,busy,tabEvidence:(!bar||!!tabs.length)&&known&&
    !tabs.some(t=>t.disabled)&&(!bar||bar.scrollWidth<=bar.clientWidth+1)};
 if(step==='open'||step==='info')return info;
 const describe=el=>{
   const content=img=>safe(img)&&!img.closest('[class*=badge i],[class*=tag i],[data-badge],[data-e2e=sticker-label]');
   const hit=[...el.querySelectorAll('.emojiEmojiItemimgBox img')].find(content)||[...el.querySelectorAll('img')].find(content);
   const title=clean(label(el.querySelector('.emojiEmojiItememojiItemDesc,[data-e2e=sticker-name]'))||
     el.dataset.stickerName||el.dataset.emojiName||hit?.getAttribute('alt')||hit?.title||el.getAttribute('aria-label')||el.title);
   const key=identity(el,hit);
   const id=key.uid||key.asset?'dy-'+hash(group)+'-'+(key.uid?'s'+key.uid:'a'+key.asset):'';
   // Personal stickers can be image-only. Never key them by list position.
   const name=title||(id?'自定义表情 '+hash(id).slice(0,5).toUpperCase():'');
   const badges=all('[class*=badge i],[class*=tag i],[data-badge],[data-e2e=sticker-label]',el);
   const text=badges.map(v=>[label(v),v.dataset.badge,v.title,v.getAttribute('aria-label')].join(' ')).join(' ');
   const tags=[...new Set(text.match(/上新|新品|限定|限时|新款/g)||[])];
   const available=!el.matches(':disabled,[aria-disabled=true],[data-available=false],[class*=disabled i]')&&
     !/下架|已失效|不可用|已过期/.test(text);
   return {el,hit,key,id,name,group,available,tags};
 };
 const entries=rows.map(describe);
 const signature=hash(entries.map(v=>v.id+'|'+v.name).join(';'));
 if(step==='tab'){
   const tab=tabs.find(t=>!t.disabled&&t.name===opt.group);
   if(group===opt.group)return {unchanged:true};
   if(!tab||!known)return block('无法确认原生表情分类');
   tab.el.click();
   return {previous:signature};
 }
 // A passive read has no target tab. It stays on the already visible
 // group and never invokes the open, tab, scroll, verify or submit actions.
 if(step==='visible'){
   if(!known||busy)return {pending:true};
 }else if(opt.group!==group)return {changed:true};
 if(step==='move'){move(opt.pos);return {moved:true};}
 if(step==='verify'||step==='submit'){
   const hits=entries.filter(v=>v.id&&v.id===opt.id);
   if(hits.length!==1||hits[0].name!==opt.name)return block('表情不唯一或已变化，未提交');
   const v=hits[0];
   if(!v.available||busy||!v.hit||!v.hit.isConnected||!safe(v.hit)||!v.hit.getClientRects().length||
      v.hit.closest('a,form,[aria-disabled=true],button:disabled')||!v.el.contains(v.hit))
      return block('表情暂不可用，未提交');
   if(step==='verify')return {verified:true};
   const baseline={catalog:true,last:highWater(),...v.key};
   v.hit.click();
   return baseline;
 }
 const thumb=img=>{
   if(!img?.complete||!img.naturalWidth||!img.naturalHeight||tiny(img)||placeholder(img.currentSrc||img.src))return '';
   try{
     const c=document.createElement('canvas');c.width=c.height=48;
     const ctx=c.getContext('2d'),scale=48/Math.max(img.naturalWidth,img.naturalHeight);
     const w=img.naturalWidth*scale,h=img.naturalHeight*scale;
     ctx.imageSmoothingQuality='high';ctx.drawImage(img,(48-w)/2,(48-h)/2,w,h);
     return c.toDataURL('image/png');
   }catch{return '';}
 };
 const total=grid.getAttribute('data-total')??grid.getAttribute('aria-setsize')??rows[0]?.getAttribute('aria-setsize');
 const end=grid.matches('[data-has-more=false],[data-complete=true]')||
   !!all('[data-e2e=sticker-list-end],[data-has-more=false]',grid).length;
 const seenImages=new Set(opt.seen),seenSources=new Set(opt.mediaSeen);
 const items=entries.filter(v=>v.id&&v.name&&v.name.length<=96&&v.hit).map(v=>{
   const src=opt.images?media(v.hit):'';
   // CDN hosts and query signatures rotate. A new asset path or a changed
   // inline image, even under the same sticker id, needs a new thumbnail.
   const assetKey=src?hash(src.startsWith('data:')?src:new URL(src).pathname):v.key.asset;
   const cached=!!assetKey&&opt.cached?.[v.id]===assetKey;
   return {id:v.id,name:v.name,group,available:v.available,tags:v.tags,assetKey,
     image:opt.images&&!cached&&!seenImages.has(v.id)?thumb(v.hit):'',
     _media:!cached&&!seenSources.has(v.id)?src:''};
 });
 // One bounded wait for the visible batch, never a timer per image. Native
 // lazy loaders often populate src from IntersectionObserver after scrolling.
 const viewport=scroller.getBoundingClientRect();
 const lazy=opt.images&&entries.some(v=>{
   if(!v.hit||seenSources.has(v.id)||seenImages.has(v.id))return false;
   const b=v.el.getBoundingClientRect();
   if(b.bottom<=viewport.top||b.top>=viewport.bottom)return false;
   const raw=v.hit.currentSrc||v.hit.getAttribute('src')||'';
   return (!raw||tiny(v.hit)||placeholder(raw))&&!media(v.hit);
 });
 return {...info,items,signature,lazy,missing:items.length!==rows.length,end,
   total:total!=null&&/^\d+$/.test(total)?Number(total):null,step:Math.max(1,Math.floor(scroller.clientHeight*.78))};
}"""

# WebView2's ExecuteScript returns synchronous values. Every round trip checks
# the active title, the editor and draft again, even on the last click.
_CALL = """(name,step,opt)=>{
 const result=("""+embedded.SCRIPT+""")(
   step==='receipt'?'receipt':'catalog',name,step,opt,("""+_PICKER+"""));
 return result?.error?{blocked:result.error}:result;
}"""


def _call(dy, recipient, step, **options):
    result = dy.evaluate(_CALL, recipient, step, options)
    if isinstance(result, dict) and result.get('blocked'):
        raise BeforeSendError(result['blocked'])
    return result


class _Cancelled(Exception):
    pass


def _checkpoint(cancel):
    if cancel and cancel():
        raise _Cancelled


def _assets(catalog, group=None):
    return {v['id']: v['assetKey'] for v in (catalog or {}).get('items', ())
            if v.get('image') and v.get('assetKey') and (not group or v.get('group') == group)}


def _open(dy, name, cancel=None):
    if not isinstance(name, str) or not name.strip():
        raise BeforeSendError('请先打开要读取的抖音会话')
    _checkpoint(cancel)
    initial = _call(dy, name, 'open')
    if not initial.get('opened'):
        return initial, False
    deadline = time.monotonic() + 3.2
    while time.monotonic() < deadline:
        time.sleep(.075)
        panel = _call(dy, name, 'info')
        if cancel and cancel():
            _restore(dy, name, None, True)
            raise _Cancelled
        if not panel.get('closed') and not panel.get('busy'):
            return panel, True
    raise BeforeSendError('表情面板尚未加载，请稍后重试')


def _restore(dy, name, original, opened):
    """Only restore this same conversation. Never navigate, focus or type."""
    try:
        if original:
            result = _call(dy, name, 'tab', group=original['group'])
            if 'previous' in result:
                time.sleep(.09)
            _call(dy, name, 'move', group=original['group'], pos=original['pos'])
        if opened:
            _call(dy, name, 'close')
    except Exception:
        # A changed title, draft, or closed picker takes priority over cleanup.
        pass


def _scan(dy, name, group, rows, deadline, target=None, catalog=None, cancel=None):
    """Visit the native scrollport. A stable bottom by itself proves no removal."""
    _checkpoint(cancel)
    cached = _assets(catalog, group)
    change = _call(dy, name, 'tab', group=group)
    previous = change.get('previous')
    if previous:
        time.sleep(.09)
    ready_by = min(deadline, time.monotonic() + 2.5)
    seen = set()
    clean = True
    started = False
    last = None
    stable = 0
    waited = set()
    # Both time and iteration limits cover infinitely refreshing GIF results.
    for _ in range(130):
        _checkpoint(cancel)
        if time.monotonic() >= deadline:
            return False
        page = _call(dy, name, 'page', group=group, images=not target, cached=cached,
                     seen=[key for key in seen if rows[key]['image']],
                     mediaSeen=[key for key in seen if rows[key].get('_media','').startswith('data:')])
        _checkpoint(cancel)
        if page.get('closed'):
            raise BeforeSendError('表情面板已关闭，请重新打开')
        if page.get('changed') or page.get('busy') or page['signature'] == previous:
            if time.monotonic() >= ready_by:
                return False
            time.sleep(.08)
            continue
        previous = None
        if not started:
            started = True
            if page['pos'] > 0:
                _call(dy, name, 'move', group=group, pos=0)
                time.sleep(.08)
                continue
        if page.get('lazy') and page['pos'] not in waited and time.monotonic()+.2 < deadline:
            waited.add(page['pos'])
            time.sleep(.18)
            continue
        current = set()
        for item in page['items']:
            key = item['id']
            if key in current or (key in rows and rows[key]['name'] != item['name']):
                clean = False
                if target and key == target['id']:
                    raise BeforeSendError('表情不唯一，请刷新表情库后重新选择')
            current.add(key)
            seen.add(key)
            if key in rows:
                for field in ('image','_media','assetKey'):
                    if not item.get(field):
                        item[field] = rows[key].get(field,'')
            rows[key] = item
        if target and target['id'] in current:
            match = rows[target['id']]
            if match['name'] != target['name']:
                raise BeforeSendError('表情名称已变化，请重新选择')
            if not match['available']:
                raise MissingSticker('该表情已标记为不可用，未提交')
            return True
        if page['missing']:
            clean = False
        stamp = (page['signature'], page['pos'], page['max'], len(seen))
        stable = stable+1 if stamp == last else 0
        last = stamp
        if page['pos'] < page['max'] - 1:
            if stable > 4:
                return False
            _call(dy, name, 'move', group=group, pos=page['pos']+page['step'])
            time.sleep(.075)
            continue
        # Give lazy-loaded rows a chance to arrive at the end of the list.
        if stable >= (2 if (seen or page['end']) and not page.get('lazy') else 7):
            total = page['total']
            evidence = len(seen) == total if total is not None else page['end'] and bool(seen)
            return bool(clean and page['tabEvidence'] and evidence)
        time.sleep(.095)
    return False


def read_visible(dy, name, catalog=None):
    """Inspect the mounted group in one call, without opening or touching it.

    The observer can race panel close, a draft, a tab switch or a new chat.
    None means no safe update. Nothing in this path retries or navigates.
    """
    if not isinstance(name, str) or not name.strip():
        return None
    try:
        page = _call(dy, name, 'visible', images=True, cached=_assets(catalog))
    except BeforeSendError:
        return None
    if not isinstance(page, dict) or not page.get('known') or page.get('busy'):
        return None
    items = page.get('items', ())
    if len({v['id'] for v in items}) != len(items):
        return None
    return page


def merge_visible(page, old):
    """Produce only changed rows. A virtualized viewport cannot prove removal."""
    if not page or not page.get('group') or not page.get('known') or page.get('busy'):
        return None
    group = page['group']
    previous = {v['id']: v for v in (old or {}).get('items', ())}
    current = {v['id']: v for v in page['items']}
    if len(current) != len(page['items']) or any(v.get('group') != group for v in current.values()):
        return None
    changed = []
    for key, row in current.items():
        saved = previous.get(key)
        item = dict(row)
        if saved:
            if saved.get('group') != group:
                return None
            if not item.get('assetKey'):
                item['assetKey'] = saved.get('assetKey', '')
            update_image = bool(item.get('_media') or item.get('image')) and (
                not saved.get('image') or item['assetKey'] != saved.get('assetKey'))
            if not update_image:
                if all(item.get(field) == saved.get(field) for field in ('name', 'tags', 'available')):
                    continue
                # The cache reuses the existing pixels after scheduling. Do not
                # re-download a picture solely because a badge or label changed.
                item.pop('_media', None)
                item.pop('image', None)
        changed.append(item)
    # Reaching the bottom is not enough: only an exact native group count
    # with no pending or unidentified tiles proves that a sticker disappeared.
    if (page.get('total') == len(current) and not page.get('missing') and
            not page.get('lazy') and (current or page.get('end'))):
        for key, row in previous.items():
            if row.get('group') == group and key not in current and row.get('available', True):
                item = {k: row[k] for k in ('id', 'name', 'tags', 'group', 'assetKey') if k in row}
                changed.append(dict(item, available=False))
    if changed:
        return {'partial': True, 'complete': False, 'items': changed}
    return None


def read_catalog(dy, name, catalog=None, cancel=None):
    """Return a snapshot, keeping partial results separate from proven removals."""
    rows = {}
    original, opened = None, False
    result = {'complete': False}
    try:
        original, opened = _open(dy, name, cancel=cancel)
        groups = list(dict.fromkeys([original['group'], *original['groups']]))
        complete = bool(original['tabEvidence'] and len(groups) <= 24)
        deadline = time.monotonic()+22
        for group in groups[:24]:
            _checkpoint(cancel)
            if time.monotonic() >= deadline:
                complete = False
                break
            if not _scan(dy, name, group, rows, deadline, catalog=catalog, cancel=cancel):
                complete = False
        _checkpoint(cancel)
        final = _call(dy, name, 'info')
        result['complete'] = bool(complete and rows and final.get('groups') == original['groups'])
        if not rows:
            result['error'] = '暂未识别到可选择的原生表情，请检查会话或稍后重试'
    except _Cancelled:
        return {'cancelled':True,'complete':False,'items':[]}
    except Exception as exc:
        result['error'] = str(exc).splitlines()[0][:130] if str(exc) else '表情读取未完成'
    finally:
        _restore(dy, name, original, opened)
    result['items'] = list(rows.values())
    return result


def send_sticker(dy, name, item, test=False):
    """Locate once and click once. A transport error after the click is ambiguous."""
    original, opened = None, False
    try:
        if not isinstance(item, dict) or not all(isinstance(item.get(k), str) and item[k].strip()
                                                for k in ('id','name','group')):
            raise BeforeSendError('表情信息不完整，请重新选择')
        if item.get('available') is False:
            raise MissingSticker('该表情不可用，未提交')
        target = {key:item[key] for key in ('id','name','group')}
        dy._locate(name, viewing=False)
        original, opened = _open(dy, name)
        if target['group'] not in [original['group'], *original['groups']]:
            raise BeforeSendError('当前账号未显示该表情分组，请刷新表情库')
        rows = {}
        complete = _scan(dy, name, target['group'], rows, time.monotonic()+12, target)
        if target['id'] not in rows:
            if complete:
                raise MissingSticker('当前表情分组没有该表情，未提交')
            raise BeforeSendError('无法确认该表情，请刷新表情库后重试')
        verified = _call(dy, name, 'verify', **target)
        if not verified.get('verified'):
            raise BeforeSendError('表情分组或目标已变化，未提交')
    except Exception as exc:
        _restore(dy, name, original, opened)
        if isinstance(exc, (BeforeSendError, MissingSticker)):
            raise
        raise BeforeSendError(str(exc)) from exc
    if test:
        _restore(dy, name, original, opened)
        return

    # Never retry, re-open a picker or substitute text beyond this point.
    baseline = _call(dy, name, 'submit', **target)
    if isinstance(baseline, dict) and (baseline.get('closed') or baseline.get('changed')):
        raise BeforeSendError('表情面板已变化，未提交')
    if not isinstance(baseline, dict) or not baseline.get('catalog') or 'last' not in baseline:
        raise RuntimeError('未收到表情提交结果，请在抖音中确认')
    deadline = time.monotonic()+embedded.CONFIRM_TIMEOUT
    while time.monotonic() < deadline:
        time.sleep(.25)
        try:
            if _call(dy, name, 'receipt', **baseline) is True:
                return
        except Exception as exc:
            raise RuntimeError('已尝试发送，无法核对回执，请在抖音中确认') from exc
    raise RuntimeError('未确认本人新增的匹配表情，请检查抖音，避免重复发送')
