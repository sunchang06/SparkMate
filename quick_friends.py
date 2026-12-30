"""Bounded, read-only change check for the compact desktop IM directory.

Only an indication to run read_friends: a virtual spacer is never authoritative
and no results from this check replace the actual roster.
"""
from collections import Counter
import time

from friends import DIRECTORY, interrupted


_CHECK = r"""(op,start=0) => {
 const key=Symbol.for('sparkmate.quickChooser');
 const visible=e=>!!e?.getClientRects().length && getComputedStyle(e).visibility!=='hidden' &&
   !e.closest('[hidden],[aria-hidden=true],.semi-modal-content-animate-hide,.StackLayoutStackLayoutV2stackLayerLeaving');
 const shown=(s,root=document)=>Array.from(root.querySelectorAll(s)).filter(visible);
 const chooser='.GroupMangerCreateGroupModalbox';
 const click=e=>e.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
 const editing=dlg=>Array.from(dlg.querySelectorAll('input:not([type=checkbox]),textarea')).some(e=>e.value) ||
   !!dlg.querySelector('input:checked,[aria-checked=true],.componentsUserItemicon_check');
 if(op==='open'){
   const icons=shown('.imContainer .LeftPanelHeaderheader > .GroupMangerCreateGroupcreate > svg.GroupMangerCreateGroupicon');
   if(icons.length!==1 || !shown('.conversationConversationListwrapper',icons[0].closest('.imContainer')).length ||
       shown(chooser+',.componentsemojiemojiPanel,.StackLayoutStackChatHeadertitle,[data-sm-view-pane],'+
       '.imContainer [contenteditable=true],.imContainer textarea,.imContainer input:focus,'+
       '[data-e2e=login-button],.douyin_login_new_class,[class*=login-modal i],[class*=captcha i]').length ||
       document.querySelector('[data-sm-view=on]'))return false;
   window[key]={modal:null};
   click(icons[0]);
   return true;
 }
 const job=window[key];
 if(!job)return {stop:true};
 const boxes=shown(chooser);
 if(!boxes.length)return {pending:true};
 if(boxes.length!==1 || (job.modal && job.modal!==boxes[0]) || editing(boxes[0])){
   delete window[key];return {stop:true};
 }
 const modal=job.modal=boxes[0];
 if(op==='close'){
   delete window[key];
   const close=shown('.componentsHeaderclose',modal);
   if(close.length!==1)return {stop:true};
   modal.setAttribute('data-sparkmate-closing','');
   click(close[0].querySelector('svg')||close[0]);
   return {closed:true};
 }
 const list=modal.querySelector('.componentsUserListlist');
 if(!visible(list)||shown('[aria-busy=true],[role=progressbar],.semi-spin-wrapper',modal).length)return {pending:true};
 // Only a local fingerprint is returned. Rotating CDN domains and signatures
 // do not change the asset. This code never creates images or fetches a URL.
 const avatar=row=>{
   const img=row.querySelector('.commonIMAvataravatarContainer img,[class*=avatar i] img,img[class*=avatar i]');
   const src=img?.currentSrc||img?.getAttribute('src')||'';
   if(!src||src.length>131072)return '';
   let token='';
   if(/^data:image\/(png|jpeg|webp);base64,/i.test(src))token=src;
   else{
     try{const url=new URL(src);if(url.protocol==='https:')token=url.pathname.split('~')[0]}catch{}
   }
   if(!token||/(?:^|\/)(?:blank|default|loading|placeholder|transparent)(?:\.|$)/i.test(token))return '';
   let hash=2166136261;
   for(let i=0;i<token.length;i++)hash=Math.imul(hash^token.charCodeAt(i),16777619);
   return (hash>>>0).toString(36);
 };
 const move=y=>{list.scrollTop=y;list.dispatchEvent(new Event('scroll'))};
 const rows=shown('[data-index]',list).filter(e=>e.querySelector('.componentsUserItemtitle'));
 if(!rows.length)return /暂无好友|暂无朋友|没有可邀请的好友/.test(modal.innerText)?{empty:true}:{pending:true};
 const data=rows.map(e=>[e.dataset.index,e.querySelector('.componentsUserItemtitle').innerText.trim(),avatar(e)]);
 const height=rows[0].offsetHeight, count=list.firstElementChild?.offsetHeight/height;
 const total=Number.isInteger(count)&&count>0&&rows.every(e=>e.offsetHeight===height&&Number(e.dataset.index)<count)?count:null;
 if(!job.started){
   job.started=true;
   const first=total&&start<total?start*height:0;
   if(list.scrollTop!==first){move(first);return {pending:true}}
 }
 const end=list.scrollTop+list.clientHeight>=list.scrollHeight-1;
 if(!end)move(list.scrollTop+Math.max(1,Math.floor(list.clientHeight*.8)));
 return {data,total,end};
}"""


def _close(dy, claimed):
    # Cancellation may race the asynchronous appearance of our own chooser.
    # Never close a chooser that has acquired a search value or a selection.
    for _ in range(1 if claimed else 8):
        state=dy.evaluate(_CHECK,'close')
        if state.get('closed'):
            for _ in range(4):
                if dy.evaluate(DIRECTORY,'closed','picker',False,''):break
                time.sleep(.04)
        if not state.get('pending'):return
        time.sleep(.055)


def check(dy,friends,cancel=None,epoch=0):
    """True requests reconciliation, False includes busy or inconclusive scans."""
    if cancel and cancel():return False
    opened=claimed=False
    try:
        opened=dy.evaluate(_CHECK,'open') is True
        if not opened:return False
        bound=time.monotonic()+1.5
        known=Counter(friends)
        last=getattr(dy.host,'_quick_roster',None)
        prior=last[1] if isinstance(last,tuple) and last[0]==epoch else {}
        bookmark=getattr(dy.host,'_quick_position',None)
        start=bookmark[2] if isinstance(bookmark,tuple) and bookmark[:2]==(epoch,len(friends)) else 0
        stamps={}
        names={}
        bottom=None
        end=False
        for _ in range(38):
            if cancel and cancel():return False
            if time.monotonic()>=bound:break
            page=dy.evaluate(_CHECK,'read',start)
            if page.get('stop') or (cancel and cancel()):return False
            if not page.get('pending'):
                claimed=True
                if page.get('empty'):return bool(known)
                total=page.get('total')
                if total is not None and total>len(friends):return True
                for index,name,stamp in page['data']:
                    if not index.isdecimal() or len(index)>8 or not name or len(name)>200:continue
                    names[index]=name
                    if stamp and known[name]==1:stamps[name]=stamp
                if Counter(names.values())-known:return True
                if page.get('end'):
                    end=True
                    if start>0:break
                    # The spacer can initially represent a partial page. Only
                    # ask for a full check after observing a stable lower count.
                    if total is not None and len(names)==total and total<len(friends):
                        if not bottom or bottom[0]!=total:bottom=(total,time.monotonic())
                        if time.monotonic()-bottom[1]>=.18:return True
                    elif total is None or len(names)==total:break
            if interrupted(.045,cancel):return False
        if cancel and cancel():return False
        # Continue from the next virtual row on large rosters. Without a
        # bookmark, the same 1.5-second budget would always miss the tail.
        offset=max(map(int,names),default=-1)+1
        dy.host._quick_position=(epoch,len(friends),offset if not end and offset<len(friends) else 0)
        changed=any(n in prior and prior[n]!=v for n,v in stamps.items())
        dy.host._quick_roster=(epoch,{**{n:v for n,v in prior.items() if known[n]==1},**stamps})
        return changed
    except (RuntimeError,TypeError,AttributeError,KeyError,ValueError):
        return False
    finally:
        if opened:
            try:_close(dy,claimed)
            except (RuntimeError,AttributeError):pass
