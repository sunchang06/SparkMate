"""Read the loaded Douyin friend directory, independently of private chats."""
from collections import Counter
import time

# Only interact with navigation controls. Don't click a person or message during sync.
DIRECTORY = r"""
(action, opened, withPhotos, target) => {
 const visible=e=>e && e.getClientRects().length>0 && getComputedStyle(e).visibility!=='hidden';
 const q=(s,ctx=document)=>Array.from(ctx.querySelectorAll(s)).filter(visible);
 const txt=e=>(e.innerText || e.getAttribute('aria-label') || e.title || '').trim();
 // Keep URLs inside WebView2. The app only receives small, round thumbnails.
 const photoKey=Symbol.for('sparkmate.activeFriendPhotos');
 if(action==='open'||action==='discardPhotos')delete window[photoKey];
 if(action==='discardPhotos')return true;
 const collectPhotos=()=>{
   const job=window[photoKey];
   if(!job)return {photos:[],waiting:false};
   const photos=job.ready.splice(0,64);
   return {photos,waiting:job.pending>0||job.ready.length>0};
 };
 if(action==='photos')return collectPhotos();
 const capture=(row,name,key,compact=false)=>{
   if(!withPhotos||!name)return;
   const img=row.querySelector('.commonIMAvataravatarContainer img,[class*=avatar i] img,img[class*=avatar i]')
     ||(!compact&&row.querySelector('img:not([class*=streak i]):not([class*=icon i])'));
   if(!img)return;
   const src=img.currentSrc||img.src;
   if(!src||src.length>131072)return;
   let url;
   try{url=new URL(src)}catch{return}
   if(!/^data:image\/(png|jpeg|webp);base64,/i.test(src)&&
      !(url.protocol==='https:'&&/(^|\.)(douyinpic\.com|douyincdn\.com|byteimg\.com|douyin\.com)$/i.test(url.hostname)))return;
   const job=window[photoKey]??={seen:new Map(),ready:[],pending:0};
   const id=JSON.stringify([name,key]);
   if(job.seen.get(id)===src)return;
   job.seen.set(id,src);
   const image=new Image();
   image.crossOrigin='anonymous';image.referrerPolicy='no-referrer';
   job.pending++;
   image.onerror=()=>{job.pending--};
   image.onload=()=>{
      job.pending--;
      if(window[photoKey]!==job||job.seen.get(id)!==src)return;
      try{
         const canvas=document.createElement('canvas');canvas.width=canvas.height=36;
         const ctx=canvas.getContext('2d');
         const w=image.naturalWidth,h=image.naturalHeight,s=Math.min(w,h);
         if(s<2)return;
         ctx.imageSmoothingQuality='high';
         ctx.beginPath();ctx.arc(18,18,18,0,Math.PI*2);ctx.clip();
         ctx.drawImage(image,(w-s)/2,(h-s)/2,s,s,0,0,36,36);
         job.ready.push([name,canvas.toDataURL('image/png').split(',')[1]]);
      }catch{/* A failed avatar must never discard the contact. */}
   };
   image.src=src;
 };
 // Compact desktop IM exposes the roster inside its contact chooser. Only
 // open the header icon and close our own chooser. No item or submit clicks.
 const chooser='.GroupMangerCreateGroupModalbox';
 const clickIcon=e=>e.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
 const owned=()=>q(chooser+'[data-sparkmate-reading]').find(e=>!e.closest('.semi-modal-content-animate-hide'));
 if(action==='closed'){
   const old=document.querySelector(chooser+'[data-sparkmate-closing]');
   if(!old||!visible(old))return true;
   // WebView2 suspends the animation timeline when its Tk frame is hidden.
   // Finish only the closing transition of the empty chooser we opened.
   const layer=old.closest('.semi-modal-content-animate-hide');
   if(document.hidden && layer){
      for(const a of layer.getAnimations())if(a.animationName?.endsWith('-hide'))a.finish();
      layer.dispatchEvent(new AnimationEvent('animationend',{bubbles:true,animationName:'semi-modal-content-keyframe-hide'}));
   }
   return false;
 }
 if(opened==='picker'){
   const modal=owned()||q(chooser).find(e=>!e.closest('.semi-modal-content-animate-hide'));
   if(!modal)return {pending:true};
   if(modal.querySelector('input:not([type=checkbox])')?.value ||
      modal.querySelector('input:checked,[aria-checked=true],.componentsUserItemicon_check')){
      modal.removeAttribute('data-sparkmate-reading');
      return {occupied:true};
   }
   if(action==='back'){
     if(!owned())return false;
     modal.removeAttribute('data-sparkmate-reading');
     const close=modal.querySelector('.componentsHeaderclose');
     if(close){
       modal.setAttribute('data-sparkmate-closing','');
       clickIcon(close.querySelector('svg')||close);
     }
     return !!close;
   }
   modal.setAttribute('data-sparkmate-reading','');
   if(action==='claim')return {claimed:true};
   const list=modal.querySelector('.componentsUserListlist');
   if(!visible(list))return {pending:true};
   const rows=q('[data-index]',list).filter(e=>e.querySelector('.componentsUserItemtitle'));
   const entries=rows.map(e=>{
     const name=txt(e.querySelector('.componentsUserItemtitle'));
     if(action==='next')capture(e,name,e.dataset.index,true);
     return [name,e.dataset.index];
   }).filter(x=>x[0]);
   const rowHeight=rows[0]?.offsetHeight;
   const height=list.firstElementChild?.offsetHeight;
   const count=height/rowHeight;
   const expected=Number.isInteger(count)&&count>0&&rows.every(e=>e.offsetHeight===rowHeight&&Number(e.dataset.index)<count)?count:null;
   const pos=list.scrollTop,max=Math.max(0,list.scrollHeight-list.clientHeight);
   const move=y=>{list.scrollTop=y;list.dispatchEvent(new Event('scroll'))};
   if(action==='reset'||action==='expand')move(0);
   if(action==='next'&&pos<max-1&&entries.length&&!entries.some(([name])=>name===target))move(Math.min(max,pos+Math.floor(list.clientHeight*.75)));
   if(action==='more')return false;
   const empty=/暂无好友|暂无朋友|没有可邀请的好友/.test(txt(modal));
   const busy=!!q('[aria-busy=true],[role=progressbar],.semi-spin-wrapper',modal).length;
   return {ready:true,entries,expected,pos,max,busy:busy||(!entries.length&&!empty),empty,...collectPhotos()};
 }
 if(action==='open'){
   const icons=q('.imContainer .LeftPanelHeaderheader > .GroupMangerCreateGroupcreate > svg.GroupMangerCreateGroupicon');
   if(q(chooser).some(e=>!e.closest('.semi-modal-content-animate-hide')))return {occupied:true};
   if(icons.length===1){
     clickIcon(icons[0]);
     return {clicked:'picker'};
   }
 }
 const dirPattern=/^(通讯录|我的好友|全部好友|好友列表|我的朋友|全部朋友|朋友列表|互相关注|互关好友|互关朋友|好友|朋友)(?:\s*[（(]?\s*([\d,]+)\s*(?:人|位)?\s*[）)]?\s*(?:人|位)?)?$/;
 const inRow='[role=listitem],li[class*=item i],article,[contenteditable=true],[class*=message-item i],[class*=comment i],[class*=conversation-item i],a[href*="/user/"]';
 const ctrls=q('button,[role=tab],[role=button],[role=menuitem],[title],[aria-label],[data-e2e],a,span,div,p')
   .filter(e=>!e.closest(inRow)&&e.children.length<7);
 const labelled=pattern=>ctrls.filter(e=>pattern.test(txt(e))&&![...e.children].some(c=>visible(c)&&pattern.test(txt(c))));
 const panel='[role=dialog],[role=tablist],[class*=im-panel i],[class*=chat i],[class*=drawer i],[class*=popover i],[class*=popup i],[class*=tab i],[data-e2e*=im- i]';
 const isTab=e=>e.closest(panel+',button,[role=tab],[role=button],[role=menuitem],[data-e2e*=friend i],[data-e2e*=contact i]');
 const controls=labelled(dirPattern).filter(e=>isTab(e)&&!e.closest('nav:not([role=tablist]),a[href*="/friend"],[class*=feed i]')&&
    (!/^(朋友|好友|互相关注)$/.test(txt(e)) || e.closest(panel+',[role=tab],[aria-controls],[aria-expanded]')));
 const back=labelled(/^(最近会话|最近聊天|会话|私信|聊天|消息)$/).filter(e=>isTab(e)&&!e.closest('[data-e2e=im-entry],header,nav'));
 const tabOf=e=>e?.closest('button,[role=tab],[role=button],[role=menuitem]')||e;
 const active=e=>tabOf(e)?.matches('[aria-selected=true],[data-active=true],[aria-current=page]');
 const roots=q('[class*=friend-list i],[class*=friendList i],[class*=friend_list i],[class*=contact-list i],[class*=contactList i],[class*=contact_list i],[data-e2e*=friend-list i],[data-e2e*=contact-list i],[aria-label=通讯录],[aria-label=好友列表],[aria-label=好友],[aria-label=我的好友],[aria-label=朋友列表]').filter(e=>!e.closest('article,video,nav')&&!e.matches('button,[role=tab],[role=button],a'));
 const total=controls.map(e=>dirPattern.exec(txt(e))).filter(m=>m&&m[2]).sort((a,b)=>(a[1]==='通讯录')-(b[1]==='通讯录'))[0];
 const expected=total?Number(total[2].replace(/,/g,'')):null;
 const group=controls.find(e=>!/^通讯录/.test(txt(e)));
 const control=group||controls[0];
 const trigger=tabOf(control);
 const linked=document.getElementById(trigger?.getAttribute('aria-controls')||'');
 if(action==='back'){
   const t=back.find(e=>/最近会话|最近聊天|会话/.test(txt(e)))||back[0];
   if(t&&!active(t)){tabOf(t).click();return true}
   return false;
 }
 const items='[role=listitem],li,[class*=friend-item i],[class*=contact-item i],[data-e2e*=friend-item i],[data-e2e*=contact-item i],[data-user-id],[data-uid],a[href*="/user/"]';
 if(group && trigger.getAttribute('aria-expanded')==='false' && (action==='open'||action==='expand')){
    trigger.click();return {clicked:true,expanded:true,expected};
 }
 if(group && (trigger.getAttribute('aria-expanded')==='false'||(linked&&!visible(linked)))) {
    if(action==='open'&&!active(control)){trigger.click();return {clicked:true,expected}}
    return {pending:true,expected};
 }
 if(visible(linked))roots.splice(0,roots.length,linked);
 if(roots.length>1&&roots.every(e=>e.parentElement===roots[0].parentElement&&e.matches('li,[role=listitem]'))){
    roots.splice(0,roots.length,roots[0].parentElement);
 }
 if(!roots.length){
   for(const e of q('[class*=friend-item i],[class*=contact-item i],[data-e2e*=contact-item i],[data-e2e*=friend-item i]')){
     const parent=e.closest('[role=list],ul,[class*=scroll i]')||e.parentElement;
     if(parent&&!roots.includes(parent))roots.push(parent);
   }
 }
 if(!roots.length && (opened||controls.some(active))){
   const container=control?.closest('[role=dialog],[class*=drawer i],[class*=im-panel i],[class*=popover i],[class*=popup i]')||control?.parentElement;
   for(const list of container?q('[role=tabpanel],[role=list],ul,[class*=virtual i],[class*=scroll i]',container):[]){
     if(list.closest('[class*=conversation i],[class*=session i],article,nav,[aria-label*=群聊],[aria-label*=推荐]')||list.querySelector('video,[contenteditable=true],textarea'))continue;
     if(list.querySelector(items)||list.querySelectorAll('img').length>=2)roots.push(list);
   }
 }
 if(action==='open'&&!roots.length){
    const icon=q('[aria-label="通讯录"],[title="通讯录"],[title="好友列表"],[aria-label="好友列表"],[data-e2e="im-contacts"],[data-e2e="im-contact-entry"]')[0];
    const launch=control||icon;
    if(launch&&!active(launch)){tabOf(launch).click();return {clicked:true,expected}}
    return {pending:!!launch,expected};
 }
 if(!roots.length)return {pending:true,expected};
 const rank=e=>e.querySelectorAll(items+',img').length;
 const root=roots.map(e=>[e,rank(e)]).sort((a,b)=>b[1]-a[1])[0][0];
 const isScroller=e=>e&&visible(e)&&e.clientHeight>40&&e!==document.body&&e!==document.documentElement&&/auto|scroll|overlay/.test(getComputedStyle(e).overflowY);
 let box=[root,...q('div,ul,section,[role=list]',root)].filter(isScroller)
    .sort((a,b)=>(b.scrollHeight-b.clientHeight)-(a.scrollHeight-a.clientHeight))[0];
 for(let e=root.parentElement;!box&&e&&e!==document.body;e=e.parentElement){
    if(e.querySelector('video,textarea,[contenteditable=true]'))break;
    if(isScroller(e))box=e;
 }
 const scroll=y=>{box.scrollTop=y;box.dispatchEvent(new Event('scroll'))};
 if(action==='reset'||action==='expand'){if(box)scroll(0);return {ready:true,expected}}
 if(action==='more'){
    const more=q('button,[role=button]',root).filter(e=>/^(加载更多|加载更多好友|查看更多好友)$/.test(txt(e))&&
      !e.disabled&&!e.matches('[aria-disabled=true]')&&!e.closest('[data-user-id],[data-uid],a,[class*=friend-item i],[class*=contact-item i]'));
    if(more.length===1){more[0].click();return true}
    return false;
 }
 const rows=new Set();
 const selectors='[class*=nickname i],[class*=user-name i],[class*=userName i],[data-e2e*=name i],[class*=displayName i],[class*=name i],[class*=title i]';
 const elements=q(items+',img,'+selectors,root);
 if(root.matches(items))elements.unshift(root);
 for(const el of elements){
    if(el.closest('[aria-label*=群聊],[aria-label*=推荐],[class*=recommend i],[class*=group-list i],[class*=conversation-item i]'))continue;
    let row=el.closest('[role=listitem],li,[class*=friend-item i],[class*=contact-item i],[data-e2e*=contact-item i],[data-e2e*=friend-item i],[data-user-id],[data-uid]');
    if(!row||!root.contains(row)){
      row=el.closest('a[href*="/user/"]');
      if(!row||!root.contains(row)||!txt(row)){
        row=el;
        if(!el.matches(selectors))while(row&&row!==root&&(row.clientWidth<95||!txt(row)))row=row.parentElement;
      }
    }
    if(!row||!root.contains(row)||!visible(row))continue;
    if(row===root&&!row.matches(items))continue;
    if(row.getBoundingClientRect().height>160||row.matches('button,[role=tab]'))continue;
    rows.add(row);
 }
 const entries=[];
 for(const row of rows){
    let parent=row.parentElement;
    while(parent&&parent!==root&&!rows.has(parent))parent=parent.parentElement;
    if(parent&&rows.has(parent))continue;
    const link=row.matches('a[href*="/user/"]')?row:row.querySelector('a[href*="/user/"]');
    const label=q(selectors,row).find(e=>txt(e))||q('a[href*="/user/"]',row).find(e=>txt(e))||row;
    const name=txt(label).split(/\n/)[0].trim();
    if(!name||name.length>100||/^(全部好友|暂无好友|没有更多了?|加载中[.…]*|已到底|已经到底|已加载全部|搜索好友|推荐朋友|新的朋友|群聊|通讯录)$/.test(name))continue;
    const key=row.dataset.userId||row.dataset.uid||link?.getAttribute('href')?.split(/[?#]/)[0]||row.getAttribute('aria-posinset')||row.dataset.index||'';
    if(action==='next')capture(row,name,key);
    entries.push([name,key]);
 }
 const pos=box?.scrollTop||0, max=box?Math.max(0,box.scrollHeight-box.clientHeight):0;
 const busy=!!root.closest('[aria-busy=true]')||!!q('[aria-busy=true],[role=progressbar],[class*=loading i]',root).length;
 const empty=/暂无好友|还没有好友|暂无联系人/.test(txt(root));
 const end=/没有更多了|已经到底|已加载全部/.test(txt(root));
 if(action==='next'&&box&&pos<max-1&&!busy&&!entries.some(([name])=>name===target))scroll(Math.min(max,pos+Math.max(30,Math.floor(box.clientHeight*.66))));
 return {ready:true,entries,expected,pos,max,busy,empty,end,...collectPhotos()};
}
"""

class DirectoryMissing(RuntimeError):
    pass

class Friends(list):
    def __init__(self, values=(), total=None, reason='', avatars=None):
        super().__init__(values)
        self.total=total
        self.reason=reason
        self.avatars=avatars or {}

    def summary(self):
        count=f'{len(self)}/{self.total}' if self.total is not None else str(len(self))
        note=self.reason or ('数量已核对' if self.total is not None else '网页未显示总数')
        return f'好友 {count} 人 · {note}'

class Snapshot(list):
    """Recent chats in sidebar order. Never assign details to an ambiguous name."""
    def __init__(self, recent, friends=None, issue='', recent_issue='', details=None):
        super().__init__(recent)
        self.friends=friends
        self.issue=issue
        self.recent_issue=recent_issue
        if details is None:details=getattr(recent,'details',{})
        self.details={name:details[name] for name,n in Counter(self).items()
                      if n==1 and name in details}


def interrupted(seconds, cancel):
    """Let a user action preempt a background wait without racing the WebView."""
    if cancel is None:
        time.sleep(seconds)
        return False
    end = time.monotonic() + seconds
    while not cancel():
        remaining = end - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(.04, remaining))
    return True

def read_friends(dy, cancel=None, progress=None, target=None):
    def action(op):
        return dy.evaluate(DIRECTORY,op,opened,not target,target or '')
    opened=False
    ready={}
    expected=None
    seen={}
    avatars={}
    waiting=False
    per_page=Counter()
    deadline=time.monotonic()+180
    def result(reason=''):
        # Count stable profile links across virtual pages, and preserve ambiguous names.
        counts=Counter(seen.values()) | per_page
        return Friends(list(counts.elements()),expected,reason,
                       {n:png for n,png in avatars.items() if counts[n]==1})
    try:
        # The chat drawer often paints before its contacts control.
        for attempt in range(9):
            if cancel and cancel():return None
            start=action('open')
            if start.get('occupied'):raise DirectoryMissing('联系人面板正在使用，稍后自动重试')
            if start.get('clicked') or start.get('ready') or start.get('pending'):break
            if attempt<8 and interrupted(.18,cancel):return None
        opened=start.get('clicked',False)
        expected=start.get('expected')
        if not (opened or start.get('ready') or start.get('pending')):
            raise DirectoryMissing('网页未提供可识别的好友入口')
        expanded=start.get('expanded',False)
        for _ in range(22):
            if cancel and cancel():return None
            ready=action('reset' if expanded else 'expand')
            if ready.get('occupied'):raise DirectoryMissing('联系人面板正在使用，稍后自动重试')
            if ready.get('expected') is not None:expected=ready['expected']
            if ready.get('expanded'):
                expanded=opened=True
                continue
            if ready.get('ready'):break
            if interrupted(.16,cancel):return None
        else:
            if expected==0:return Friends([],0)
            raise DirectoryMissing('好友列表尚未加载')
        if interrupted(.07,cancel):return None
        previous=None
        requested_more=None
        changed=time.monotonic()
        published=None
        while time.monotonic()<deadline:
            if cancel and cancel():return None
            part=action('next')
            if not part.get('ready'):raise DirectoryMissing('好友列表在加载时关闭')
            if part.get('expected') is not None:expected=part['expected']
            rows=part['entries']
            avatars.update(part.get('photos',()))
            waiting=part.get('waiting',False)
            for name,key in rows:
                if key:seen[key]=name
            per_page |= Counter(name for name,key in rows)
            current=result()
            if target and target in current:return current
            size=len(current)
            if progress and (size,len(avatars))!=published:
                published=size,len(avatars)
                progress(current)
            stamp=(part['pos'],part['max'],size)
            now=time.monotonic()
            if stamp!=previous:
                changed=now
                previous=stamp
            at_end=part['pos']>=part['max']-1
            if not part['busy'] and at_end:
                if part['empty'] or part.get('end'):break
                # An explicit tab count can end a scan. A virtual spacer only
                # represents loaded rows, even if every current index is present.
                if expected==size and opened!='picker':break
                if requested_more!=stamp:
                    requested_more=stamp
                    if action('more'):
                        changed=now
                        if interrupted(.2,cancel):return None
                        continue
                # An apparently full compact spacer can still append more pages
                # after a delay. Keep a quiet window beyond slow 2.4 s batches.
                quiet=3.4 if opened=='picker' and size and expected==size else (5 if expected is not None or not size else 2.5)
                if now-changed>=quiet:break
            if now-changed>12:return result('加载停滞，名单可能不全')
            if interrupted(.25 if at_end or part['busy'] else .075,cancel):return None
        else:return result('读取超时，名单可能不全')
        # A slow image must not hold up the list or a scheduled task.
        for _ in range(8):
            if not waiting or (cancel and cancel()):break
            try:batch=action('photos')
            except RuntimeError:break
            avatars.update(batch.get('photos',()))
            waiting=batch.get('waiting',False)
            if waiting and not batch.get('photos') and interrupted(.1,cancel):return None
        if expected is not None and len(result())!=expected:return result('数量不符，将重试')
        if not len(result()) and expected!=0 and not part['empty']:raise DirectoryMissing('好友列表已打开，暂未识别到姓名')
        return result()
    finally:
        if opened=='picker' or (not target and (opened or not (cancel and cancel()))):
            try:
                if opened=='picker' and not ready.get('ready') and cancel and cancel():
                    # A task may interrupt between the header click and the
                    # asynchronous mount. Never dismiss a user's edited picker.
                    for _ in range(7):
                        if not action('claim').get('pending'):break
                        time.sleep(.12)
                if ready.get('ready') and opened!='picker' and not (cancel and cancel()):action('reset')
                if opened and action('back') and opened=='picker':
                    for _ in range(4):
                        if action('closed'):break
                        time.sleep(.07)
            except RuntimeError:pass
        if avatars or waiting:
            try:action('discardPhotos')
            except RuntimeError:pass
