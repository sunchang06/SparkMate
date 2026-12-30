"""Passive login indicators, plus private-message discovery on the first authenticated view."""
from friends import read_friends, Snapshot, DirectoryMissing, interrupted
PROBE=r"""(allowOpen)=>{
 const shown=e=>!!e.getClientRects().length&&getComputedStyle(e).visibility!='hidden';
 const visible=s=>[...document.querySelectorAll(s)].filter(shown);
 const has=s=>visible(s).length>0;
 if(document.readyState==='loading'||!navigator.onLine)return 'unknown';
 let candidates;
 const exact=t=>(candidates??=Array.from(document.querySelectorAll('button,a,span,div,[role=button]')))
    .filter(e=>e.children.length<4&&e.textContent.trim()===t&&shown(e)&&![...e.children].some(c=>c.textContent.trim()===t));
 if(has('[data-e2e="login-button"],[class*="login-modal" i],[class*="loginModal" i],[class*="login-panel" i]')||
    exact('扫码登录').length||exact('登录').some(x=>x.closest('button,[role=button],header,[class*=login i]'))||
    ['登录已过期','登录失效','请重新登录','登录已失效'].some(t=>exact(t).length))return 'out';
 const drawer=visible('[role=dialog],[class*=popover i],[class*=drawer i],[class*=im-panel i],[data-e2e*=im-panel i],[class*=popup i]').find(e=>/私信|最近聊天|搜索聊天|全部消息/.test(e.innerText||'')&&e.querySelectorAll('img').length>=2);
 const directory=has('[class*=friend-list i],[class*=friendList i],[class*=contact-list i],[class*=contactList i],[data-e2e*=friend-list i],[data-e2e*=contact-list i],[aria-label=好友列表]') ||
    visible('[role=tab],[role=dialog] button,[data-e2e=im-contact-entry]').some(e=>/^(通讯录|我的好友|好友列表|全部好友|互相关注|好友)(?:[（(\s\d,）)]*)$/.test(e.innerText.trim()));
 const panel=directory||!!drawer||has('[class*=conversation-list i],[class*=conversationList i],[class*=session-list i],[class*=sessionList i],[data-e2e*=conversation i],[class*=conversation-item i],[class*=chat-list i],[class*=chatList i],[data-e2e*=im-chat i],[aria-label=私信列表]')||
    visible('textarea,[contenteditable=true]').some(e=>e.closest('[class*=chat i],[class*=im-input i],[class*=message i]')||/发送消息|发消息/.test(e.placeholder||e.getAttribute('data-placeholder')||''));
 if(panel)return 'panel';
 const user=has('[data-e2e=user-avatar],[data-e2e=top-user-avatar],[data-e2e=nav-user],[class*=user-avatar i] a[href*="/user/self"],a[href*="/user/self"] img');
 const inner=visible('[data-e2e="im-entry"] [data-e2e="something-button"]')[0];
 const root=visible('[data-e2e="im-entry"],[data-e2e="top-message"],[data-e2e="top-im"],[aria-label="私信"],[title="私信"],[data-e2e="nav-im"]')[0];
 const allowed=e=>!e.closest('article,[contenteditable=true],[class*=message-item i],[class*=comment i]');
 const tab=exact('私信').filter(allowed).find(e=>e.closest('[role=tab],[role=menu],[role=dialog],[class*=popup i],[class*=popover i],[class*=drawer i]'));
 const bytext=exact('私信').filter(allowed);
 const bymessage=exact('消息').filter(e=>allowed(e)&&e.closest('nav,header,[class*=header i],[class*=sidebar i]'));
 const aim=tab||inner||root||(bytext.length===1?bytext[0]:null)||(bymessage.length===1?bymessage[0]:null);
 if(allowOpen&&aim){
    const button=aim.closest('button,[role=button],[role=tab],a,[data-e2e=something-button]')||aim;
    const target=button.querySelector('p,span')||button;
    const r=target.getBoundingClientRect();
    const opts={bubbles:true,view:window,clientX:r.x+r.width/2,clientY:r.y+r.height/2};
    for(const type of ['pointerover','mouseover','mouseenter','mousemove'])target.dispatchEvent(new MouseEvent(type,opts));
    target.click();
    return 'opening';
 }
 return user?'in':'unknown';
}"""

def enter_messages(dy,allow=True,cancel=None):
    if not allow:return dy.evaluate(PROBE,False)
    last='unknown'
    for attempt in range(3):
        if cancel and cancel():return last
        try:state=dy.evaluate(PROBE,True)
        except RuntimeError:
            if attempt==2:raise
            if interrupted(.55,cancel):return 'unknown'
            continue
        if state in ('out','panel'):return state
        last=state
        for i in range(9 if state=='opening' else 4):
            if cancel and cancel():return 'unknown'
            if interrupted(.18 if i==0 else .35,cancel):return 'unknown'
            try:observed=dy.evaluate(PROBE,False)
            except RuntimeError:continue
            if observed in ('out','panel'):return observed
            if observed=='in':last='in'
        if cancel and cancel():return 'unknown'
        if attempt==1 and not dy.host.mock and last!='in':
            # Only return to the official homepage when no draft is present.
            try:
                if dy.evaluate("()=>!document.querySelector('[contenteditable=true],textarea,input:focus,video:fullscreen')"):
                    dy.host.request('home')
                    if interrupted(1.6,cancel):return 'unknown'
            except RuntimeError:pass
    return 'in' if last=='in' else 'unknown'

STARTUP_READY=r"""()=>{
 const shown=s=>Array.from(document.querySelectorAll(s)).some(e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden');
 if(shown('[data-e2e=login-button],.douyin_login_new_class,[class*=login-modal i],.imContainer .conversationConversationListwrapper'))return true;
 return document.readyState==='complete'&&shown('[data-e2e=im-entry] [data-e2e=something-button],[data-e2e=top-im],[data-e2e=top-message],[aria-label=私信],[title=私信]');
}"""


def startup_ready(dy,cancel):
    """The account avatar can appear several seconds before the IM button is live."""
    if getattr(dy.host,'_inbox_started',False):return True
    dy.open(None)
    for _ in range(42):
        if cancel():return False
        try:
            if dy.evaluate(STARTUP_READY):break
        except RuntimeError:pass  # The initial about:blank is still navigating.
        if interrupted(.32,cancel):return False
    dy.host._inbox_started=True
    return True


def probe(dy,allow,deep=True,cancel=None,progress=None,*,refresh_friends=True):
    startup=allow and deep and cancel is not None and getattr(getattr(dy,'host',None),'mock',True) is False
    if startup and not startup_ready(dy,cancel):return 'unknown',None
    state=enter_messages(dy,allow,cancel)
    if startup and state=='in' and not cancel() and not getattr(dy.host,'_inbox_seen',False):
        # One recovery per startup, only before the first successful scan.
        # Do not reload a conversation, an editor or a verification page.
        if not getattr(dy.host,'_startup_reload',False) and dy.evaluate("""()=>document.readyState==='complete'&&
             !document.querySelector('.StackLayoutpagespageRoot,.imContainer .conversationConversationListwrapper,[contenteditable=true],textarea,input:focus,[role=dialog],[class*=captcha i],.douyin_login_new_class,video:fullscreen')""") and not cancel():
            dy.host._startup_reload=True
            dy.host._inbox_started=False
            dy.host.request('home')
            if interrupted(.6,cancel) or not startup_ready(dy,cancel):return 'in',None
            state=enter_messages(dy,True,cancel)
    if startup and state=='panel':dy.host._inbox_seen=True
    if state=='out':
        getattr(getattr(dy,'host',dy),'_recent_offsets',{}).clear()
    if state!='panel':return state,None
    if not deep:return 'in',None
    from conversations import scan
    # A complete sidebar is usable before the slower contact picker and
    # avatar downloads. Do not publish a partial list with unchecked duplicates.
    recent=None
    publish=getattr(dy,'publish_recent',None)
    if startup and callable(publish) and not getattr(dy.host,'_recent_offsets',{}):
        try:
            # Avoid an empty-list timeout if the drawer shell appears first.
            painted=dy.evaluate("""()=>Array.from(document.querySelectorAll(
                '.imContainer .conversationConversationItemtitle')).some(e=>
                e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden')""")
            early=scan(dy,cancel=cancel) if painted else None
            if cancel():return 'in',None
            if early:
                recent=early
                publish(early)
        except RuntimeError:
            pass  # The IM drawer may still be mounting. Retry after contacts.
    issue=''
    try:
        friends=read_friends(dy,cancel,progress) if refresh_friends else None
    except DirectoryMissing as exc:
        friends=None
        issue=str(exc)
    if cancel and cancel():return 'in',None
    recent_issue=''
    try:
        if recent is None:recent=scan(dy,cancel=cancel)
        if not recent and not getattr(recent,'confirmed_empty',False):
            recent_issue='最近会话尚未加载完成，将自动重试'
    except RuntimeError:
        recent=[]
        recent_issue='最近会话暂时无法读取，将自动重试'
    if cancel and cancel():return 'in',None
    return 'in',Snapshot(recent,friends,issue,recent_issue)

def login_label(state,previous):
    if state=='in':return '已登录'
    if state=='out':return '登录已失效，请重新登录' if previous else '未登录'
    return '状态待确认'

def batch_add(db,app,targets,hm,message,mode):
    from uuid import uuid4
    if app != '抖音':
        raise ValueError('仅支持添加抖音任务。')
    added=[]
    with db:
        for target in dict.fromkeys(targets):
            key=uuid4().hex
            if db.execute('insert or ignore into jobs values(?,?,?,?,?,?)',(key,app,target,hm,message,mode)).rowcount:
                added.append(key)
    return added
