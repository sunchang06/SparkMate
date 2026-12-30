"""Read Douyin's private-message sidebar, without reading or scrolling chat bubbles."""
import time
from collections import Counter
import base64
import io

from directory_ui import NAME_SCRIPT
from friends import Snapshot, interrupted
from streak_status import BADGE_PROGRESS


PAGE = r"""(mode,recent,needle,offset)=>{
 const namesFrom=__NAMES__;
 const excluded='[hidden],[aria-hidden=true],.semi-modal-content-animate-hide,'+
    '.StackLayoutStackLayoutV2stackLayerLeaving,.GroupMangerCreateGroupModalbox,'+
    '[data-message-server-id],[class*=message-item i],[class*=messageList i],'+
    '[contenteditable=true],textarea,article,video,nav'+
    (recent?', [class*=friend-list i],[class*=friendList i],[class*=contact-list i],'+
    '[class*=contactList i],[aria-label=通讯录],[aria-label=好友列表],[aria-label=好友]':'');
 const shown=e=>e&&e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'&&!e.closest(excluded);
 const q=(s,ctx=document)=>[...ctx.querySelectorAll(s)].filter(shown);
 const area=recent?'[class*=conversation i],[class*=session i],[data-e2e*=conversation i],[data-e2e*=session i],[class*=chat-list i],[class*=chatList i],[class*=im-list i],[aria-label=私信列表]':
   '[class*=friend i],[class*=contact i],[data-e2e*=contact i],[data-e2e*=friend i],[aria-label=通讯录],[aria-label=好友]';
 const markers=q(area).filter(e=>!e.parentElement?.closest(area));
 const candidates=new Map();
 function score(n,s){
   if(!n||n===document.body||n===document.documentElement||!shown(n)||n.clientHeight<60||
      n.clientWidth>720||n.clientWidth<90||n.querySelector('textarea,[contenteditable=true],video'))return;
    const scrolling=/auto|scroll|overlay/.test(getComputedStyle(n).overflowY);
    if(!scrolling&&n.scrollHeight<=n.clientHeight+1)return;
    candidates.set(n,Math.max(s+(n.scrollHeight>n.clientHeight+1?10:0)+(scrolling?5:0),candidates.get(n)||0));
 }
 for(const m of markers){
    for(let n=m,i=0;n&&i<5;n=n.parentElement,i++)score(n,8-i);
    for(const n of m.querySelectorAll('[class*=scroll i],[role=list],ul,[style*=overflow],[class*=virtual i]'))score(n,9);
    // In some versions the scrolling viewport has only a generated class.
    for(const n of m.querySelectorAll('div,section'))if(n.clientHeight>=60&&n.scrollHeight>n.clientHeight+1&&
      n.querySelector('.conversationConversationItemtitle,[class*=conversation-item i],[data-e2e=conversation-item]'))score(n,9);
 }
 const box=[...candidates.keys()].sort((a,b)=>candidates.get(b)-candidates.get(a))[0];
 const move=y=>{box.scrollTop=y;box.dispatchEvent(new Event('scroll'))};
 if(mode==='reset'||mode==='seek'){
    if(box)move(mode==='seek'?offset:0);
    return !!box;
 }
 // Only use explicit sidebar titles. An editor with nearby avatars may belong
 // to a friend picker or the message pane, neither of which proves a chat.
 const labels=new Map();
 const title='.conversationConversationItemtitle,[class*=nickname i],[class*=userName i],'+
    '[class*=user-name i],[data-e2e*=name i],[class*=conversationName i],[class*=sessionName i],'+
    '[class*=title i],[data-e2e=conversation-title],[data-e2e=session-title],a[href*="/user/"]';
 const row='.conversationConversationItemwrapper,[class*=conversation-item i],[class*=session-item i],'+
    '[class*=conversationItemWrapper i],[data-e2e=conversation-item],[data-e2e=session-item],li,[role=listitem],.item';
 const text=n=>(n.innerText||'').replace(/[\u200b\ufeff]/g,'').trim().split(/\n/)[0].trim();
 const names=[],entries=[],centers=[];
 const previewSelector='.conversationConversationItempreview,.conversationConversationItemlastMessage,'+
   '.conversationConversationItemmessage,[data-e2e=message-preview],[data-e2e=conversation-preview],'+
   '[class*=messagePreview i],[class*=lastMessage i],[class*=lastMsg i],.preview';
 const streakSelector='.commonStreaknormalText,.commonStreakstreakText,[class*=streakText i],'+
   '[class*=streakCount i],[data-e2e=streak],[data-e2e=streak-count]';
 const timeSelector='time,.conversationConversationItemtime,[data-e2e=conversation-time],'+
   '[class*=conversationTime i],[class*=sessionTime i],[class*=timestamp i],.time';
 const singleLine=(el,max)=>{
   const value=(el.innerText||'').replace(/[\u200b\ufeff]/g,'').replace(/\s+/g,' ').trim();
   return Array.from(value).slice(0,max).join('');
 };
 const thumbnail=(r,fields)=>{
   // An explicit compact group icon is sometimes cross-origin. Its temporary
   // locator is stripped by resolve_group_avatars before publishing the row.
   const imgs=q('[class*=avatar i] img,img[class*=avatar i],[data-e2e=avatar] img,img.commonConversationIconnoDrag',r)
      .filter(e=>!e.closest(previewSelector+','+streakSelector));
   if(imgs.length!==1)return '';
   const img=imgs[0],w=img.naturalWidth,h=img.naturalHeight,s=Math.min(w,h);
   if(img.matches('img.commonConversationIconnoDrag'))fields.group=true;
   const fallback=()=>{
     const src=img.currentSrc||img.src;
     if(fields.group&&src?.startsWith('https://')&&src.length<=8192)fields._groupAvatar=src;
     return '';
   };
   if(!img.complete||s<2)return fallback();
   try{
     const c=document.createElement('canvas');c.width=c.height=36;
     const ctx=c.getContext('2d');
     ctx.imageSmoothingQuality='high';ctx.beginPath();ctx.arc(18,18,18,0,Math.PI*2);ctx.clip();
     ctx.drawImage(img,(w-s)/2,(h-s)/2,s,s,0,0,36,36);
     return c.toDataURL('image/png').split(',')[1]||fallback();
   }catch{return fallback()}
 };
 const details=(r,label)=>{
   if(!r||!r.contains(label))return null;
   const read=(selector,max)=>{
     const hits=q(selector,r).filter(e=>!e.contains(label)&&!e.closest('button')&&
       (selector===previewSelector||!e.closest(previewSelector))&&singleLine(e,max));
     const values=[...new Set(hits.filter(e=>!hits.some(k=>k!==e&&e.contains(k))).map(e=>singleLine(e,max)))];
     return values.length===1?values[0]:'';
   };
   const marks=q('[class*=streak i],[data-e2e*=streak i],[aria-label*=重燃],[title*=重燃]',r)
     .filter(e=>!e.contains(label)&&!e.closest(previewSelector+',button,[data-message-server-id]'));
   const fields={streak:(__BADGE_PROGRESS__)(marks)||read(streakSelector,24),
     time:read(timeSelector,24),preview:read(previewSelector,50)};
   fields.avatar=thumbnail(r,fields);
   return fields;
 };
 let busy=false, empty=false;
 if(recent)for(const m of markers){
   busy ||= !!m.closest('[aria-busy=true]') || !!q('[aria-busy=true],[role=progressbar],[class*=loading i]',m).length;
   empty ||= /^(暂无会话|暂无消息|暂无私信|暂无聊天记录|还没有会话|还没有消息|暂时没有消息|暂无最近会话)[。！]?$/.test(m.innerText.trim());
   const rows=m.matches(row)?[m]:q(row,m);
   if(!rows.length)rows.push(m);
   for(const r of rows){
     const options=r.matches(title)?[r]:q(title,r);
     const titles=options.filter(e=>text(e)&&!e.closest('[class*=preview i],[class*=lastMessage i],[data-e2e=message-preview],button'));
     if(!titles.length)continue;
     // Some versions omit row wrappers, placing each title directly in the list.
     if(r===m&&!m.matches(row)){
       for(const n of titles)if(!titles.some(c=>n!==c&&n.contains(c)))labels.set(n,null);
     } else {
       const label=titles.find(e=>e.matches('.conversationConversationItemtitle'))||titles[0];
       labels.set(label,label.closest(row)||r);
     }
   }
 }
 if(recent){
   const top=box?.getBoundingClientRect().top||0;
   const rows=[];
   for(const [label,r] of labels){
     const name=text(label);
     if(!name||name.length>100||/^(最近聊天|最近会话|私信|通讯录|全部消息|加载中[.…]*)$/.test(name))continue;
     const node=r||label;
     const bounds=node.getBoundingClientRect();
     const y=Math.round(bounds.top-top+(box?.scrollTop||0));
     const indexed=node.closest('[data-index],[aria-posinset]');
     const index=indexed?.dataset.index??indexed?.getAttribute('aria-posinset');
     const key=index!=null&&/^\d+$/.test(index)?'i'+index:'y'+y;
     rows.push({name,y,key,r,label,center:y+Math.max(1,bounds.height/2)});
   }
   // The virtualizer may recycle row nodes in a different DOM order.
   rows.sort((a,b)=>a.y-b.y);
   const occurrences=new Map();
   for(const item of rows){
     names.push(item.name);
     centers.push(Math.round(item.center));
     if(!needle&&mode==='next'){
       const seq=occurrences.get(item.key)||0;occurrences.set(item.key,seq+1);
       entries.push([item.key+'-'+seq,details(item.r,item.label)]);
     }
   }
 } else names.push(...namesFrom(false));
 const found=!!needle&&names.includes(needle);
 if(mode==='has')return found;
 const pos=box?.scrollTop||0,max=box?Math.max(0,box.scrollHeight-box.clientHeight):0;
 if(!recent&&mode==='next'&&!found&&box&&pos<max-1&&names.length&&!busy)move(Math.min(max,pos+Math.max(30,Math.floor(box.clientHeight*.78))));
 return {names,entries,centers,pos,max,height:box?.clientHeight||0,found,scrollable:!!box,busy,empty:empty&&!busy&&!names.length};
}""".replace('__NAMES__', NAME_SCRIPT).replace('__BADGE_PROGRESS__',BADGE_PROGRESS)


def _group_icon(raw):
    """Return only a circular 36px PNG. Original pixels and metadata stay transient."""
    from sticker_media import MAX_ORIGINAL
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_ORIGINAL:
        return ''
    try:
        from PIL import Image, ImageChops, ImageDraw, ImageOps
        with Image.open(io.BytesIO(raw), formats=['PNG','JPEG','WEBP','GIF','AVIF']) as src:
            if min(src.size) < 2 or max(src.size) > 3000 or src.width*src.height > 4_000_000:
                return ''
            icon = ImageOps.fit(src.convert('RGBA'), (36,36), method=Image.Resampling.LANCZOS)
            mask = Image.new('L', (144,144))
            ImageDraw.Draw(mask).ellipse((0,0,143,143), fill=255)
            icon.putalpha(ImageChops.multiply(icon.getchannel('A'), mask.resize((36,36), Image.Resampling.LANCZOS)))
            icon.info.clear()
            out = io.BytesIO()
            icon.save(out, 'PNG')
            return base64.b64encode(out.getvalue()).decode('ascii')
    except Exception:
        return ''  # Optional thumbnail support must not interrupt the signed-in view.


def download_group_avatar(src):
    """Worker only. Use the existing bounded, anonymous HTTPS image fetch."""
    from sticker_media import _download, allowed
    if not allowed(src):
        return ''
    try:
        return _group_icon(_download(src))
    except Exception:
        return ''


def resolve_group_avatars(dy, rows, cancel=None):
    """Consume temporary icon locators before rows reach a snapshot, cache or log."""
    from sticker_media import allowed
    pairs = list(rows.items()) if isinstance(rows, dict) else [
        (row.get('name'), row) for row in rows if isinstance(row, dict)]
    pending = [(name, row, row.pop('_groupAvatar', None)) for name, row in pairs if isinstance(row, dict)]
    counts = Counter(name for name, _, _ in pending if isinstance(name, str))
    submit = getattr(dy, 'queue_group_avatar', None)
    for name, row, src in pending:
        if (not src or not isinstance(name, str) or not name.strip() or len(name) > 100
                or counts[name] != 1 or row.get('group') is not True or row.get('avatar')
                or not allowed(src)):
            continue
        if cancel and cancel():
            break
        try:
            if callable(submit):
                submit(name, src)
            else:
                # A renderer-only host can still use an already available resource.
                cached = getattr(getattr(dy, 'host', None), 'cached_image', None)
                if callable(cached):
                    row['avatar'] = _group_icon(cached(src))
        except Exception:
            continue


class ConfirmedEmpty(Snapshot):
    """Only an explicit empty-state label can invalidate a previous roster."""
    confirmed_empty = True

    def __init__(self):
        super().__init__([])


class _Offsets(dict):
    """Keep the uniqueness result from the complete scan, even across virtual pages."""
    def __init__(self, offsets, counts):
        super().__init__((n, y) for n, y in offsets.items() if counts[n] == 1)
        self.ambiguous = {n for n, count in counts.items() if count > 1}

    def clear(self):
        self.ambiguous.clear()
        super().clear()


def _in_view(part, target):
    if not part['found'] or part['busy']:
        return False
    if not part['height'] or not part['max']:
        return True
    center = part['centers'][part['names'].index(target)]
    return part['pos'] - 1 <= center <= part['pos'] + part['height'] + 1


def _seek(page, before, offset, cancel, *, limit=1.15, target=''):
    """Scroll once and wait for real rows. Never keep resetting a debounced renderer."""
    if cancel and cancel():
        return None
    if abs(before['pos'] - offset) <= 1:
        return before
    if not page('seek', offset):
        return before
    deadline = time.monotonic() + limit
    previous = None
    while True:
        if interrupted(.028, cancel):
            return None
        part = page('inspect')
        names = part['names']
        now = time.monotonic()
        if names and not part['busy']:
            # A fixed DOM list can scroll without changing its titles. The
            # previous virtual window usually has no row at the new centre.
            fresh = names != before['names']
            full = (len(part['centers']) > 1 and min(part['centers']) <= part['height']
                    and max(part['centers']) >= part['max'])
            stamp = (part['pos'], names, part['centers'])
            if (fresh or full or (target and _in_view(part, target))) and stamp == previous:
                return part
            previous = stamp
        if now >= deadline:
            return part


def _find_target(page, target, cache, cancel):
    hints = cache.get('_recent_offsets', {})
    if target in getattr(hints, 'ambiguous', ()):
        raise RuntimeError('发现同名会话，请先设置唯一备注')
    hint = hints.get(target)
    expires = time.monotonic() + (2.5 if hint is not None else 1.4)
    part = page('inspect')
    while True:
        if cancel and cancel():
            return []
        if part['names'].count(target) > 1:
            raise RuntimeError('发现同名会话，请先设置唯一备注')
        if _in_view(part, target):
            return [target]
        # After leaving a chat, the sidebar may first contain only a pinned
        # row, even while its virtual spacer already has the final height.
        if not part['busy'] and part['names'] and (hint is None or
                (part['max'] and (len(part['names'])>1 or part['found']))):
            break
        if time.monotonic() >= expires or part.get('empty') and hint is None:
            return []
        if interrupted(.055, cancel):
            return []
        part = page('inspect')

    def hit(current):
        if current['names'].count(target) > 1:
            raise RuntimeError('发现同名会话，请先设置唯一备注')
        return current['found'] and not current['busy']

    if part['found'] and part['max']:
        # The DOM can still contain the previous window immediately after
        # reset. Bring the measured row back on screen before reporting it.
        hint = max(0, part['centers'][part['names'].index(target)]-part['height']//2)
    if hint is not None and part['max']:
        part = _seek(page, part, min(hint, part['max']), cancel, target=target)
        if not part or (cancel and cancel()):
            return []
        if hit(part):
            return [target]
    if part['pos'] > 1:
        part = _seek(page, part, 0, cancel, target=target)
    # Reordering, size changes and stale positions fall back to an overlapping
    # walk. The caller still verifies the current chat title before navigation.
    deadline = time.monotonic()+35
    bottom = None
    for _ in range(420):
        if not part or (cancel and cancel()):
            return []
        if hit(part):
            if hint is not None:
                hints[target] = part['pos']
            return [target]
        if time.monotonic() >= deadline:
            raise RuntimeError('最近会话定位超时，请稍后重试')
        if part['busy'] or not part['names'] or part['pos'] >= part['max']-1:
            if bottom is None:
                bottom = time.monotonic()
            limit = 1.4 if hint is not None or part['busy'] or not part['names'] else .45
            if time.monotonic()-bottom >= limit or interrupted(.065, cancel):
                return []
            part = page('inspect')
            continue
        bottom = None
        step = max(30, int(part['height']*.78))
        part = _seek(page, part, min(part['max'],part['pos']+step), cancel, target=target)
    return []


def _merge_page(rows, names, entries, recycled):
    """Deduplicate the overlap between consecutive windows, never by nickname alone."""
    pairs = list(zip(names, entries))
    if not recycled:
        for name, (key, _) in pairs:
            if key in rows and rows[key][0] != name:
                # Some older lists repaint a few unpositioned child nodes
                # inside a very tall spacer. In that case y is a *slot*,
                # and only a common page boundary can anchor the next batch.
                if key.startswith('i'):
                    raise RuntimeError('最近会话顺序正在变化')
                recycled = True
                break
    if recycled:
        before = [name for name, _ in rows.values()]
        overlap = next((n for n in range(min(len(before), len(names)), 0, -1)
                        if before[-n:] == names[:n]), 0)
        if not overlap:
            raise RuntimeError('最近会话顺序正在变化')
        reused = list(rows)[-overlap:]
        pairs = [(name, (reused[i] if i < overlap else ('slot', len(rows)+i-overlap), fields))
                 for i, (name, (_, fields)) in enumerate(pairs)]
    for name, (key, fields) in pairs:
        previous_fields = rows.get(key, ('', {}))[1]
        if fields and not fields.get('avatar') and previous_fields:
            fields['avatar'] = previous_fields.get('avatar','')
        rows[key] = (name, fields)
    return recycled


def scan(dy, recent=True, target='', cancel=None, progress=None):
    def page(action, offset=0):
        return dy.evaluate(PAGE, action, recent, target, offset)

    if cancel and cancel():
        return []
    host = getattr(dy, 'host', dy)
    # Plain mock/alternate hosts may have no writable attributes. The cache
    # is optional and must never determine whether a scan succeeds.
    cache = getattr(host, '__dict__', {})
    if target and recent:
        return _find_target(page, target, cache, cancel)
    initial = page('inspect') if recent else None
    moved = initial['scrollable'] if recent else page('reset')
    counts = Counter()
    rows = {}
    recycled = False
    offsets = {}
    previous = None
    started = changed = time.monotonic()
    try:
        if moved:
            if recent:
                if _seek(page, initial, 0, cancel) is None:
                    return []
            elif interrupted(.075, cancel):
                return []
        for _ in range(420):
            if cancel and cancel():
                return []
            part = page('next')
            names = part['names']
            if part['found']:
                return [target]
            if part.get('empty') and not counts:
                if recent and not target:
                    cache.pop('_recent_offsets', None)
                return ConfirmedEmpty()
            moved |= part['scrollable']
            if recent and not target and part.get('entries'):
                recycled = _merge_page(rows, names, part['entries'], recycled)
                counts = Counter(name for name, _ in rows.values())
            else:
                counts |= Counter(names)
            for i,name in enumerate(names):
                offset = part['pos']
                if recent and not recycled and part['height'] and i<len(part['centers']):
                    center = part['centers'][i]
                    if part['pos'] <= center <= part['pos']+part['height']:
                        offset = min(part['max'], max(0, round(center - part['height']/2)))
                        offsets[name] = offset
                offsets.setdefault(name, offset)
            if progress and names:
                progress([name for name,_ in rows.values()] if rows else list(counts.elements()))
            now = time.monotonic()
            stamp = part['pos'], part['max'], len(counts)
            if stamp != previous:
                changed = now
                previous = stamp
            if not counts:
                # The friend tab may already be hidden while the chat tab is
                # still mounting. Re-query the DOM instead of publishing zero.
                if now-started >= (1.25 if target else 2.8):
                    return []
            elif not part.get('busy'):
                if names and (not part['scrollable'] or part['max'] == 0):
                    break
                if part['pos'] >= part['max']-1 and now-changed >= (0.45 if target else 1.3):
                    break
            if now-started > 65 or now-changed > 6:
                raise RuntimeError('最近会话读取超时')
            if recent and names and not part['busy'] and part['pos']<part['max']-1:
                step = max(30, int(part['height']*.78))
                if _seek(page, part, min(part['max'],part['pos']+step), cancel) is None:
                    return []
                continue
            delay = .15 if not names or part.get('busy') or part['pos']>=part['max']-1 else .065
            if interrupted(delay, cancel):
                return []
        else:
            raise RuntimeError('最近会话读取未完成')
        if recent and not target:
            cache['_recent_offsets'] = _Offsets(offsets, counts)
            if rows:
                details = {name: fields for name,fields in rows.values() if fields and counts[name] == 1}
                resolve_group_avatars(dy, details, cancel)
                return Snapshot([name for name,_ in rows.values()], details=details)
        return list(counts.elements())
    finally:
        if not target and moved:
            page('reset')
