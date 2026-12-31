"""Coalesce changes from the platform view. No worker calls the shell or SQLite."""
from dataclasses import dataclass
import re

from accounts import PROBE
from live_directory import SAMPLE
from group_title import MATCH
from conversations import resolve_group_avatars


@dataclass
class Timers:
    pulse: float = 0
    inbox: float = 0
    roster: float = 0
    picker: float = 0
    streak: float = 0
    last_roster: float = 0
    last_scan: float = 0
    back_after: float = 0
    return_name: str = ''
    inbox_misses: int = 0
    reload_after: float = 0
    picker_visible: bool = False
    friends_dirty: bool = False
    recent_dirty: bool = False


# Narrow observers only on the verified message list and native sticker panel.
# The host polls dirty bits on the existing WebView gate, never installs a
# web-to-native message bridge on the signed-in page. No editor is observed.
PULSE = (r"""(epoch,peer)=>{
 const visible=e=>e?.isConnected && e.getClientRects().length &&
    !e.closest('[hidden],[aria-hidden=true],[inert],.semi-modal-content-animate-hide') &&
    getComputedStyle(e).visibility==='visible';
 const key=Symbol.for('sparkmate.deltaWatch');
 let w=window[key];
 if(!w || w.epoch!==epoch || w.peer!==peer){
   w?.stop();
   w=window[key]={epoch,peer,slots:{},stop(){
     for(const entry of Object.values(this.slots))entry?.stop();
     this.slots={};
   }};
 }
 if([...document.querySelectorAll('[data-e2e=login-button],.douyin_login_new_class,[class*=login-modal i]')].some(visible)){
   w.stop();return {login:true};
 }
 const sample={};
 const mounted=!!peer&&document.documentElement.dataset.smView==='on'&&
   window[Symbol.for('sparkmate.liveChat')]?.status==='ready';
 const hook=(kind,el,attrs)=>{
   let s=w.slots[kind];
   if(s&&s.el!==el){s.stop();delete w.slots[kind];s=null}
   if(!el)return false;
   if(!s){
     const dirty=()=>s.dirty=true;
     const sub=new MutationObserver(dirty);
     s=w.slots[kind]={el,dirty:true,stop(){
       sub.disconnect();el.removeEventListener('load',dirty,true);
       el.removeEventListener('scroll',dirty,true);
     }};
     sub.observe(el,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:attrs});
     el.addEventListener('load',dirty,true);
     if(kind==='panel')el.addEventListener('scroll',dirty,true);
   }
   const changed=s.dirty;s.dirty=false;return changed;
 };
 const list=mounted?document.querySelector('[data-sm-view-pane] [data-sm-scroll]'):null;
 const panel=mounted?[...document.querySelectorAll('.componentsemojiemojiPanel')].find(visible):null;
 const base=['class','hidden','aria-hidden','src','srcset','data-state','aria-busy'];
 const title=mounted?document.querySelector('[data-sm-view-pane] .StackLayoutStackChatHeadertitle,'+
   '[data-sm-view-pane] [data-e2e=chat-title]'):null;
 const header=title?.closest('.StackLayoutStackChatHeadertitleContainer,.StackLayoutStackChatHeaderuser,'+
   '.StackLayoutStackTitleBartitleBar,[data-e2e=chat-header]')||title?.parentElement;
 sample.streak=hook('streak',header&&!header.contains(list)&&!header.querySelector('[contenteditable=true],textarea')?
    header:null,base.concat(['title','aria-label','alt']));
 sample.messages=hook('messages',list,base.concat(['data-message-server-id','data-send-status',
   'data-message-status','data-recalled','data-deleted','data-from-me','alt']));
 sample.stickers=hook('panel',panel,base.concat(['aria-label','aria-selected','aria-disabled',
   'disabled','data-total','data-available','data-sticker-id','data-emoji-id','data-group',
   'data-src','data-original','data-gif-src','data-animated-src','data-active','aria-pressed']));
 if(list&&sample.messages){
   // A virtual row disappearing is NOT a deletion. Only a server-id row with
   // an explicit platform marker can invalidate an already cached message.
   const headers=[...document.querySelectorAll('[data-sm-view-pane] .StackLayoutStackChatHeadertitle,'+
      '[data-sm-view-pane] [data-e2e=chat-title],[data-sm-view-pane] .chat-header,[data-sm-view-pane] .chatHeader')].filter(visible);
   if(headers.length===1&&(__GROUP_MATCH__)(headers[0],peer)){
     const nodes=[...list.querySelectorAll('[data-message-server-id]')];
     const ids=nodes.map(n=>n.dataset.messageServerId);
     sample.removed=nodes.filter(n=>visible(n)&&!n.parentElement.closest('[data-message-server-id]')&&
         n.matches('[data-recalled=true],[data-deleted=true],[data-message-status=recalled],[data-message-status=deleted]'))
        .map(n=>n.dataset.messageServerId).filter(id=>/^[1-9]\d{0,23}$/.test(id)&&ids.indexOf(id)===ids.lastIndexOf(id)).slice(0,200);
   }
 }
 sample.sidebar=[...document.querySelectorAll('.conversationConversationListwrapper,[data-e2e=conversation-list],'+
   '[aria-label=私信列表],.conversation-list,[class*=conversationList i],[class*=sessionList i]')].some(visible);
 sample.idle=!peer&&![...document.querySelectorAll('[data-sm-view-pane],.StackLayoutpagespageRoot,'+
   '.imContainer textarea,.imContainer [contenteditable=true],textarea:focus,[contenteditable=true]:focus,'+
   '[role=dialog],input:focus,.componentsemojiemojiPanel,[class*=captcha i]')].some(visible);
 try{sample.directory=(""" + SAMPLE + r""")(epoch)}catch{sample.directory={}}
 return sample;
}""").replace('__GROUP_MATCH__',MATCH)


SAFE_PICKER = """()=>![...document.querySelectorAll(
    '[data-sm-view-pane],.componentsemojiemojiPanel,[class*=captcha i],.GroupMangerCreateGroupModalbox'
    )].some(el=>el.getClientRects().length&&!el.closest('[hidden],[aria-hidden=true]')&&
      getComputedStyle(el).visibility!=='hidden')"""

GROUP_ICON = """name=>{
 const proof=window[Symbol.for('sparkmate.selectedGroup')];
 if(proof?.name!==name||!proof.title?.isConnected||!proof.icon)return '';
 const src=proof.icon;
 delete proof.icon;
 return src.length<=8192?src:'';
}"""

# A released compact chat can still cover its sidebar. Return only from the
# previous, positively verified conversation when its editor is empty.
RETURN_TO_LIST = r"""name=>{
 const shown=e=>e.getClientRects().length&&!e.closest('[hidden],[aria-hidden=true],.StackLayoutStackLayoutV2stackLayerLeaving');
 const titles=[...document.querySelectorAll('.StackLayoutStackChatHeadertitle')].filter(shown);
 if(titles.length!==1||!(__GROUP_MATCH__)(titles[0],name))return false;
 const pane=titles[0].closest('.StackLayoutpagespageRoot');
 if(!pane||document.querySelector('[data-sm-view-pane]')||
    [...document.querySelectorAll('.componentsemojiemojiPanel,[role=dialog],.GroupMangerCreateGroupModalbox')].some(shown))return false;
 const back=[...pane.querySelectorAll('.StackLayoutStackTitleBarbackBtn')].filter(shown);
 if(back.length!==1||back[0].closest('[data-message-server-id],[contenteditable=true],.messageMsgInputinputRow'))return false;
 if((__SCRIPT__)('composerBusy')!==false)return false;
 back[0].dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
 return true;
}""".replace('__GROUP_MATCH__',MATCH)


def back_to_list(dy,name):
    from embedded import SCRIPT
    return dy.evaluate(RETURN_TO_LIST.replace('__SCRIPT__',SCRIPT),name)


def sample(dy,epoch,peer=''):
    result=dy.evaluate(PULSE,epoch,peer)
    if not isinstance(result,dict):return {}
    resolve_group_avatars(dy,(result.get('directory') or {}).get('recent') or [])
    result['removed']=[i for i in (result.get('removed') or [])[:200]
                       if isinstance(i,str) and re.fullmatch(r'[1-9][0-9]{0,23}',i)]
    return result


def ensure_sidebar(dy):
    """Only the normal inbox entry, never a conversation or a fallback reload."""
    return dy.evaluate(PROBE,True)


# An IM drawer, contact picker or editor can all satisfy the general login
# probe. They are not by themselves proof that any conversation rows loaded.
INBOX_STATE = r"""act=>{
 const visible=e=>!!e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'&&
   !e.closest('[hidden],[inert],[aria-hidden=true],.StackLayoutStackLayoutV2stackLayerLeaving');
 const all=(sel,root=document)=>[...root.querySelectorAll(sel)].filter(visible);
 if(document.readyState!=='complete'||!navigator.onLine||document.fullscreenElement||
    document.querySelector('[data-sm-view],[data-sm-view-pane]')||
    all('.douyin_login_new_class,[class*=login-modal i],[data-e2e=login-button],[class*=captcha i],'+
        '[role=dialog],.semi-modal,.GroupMangerCreateGroupModalbox,.componentsemojiemojiPanel,'+
        'input:focus,textarea:focus,[contenteditable=true]:focus').length)return 'protected';
 if(all('.StackLayoutpagespageRoot,.StackLayoutStackChatHeadertitle').length)return 'chat';
 if(all('.conversationConversationItemtitle,[data-e2e=conversation-title],.conversation-list .nickname').length)
    return 'ready';
 if(document.querySelector('.imContainer [contenteditable=true],.imContainer textarea,'+
     '[data-attachment-id],[data-reply-to],[data-quote-id],[data-upload-state=uploading]')||
    [...document.querySelectorAll('textarea,input:not([type=hidden]),[contenteditable=true]')].some(el=>
      (el.value??el.textContent??'').trim()||el.querySelector('img,video,audio,[data-mention]')))return 'protected';
 const tabs=all('.imContainer [role=tab],.imContainer [class*=tabItem i]').filter(el=>
   /^(会话|消息|最近聊天|最近会话)$/.test(el.innerText.trim())&&
   !el.closest('[data-message-server-id],.conversationConversationItemwrapper'));
 if(act&&tabs.length===1&&tabs[0].getAttribute('aria-selected')!=='true'){
   tabs[0].click();return 'opening';
 }
 return 'idle';
}"""


def recover_inbox(dy,name,cancel,*,reload=False):
    """Repair the unoccupied IM view without selecting anyone or submitting input."""
    if cancel() or getattr(dy.host,'chat_mode',False):return 'protected'
    state=dy.evaluate(INBOX_STATE,True)
    if cancel():return 'protected'
    if state=='chat':
        if not name or not back_to_list(dy,name):return 'protected'
        # A compact drawer in a hidden WebView may not finish its exit animation.
        from embedded import SCRIPT
        from friends import interrupted
        for _ in range(10):
            if interrupted(.09,cancel):return 'protected'
            if dy.evaluate(SCRIPT,'backDone',name) is True:break
        return 'opening'
    if state in ('ready','protected'):return state
    if reload and dy.evaluate(INBOX_STATE,False)=='idle' and not cancel():
        dy.host.request('home')
        dy.host._inbox_started=False
        dy.host._inbox_seen=False
        dy.host._startup_reload=True
        dy.host._recent_offsets={}
        return 'reloading'
    if state=='idle' and not cancel():ensure_sidebar(dy)
    return 'opening'
