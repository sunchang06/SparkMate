"""Isolate the verified, live Douyin conversation in its original WebView.

No message HTML, text, media bytes or screenshots are copied out. A user
opening a shared video may forward its public work address to the player.
"""
import time
from embedded import BeforeSendError, SCRIPT
from group_title import MATCH
from shared_video import VIDEO_HOOK

# The WebView retains a desktop-width viewport. Only its left part is visible
# in the clipped Tk host. The percentage matches Browser.CHAT_SCALE.
CHAT_SCALE = 2.5

MOUNT = r"""(name,widthPercent) => {
 const id=Symbol.for('sparkmate.liveChat');
 window[id]?.release();
 const query='.StackLayoutStackChatHeadertitle,[data-e2e=chat-title],.chat-header,.chatHeader';
 const exclude='.StackLayoutStackLayoutV2stackLayerLeaving,[hidden],[aria-hidden=true],.semi-modal-content-animate-hide';
 const login='.douyin_login_new_class,[data-e2e=login-button],[class*=login-modal i]';
 const live=e=>e&&e.isConnected&&e.getClientRects().length>0&&!e.closest(exclude);
 const titles=Array.from(document.querySelectorAll(query)).filter(e=>live(e)&&getComputedStyle(e).visibility!=='hidden');
 const title=titles.length===1?titles[0]:null;
 const matches=()=>(__GROUP_MATCH__)(title,name);
 if(!title||!matches())return 'mismatch';
 const pane=title.closest('.StackLayoutpagespageRoot,[data-e2e=chat-panel],.chat-panel,.chatPanel');
 if(!pane||!live(pane))return 'pending';
 const listSelector='.messageMessageListlist,[data-e2e=message-list],[data-e2e=chat-message-list],.message-list,[role=log]';
 const lists=Array.from(pane.querySelectorAll(listSelector)).filter(e=>live(e)&&!e.closest('[data-message-server-id]'));
 const list=lists.find(e=>lists.every(n=>e===n||e.contains(n)));
 if(!list)return 'pending';
 if(Array.from(document.querySelectorAll(login)).some(live))return 'expired';
 const style=document.createElement('style');
 style.setAttribute('data-sm-view-style','');
 style.textContent=
 'html[data-sm-view],html[data-sm-view] body{overflow:hidden!important;margin:0!important;background:#252632!important}'+
 'html[data-sm-view] body{visibility:hidden!important;pointer-events:none!important}'+
 'html[data-sm-view] :is([data-sm-view-path],[data-sm-popup-path])>:not([data-sm-view-path],[data-sm-popup-path],[data-sm-view-pane],[data-sm-emoji],head,body){visibility:hidden!important;opacity:0!important;pointer-events:none!important}'+
 'html[data-sm-view] :is([data-sm-view-path],[data-sm-popup-path]){transform:none!important;filter:none!important;perspective:none!important;contain:none!important;clip-path:none!important;overflow:visible!important;animation:none!important;transition:none!important;opacity:1!important;will-change:auto!important;content-visibility:visible!important}'+
 'html[data-sm-view] [data-sm-popup-path]{position:static!important;z-index:auto!important;isolation:auto!important;backdrop-filter:none!important}'+
 'html[data-sm-view] [data-sm-view-pane]{position:fixed!important;inset:0 auto auto 0!important;z-index:2147483646!important;visibility:visible!important;transform:none!important;transition:none!important;animation:none!important;width:'+widthPercent+'vw!important;height:100vh!important;max-width:none!important;max-height:none!important;min-width:0!important;min-height:0!important;box-sizing:border-box!important;margin:0!important;border-radius:0!important;overflow:hidden!important}'+
 'html[data-sm-view] [data-sm-view-pane],html[data-sm-view] [data-sm-emoji]{visibility:visible!important;pointer-events:auto!important}'+
 'html[data-sm-view] [data-sm-view-pane] [data-sm-scroll]{overscroll-behavior:contain!important;scrollbar-width:thin!important}'+
 'html[data-sm-view] [data-sm-float]{position:fixed!important;inset:auto auto var(--sm-bottom) var(--sm-left)!important;margin:0!important;transform:none!important;box-sizing:border-box!important;width:var(--sm-width)!important;height:var(--sm-height)!important;min-width:0!important;min-height:0!important;max-width:none!important;max-height:none!important;background:#32333f!important;opacity:1!important;border-radius:12px!important;border:1px solid #484956!important;box-shadow:0 8px 26px #10111b70!important;overflow:hidden!important;isolation:isolate!important;z-index:2147483647!important}'+
 'html[data-sm-view] [data-sm-float][data-sm-grid],html[data-sm-view] [data-sm-float] [data-sm-grid]{overflow:auto!important;overscroll-behavior:contain!important;scrollbar-color:#626371 #32333f;scrollbar-width:thin!important}'+
 'html[data-sm-view] [data-sm-float] [data-sm-grid]{position:absolute!important;inset:0 0 var(--sm-tabs) 0!important;width:100%!important;height:auto!important;box-sizing:border-box!important;min-height:0!important;max-height:none!important;min-width:0!important;max-width:100%!important;margin:0!important;transform:none!important}'+
 'html[data-sm-view] [data-sm-float] [data-sm-tabs]{position:absolute!important;inset:auto 0 0 0!important;height:var(--sm-tabs)!important;width:100%!important;box-sizing:border-box!important;max-height:none!important;min-height:0!important;background:#393a46!important;z-index:2!important;transform:none!important;overflow-y:hidden!important;overflow-x:auto!important}'+
 'html[data-sm-view=hidden] body *{visibility:hidden!important}'+
 'html[data-sm-view=hidden] :is([data-sm-view-pane],[data-sm-emoji]),html[data-sm-view=hidden] :is([data-sm-view-pane],[data-sm-emoji]) *{opacity:0!important;pointer-events:none!important}';
 const html=document.documentElement;
 const path=[];
 for(let p=pane.parentElement;p;p=p.parentElement)path.push(p);
 // Keep the site's own event handlers and editable nodes. In particular,
 // do not clone, move or re-create an emoji picker rendered via a portal.
 const popupSelector='.componentsemojiemojiPanel';
 const popupPath=new Set();
 const popupStyle=document.createElement('style');
 popupStyle.setAttribute('data-sm-popup-style','');
 let popup=null, grid=null, tabs=null, anchor=null;
 const popupResize=new ResizeObserver(()=>{if(popup)layoutPopup();});
 const clearPopup=()=>{
   popupResize.disconnect();
   popupStyle.remove();
   for(const e of popupPath)e.removeAttribute('data-sm-popup-path');
   popupPath.clear();
   popup?.removeAttribute('data-sm-emoji');
   popup?.removeAttribute('data-sm-float');
   grid?.removeAttribute('data-sm-grid');
   tabs?.removeAttribute('data-sm-tabs');
   popup=grid=tabs=anchor=null;
 };
 const layoutPopup=()=>{
   if(!popup||!live(popup))return;
   // The native picker is frequently a viewport-sized, transparent portal.
   // Its original parent and background are outside the clipped chat.
   const parts=Array.from(popup.children).filter(e=>live(e)&&!e.matches('style,script'));
   const nextTabs=parts.find(e=>e.matches('[role=tablist],[class*=tabBar i],[class*=tabList i],[class*=tabNav i],[class*=footer i]'))||
     parts.find(e=>!e.querySelector('.emojiEmojiItememojiItem')&&e.querySelectorAll('svg,[role=tab]').length>1);
   const nextGrid=parts.find(e=>e!==nextTabs&&e.matches('.componentsemojitabPanel'))||
     parts.find(e=>e!==nextTabs&&e.querySelector('.emojiEmojiItememojiItem'))||
     (nextTabs&&parts.length===2?parts.find(e=>e!==nextTabs):popup);
   if(grid!==nextGrid){
     grid?.removeAttribute('data-sm-grid');grid=nextGrid;grid.setAttribute('data-sm-grid','');
   }
   if(tabs!==nextTabs){
     tabs?.removeAttribute('data-sm-tabs');tabs=nextTabs;tabs?.setAttribute('data-sm-tabs','');
   }
   const input=Array.from(pane.querySelectorAll('.messageMsgInputinputRow,.messageEditorinputArea,textarea,[contenteditable=true]'))
     .find(e=>live(e)&&!popup.contains(e)&&!list.contains(e));
   if(anchor!==input){
     if(anchor)popupResize.unobserve(anchor);
     anchor=input;if(anchor)popupResize.observe(anchor);
   }
   const area=pane.getBoundingClientRect();
   const edge=anchor?.getBoundingClientRect().top??(area.bottom-56);
   const bottom=Math.max(8,Math.round(innerHeight-edge)+6);
   const room=innerHeight-bottom-Math.max(48,title.getBoundingClientRect().bottom+6);
   const height=Math.max(80,Math.min(288,Math.floor(area.height*.46),Math.floor(room)));
   const width=Math.max(120,Math.min(368,Math.floor(area.width)-16));
   const left=Math.max(8,Math.floor(area.right-width-8));
   const css='html[data-sm-view] [data-sm-float]{--sm-left:'+left+'px;--sm-bottom:'+bottom+'px;--sm-width:'+width+'px;--sm-height:'+height+'px;--sm-tabs:'+(tabs?42:0)+'px}';
   // Keep geometry out of the observed body. No mutation feedback loop,
   // no edits to React's inline styles and nothing to restore on dismissal.
   if(popupStyle.textContent!==css)popupStyle.textContent=css;
 };
 const floatPopup=()=>{
   // A transformed popover parent creates its own containing block for
   // fixed positioning. Flatten only the popup's private ancestor chain.
   for(let e=popup.parentElement;e&&e!==pane&&!path.includes(e);e=e.parentElement){
     if(e.matches('.messageMsgInputinputRow,[contenteditable=true]'))break;
     e.setAttribute('data-sm-popup-path','');popupPath.add(e);
   }
   popup.setAttribute('data-sm-float','');
 };
 const positionPopup=()=>{
   const choices=Array.from(document.querySelectorAll(popupSelector)).filter(e=>
     live(e)&&!e.closest('[data-message-server-id],article,[class*=comment i]')&&
     (!e.closest('[data-e2e=chat-panel],.StackLayoutpagespageRoot')||pane.contains(e))&&
     e.style.visibility!=='hidden');
   const next=choices.length===1?choices[0]:null;
   if(next!==popup){
     clearPopup();
     if(!next)return;
     popup=next;
     popup.setAttribute('data-sm-emoji','');
     document.head.append(popupStyle);
     floatPopup();
     popupResize.observe(pane);
   }
   if(popup)layoutPopup();
 };
 const state={status:'ready'};
 let composing=false, editingUntil=0;
 const activity=ev=>{
   if(!pane.contains(ev.target)&&!popup?.contains(ev.target))return;
   if(ev.type==='compositionstart')composing=true;
   if(ev.type==='compositionend'||ev.type==='focusout')composing=false;
   editingUntil=performance.now()+1600;
 };
 const edits=['compositionstart','compositionend','input','beforeinput','focusout','paste','drop','keydown'];
 // Only the yes/no result leaves this page. Do not take the WebView away
 // during IME input, sticker selection or while a draft is present.
 state.canYield=()=>check()==='ready'&&!composing&&performance.now()>=editingUntil&&!live(popup);
 const conceal=reason=>{
   state.status=reason;
   html.setAttribute('data-sm-view','hidden');
 };
 const check=()=>{
   if(state.status!=='ready')return state.status;
   if(!style.isConnected||!live(pane)||!live(title)||!live(list)||!pane.contains(title)||!pane.contains(list)||
       !matches()||Array.from(document.querySelectorAll(query)).filter(live).some(e=>e!==title&&pane.contains(e)))conceal('changed');
   else if(Array.from(document.querySelectorAll(login)).some(live))conceal('expired');
   return state.status;
 };
 // The session can lose its verified pane before Tk receives its next health
 // result. Block actions only in that stale state, never intercept typing,
 // composition, paste, Escape, Enter, or a send button in a healthy chat.
 __VIDEO_HOOK__
 const guarded=['pointerdown','mousedown','click','auxclick','keydown','keyup','beforeinput','submit','paste','drop'];
 const guard=ev=>{
   if(state.status==='ready'&&matches()&&live(title)&&live(pane)&&pane.contains(title)){
     if(videoClick(ev))return;
     // The original drawer's back button would show the unmasked sidebar
     // inside the clipped host. Return to the app's inbox instead.
     const back=ev.target.closest?.('.StackLayoutStackTitleBarbackBtn,.StackLayoutStackTitleBarcloseBtn,[data-e2e=chat-back]');
     if(ev.type==='click'&&back&&pane.contains(back)&&!list.contains(back)&&!popup?.contains(back)){
       ev.preventDefault();ev.stopImmediatePropagation();conceal('close');return;
     }
     if((ev.type==='click'||ev.type==='auxclick')&&ev.target.closest?.('a[href]'))ev.preventDefault();
     return;
   }
   if(state.status==='ready')conceal('changed');
   if(ev.cancelable)ev.preventDefault();
   ev.stopImmediatePropagation();
 };
 const obs=new MutationObserver(records=>{
   // Ignore background video animation and unrelated style churn. A DOM
   // replacement, header mutation, or any active panel change still gets
   // checked before the next paint.
   if(!records.some(r=>r.type!=='attributes'||r.attributeName!=='style'||
       pane.contains(r.target)||path.includes(r.target)||r.target===popup||
       popupPath.has(r.target)||r.target.matches?.(popupSelector+','+login)))return;
   if(check()!=='ready')return;
   if(popup||records.some(r=>r.type==='childList'||r.target.matches?.(popupSelector)||
     r.target.querySelector?.(popupSelector)))positionPopup();
 });
 state.check=check;
 state.release=()=>{
   for(const restore of restoreVideo)restore();
   window[Symbol.for('sparkmate.deltaWatch')]?.stop?.();
   obs.disconnect();
   for(const type of edits)window.removeEventListener(type,activity,true);
   for(const type of guarded)window.removeEventListener(type,guard,true);
   window.removeEventListener('resize',positionPopup);
   clearPopup();
   for(const e of path)e.removeAttribute('data-sm-view-path');
   list.removeAttribute('data-sm-scroll');
   pane.removeAttribute('data-sm-view-pane');
   // A framework can replace an entire subtree with a clone, including our
   // temporary attributes. Clean its live copies as well as the old nodes.
   const attrs=['data-sm-scroll','data-sm-view-path','data-sm-view-pane','data-sm-emoji','data-sm-popup-path','data-sm-float','data-sm-grid','data-sm-tabs'];
   document.querySelectorAll(attrs.map(a=>'['+a+']').join(',')).forEach(e=>{
     for(const a of attrs)e.removeAttribute(a);
   });
   html.removeAttribute('data-sm-view');
   style.remove();
   delete window[id];
 };
 window[id]=state;
 try {
   for(const e of path)e.setAttribute('data-sm-view-path','');
   pane.setAttribute('data-sm-view-pane','');
   list.setAttribute('data-sm-scroll','');
   html.setAttribute('data-sm-view','on');
   document.head.append(style);
   for(const type of edits)window.addEventListener(type,activity,true);
   for(const type of guarded)window.addEventListener(type,guard,{capture:true,passive:false});
   window.addEventListener('resize',positionPopup);
   positionPopup();
   obs.observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['class','hidden','aria-hidden','style']});
   // A hidden WebView can suspend the site's drawer animation. Recalculate
   // layout before it is revealed, keeping the actual chat node and images.
   const bounds=pane.getBoundingClientRect();
   if(Math.abs(bounds.left)>2||Math.abs(bounds.top)>2||Math.abs(bounds.width-innerWidth*widthPercent/100)>3||
       Math.abs(bounds.height-innerHeight)>3||list.getBoundingClientRect().height<50){
     state.release();return 'pending';
   }
   list.scrollTop=getComputedStyle(list).flexDirection==='column-reverse'?0:list.scrollHeight;
   return check();
 } catch(e){state.release();return 'pending';}
}""".replace('__GROUP_MATCH__',MATCH).replace('__VIDEO_HOOK__',VIDEO_HOOK)

STATE = """() => window[Symbol.for('sparkmate.liveChat')]?.check() || 'changed'"""
CAN_YIELD = """() => window[Symbol.for('sparkmate.liveChat')]?.canYield() === true &&
  (""" + SCRIPT + """)('composerBusy') === false"""
RELEASE = """() => {
  window[Symbol.for('sparkmate.liveChat')]?.release();
  return !document.querySelector('[data-sm-view],[data-sm-view-pane],[data-sm-view-style]');
}"""


class NativeSession:
    """All three methods are used only while holding the single WebView gate."""
    def __init__(self):
        self.applied=False

    def release(self,dy):
        if not self.applied:return
        try:
            if dy.evaluate(RELEASE) is not True:raise RuntimeError()
        except Exception as exc:
            raise BeforeSendError('未能退出抖音会话，请重启助手后再试') from exc
        self.applied=False

    def open(self,dy,name):
        self.release(dy)
        dy.open_conversation(name)
        deadline=time.monotonic()+4.0
        self.applied=True
        try:
            while True:
                value=dy.evaluate(MOUNT,name,100/CHAT_SCALE)
                if value=='ready':return value
                if value=='expired':raise RuntimeError('登录已过期，请重新登录抖音')
                if value!='pending':raise RuntimeError('未能确认唯一的目标会话，请重新查看')
                if time.monotonic()>=deadline:raise RuntimeError('暂未加载出抖音原始消息界面，请稍后重试')
                time.sleep(.18)
        except Exception:
            self.release(dy)
            raise

    def health(self,dy):
        return dy.evaluate(STATE) if self.applied else 'changed'

    def can_yield(self,dy):
        return self.applied and dy.evaluate(CAN_YIELD) is True
