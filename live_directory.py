"""Passive observations of Douyin's mounted lists. Only a full scan can remove a name."""

from base64 import b64encode
from collections import Counter
from dataclasses import dataclass
import re

from contact_cache import _public_fields, _thumbnail
from friends import Friends
from streak_status import BADGE_PROGRESS, prefer_streak


# This expression can be evaluated together with the other WebView health probes.
# No clicks, network requests, editor access or changes to scroll positions.
# A preview mutation invalidates the old subtitle without reading its contents.
SAMPLE = r"""(generation=0)=>{
 const hidden='[hidden],[inert],[aria-hidden=true],.semi-modal-content-animate-hide,'+
   '.StackLayoutStackLayoutV2stackLayerLeaving,[data-message-server-id],[data-sm-view-pane],'+
   '[contenteditable=true],[role=log],[class*=message-item i],[class*=messageList i],article,nav,video';
 const visible=e=>e&&e.getClientRects().length&&!e.closest(hidden)&&getComputedStyle(e).visibility==='visible';
 const q=(s,root=document)=>Array.from(root.querySelectorAll(s)).filter(visible);
 const key=Symbol.for('sparkmate.directoryWatcher');
 let state=window[key];
 if(!state||state.generation!==generation){
   state?.observer.disconnect();
   state=window[key]={generation,roots:[],photos:new WeakMap(),touched:new WeakSet()};
   state.observer=new MutationObserver(records=>{
     state.dirty=true;
     for(const m of records){
       const node=m.target.nodeType===1?m.target:m.target.parentElement;
       if(node?.closest(preview)){
         const row=node.closest(rowSelector);
         if(row)state.touched.add(row);
       }
     }
   });
 }
 const preview='.conversationConversationItempreview,.conversationConversationItemmessage,'+
   '[data-e2e=message-preview],[data-e2e=conversation-preview],[class*=lastMessage i],'+
   '[class*=messagePreview i],[class*=lastMsg i],.preview';
 const rowSelector='.conversationConversationItemwrapper,[class*=conversation-item i],'+
   '[class*=session-item i],[data-e2e=conversation-item],[data-e2e=session-item],li,[role=listitem],.item';
 const roots=s=>q(s).filter(e=>!e.parentElement?.closest(s)&&!e.matches('a,button,[role=tab]')&&
   !e.closest('[class*=recommend i],[aria-label*=推荐],[class*=feed i]'));
 const lists=roots('.conversationConversationListwrapper,[class*=conversation-list i],'+
   '[class*=conversationList i],[class*=session-list i],[class*=sessionList i],'+
   '[data-e2e=conversation-list],[data-e2e=session-list],[aria-label=私信列表],'+
   '[class*=chat-list i],[class*=chatList i]');
 const dirs=roots('.GroupMangerCreateGroupModalbox .componentsUserListlist,[class*=friend-list i],'+
   '[class*=friendList i],[class*=contact-list i],[class*=contactList i],'+
   '[data-e2e=friend-list],[data-e2e=contact-list],[aria-label=好友列表],[aria-label=我的好友]');
 const controls=q('[role=tab],[data-e2e=im-contacts],[data-e2e=im-contact-entry],'+
   '.imContainer button,[role=dialog] button').filter(e=>{
   if(e.closest(rowSelector+','+preview+',[class*=recommend i],[class*=feed i]'))return false;
   if(e.closest('.imContainer,[class*=im-panel i],[data-e2e^=im-]'))return true;
   const owner=e.closest('[role=dialog]')||e.closest('[role=tablist]')?.parentElement;
   return owner&&owner!==document.body&&[...dirs,...lists].some(r=>owner.contains(r));
 });
 const counts=new Set();
 for(const el of controls){
   const match=/^(?:我的好友|全部好友|好友列表|互相关注|互关好友|好友|我的朋友|全部朋友|朋友列表)\s*[（(]?\s*([\d,]+)\s*(?:人|位)?\s*[)）]?$/.exec(el.innerText.trim());
   if(match)counts.add(Number(match[1].replace(/,/g,'')));
 }
 const watched=[...lists,...dirs];
 if(watched.length!==state.roots.length||watched.some((r,i)=>state.roots[i]!==r)){
   state.observer.disconnect();
   state.roots=watched;state.signature='';state.dirty=true;
   for(const r of watched)state.observer.observe(r,{subtree:true,childList:true,characterData:true,
     attributes:true,attributeFilter:['class','src','aria-label','title','alt','hidden','aria-hidden','aria-busy','data-index','aria-posinset']});
 }
 const offset=watched.map(r=>r.scrollTop).join(',');
 const marker=[...counts].join(',')+'|'+offset;
 if(!state.dirty&&!state.pending&&marker===state.marker)return {};
 state.dirty=false;state.pending=false;state.marker=marker;
 const clean=e=>(e.innerText||'').replace(/[\u200b\ufeff]/g,'').trim().split(/\n/)[0].trim();
 const busy=r=>r.closest('[aria-busy=true]')||q('[aria-busy=true],[role=progressbar],[class*=loading i]',r).length;
 const photo=(row,name,fields)=>{
   const images=q('[class*=avatar i] img,img[class*=avatar i],[data-e2e=avatar] img,img.commonConversationIconnoDrag',row)
     .filter(e=>!e.closest(preview+',[class*=streak i],[data-e2e*=streak i]'));
   if(images.length!==1)return '';
   const img=images[0],src=img.currentSrc||img.src;
   if(img.matches('img.commonConversationIconnoDrag'))fields.group=true;
   const fallback=()=>{
     if(fields.group&&src?.startsWith('https://')&&src.length<=8192)fields._groupAvatar=src;
     return '';
   };
   if(!img.complete){state.pending=true;return fallback()}
   const memo=state.photos.get(img);
   if(memo&&memo.src===src&&memo.name===name)return memo.value||fallback();
   const item={src,name,value:''};state.photos.set(img,item);
   const w=img.naturalWidth,h=img.naturalHeight,s=Math.min(w,h);
   if(s<2)return fallback();
   try{
     const c=document.createElement('canvas');c.width=c.height=36;
     const g=c.getContext('2d');g.imageSmoothingQuality='high';
     g.beginPath();g.arc(18,18,18,0,Math.PI*2);g.clip();
     g.drawImage(img,(w-s)/2,(h-s)/2,s,s,0,0,36,36);
     return item.value=c.toDataURL('image/png').split(',')[1];
   }catch{return fallback()}
 };
 const data={};
 if(dirs.length===1&&!busy(dirs[0])){
   const dir=dirs[0],picker=dir.closest('.GroupMangerCreateGroupModalbox');
   const filtered=picker&&Array.from(picker.querySelectorAll('input:not([type=checkbox])')).some(e=>e.value);
   if(!filtered){
     const nodes=q('.componentsUserItemtitle,[class*=nickname i],[class*=userName i],'+
       '[data-e2e=friend-name],[class*=user-name i]',dir)
       .filter(e=>!e.closest('[class*=recommend i],[aria-label*=推荐],[aria-label*=群聊]'));
     data.friends=nodes.slice(0,200).map(clean).filter(name=>name&&name.length<=100);
     if(picker&&nodes.length){
       const rows=nodes.map(e=>e.closest('[data-index]'));
       const h=rows[0]?.offsetHeight,total=dir.firstElementChild?.offsetHeight/h;
       if(Number.isInteger(total)&&total>=rows.length&&rows.every(r=>r&&r.offsetHeight===h&&
          /^\d+$/.test(r.dataset.index)&&+r.dataset.index<total))counts.add(total);
     }
   }
 }
 if(counts.size===1)data.total=[...counts][0];
 if(lists.length===1&&!busy(lists[0])){
   const list=lists[0],rows=q(rowSelector,list).filter(e=>!e.parentElement?.closest(rowSelector)||!list.contains(e.parentElement.closest(rowSelector)));
   const painted=[];
   for(const r of rows.slice(0,200)){
     const text=s=>q(s,r).filter(e=>!e.closest(preview+',button')).map(clean).filter(Boolean);
     const titles=text('.conversationConversationItemtitle,[class*=nickname i],[class*=userName i],'+
       '[class*=user-name i],[class*=conversationName i],[class*=sessionName i],'+
       '[data-e2e=conversation-title],[data-e2e=session-title]');
     if(titles.length!==1||titles[0].length>100)continue;
     const name=titles[0];
     const first=s=>{const a=text(s);return a.length===1&&a[0].length<=32?a[0]:''};
     const marks=q('[class*=streak i],[data-e2e*=streak i],[aria-label*=重燃],[title*=重燃]',r)
       .filter(e=>!e.closest(preview+',button,[data-message-server-id]'));
     const streak=(__BADGE_PROGRESS__)(marks)||first('.commonStreaknormalText,.commonStreakstreakText,[class*=streakText i],'+
       '[class*=streakCount i],[data-e2e=streak],[data-e2e=streak-count]');
     const time=first('time,.conversationConversationItemtime,[data-e2e=conversation-time],'+
       '[class*=conversationTime i],[class*=sessionTime i],[class*=timestamp i],.time');
     const unread=q('[class*=unread i],[data-e2e=unread-count],[aria-label*=未读]',r)
       .some(e=>!e.closest(preview)&&!/^0$/.test(e.innerText.trim())&&!e.matches('[aria-label^="0条未读"]'));
     const idx=r.closest('[data-index],[aria-posinset]');
     const index=idx?.dataset.index??(idx?.hasAttribute('aria-posinset')?+idx.getAttribute('aria-posinset')-1:null);
     const fields={name,time,streak,unread,index,y:r.getBoundingClientRect().top,row:r};
     fields.avatar=photo(r,name,fields);
     painted.push(fields);
   }
   if(painted.length){
     painted.sort((a,b)=>a.y-b.y);
     const first=painted[0].row;
     let top=true,complete=true;
     for(let n=first;n&&list.contains(n);n=n.parentElement){
       if(n.scrollTop>1)top=false;
       if(n.scrollHeight>n.clientHeight+1&&/auto|scroll|overlay/.test(getComputedStyle(n).overflowY))complete=false;
     }
     data.top=top&&painted.length===rows.length&&painted.every((x,i)=>x.index===null||+x.index===i);
     data.complete=data.top&&complete;
     data.recent=painted.map(({row,index,y,...fields})=>{
       if(state.touched.has(row)){fields.touched=true;state.touched.delete(row)}
       return fields;
     });
   }
 }
 const signature=JSON.stringify(data);
 if(signature===state.signature&&!data.recent?.some(r=>r.touched))return {};
 state.signature=signature;
 return data;
}""".replace('__BADGE_PROGRESS__',BADGE_PROGRESS)


@dataclass
class Delta:
    friends: list
    recent: list
    details: dict
    changed: bool = False
    refresh_friends: bool = False
    refresh_recent: bool = False


def _valid(name):
    return (isinstance(name, str) and 0 < len(name) <= 100 and name.strip() == name
            and not re.search(r'[\x00-\x1f\ud800-\udfff]', name))


def merge(sample, friends, recent, details):
    """Merge unambiguous observations, keeping offscreen contacts and full-scan timestamps."""
    delta = Delta(friends, recent, details)
    if not isinstance(sample, dict) or not sample:
        return delta
    roster = Counter(friends)
    total = sample.get('total')
    delta.refresh_friends = type(total) is int and 0 <= total <= 100000 and total != len(friends)
    seen = sample.get('friends')
    if isinstance(seen, list) and len(seen) <= 200:
        delta.refresh_friends |= bool(Counter(n for n in seen if _valid(n)) - roster)
    rows = sample.get('recent')
    if not isinstance(rows, list) or not 0 < len(rows) <= 200:
        return delta
    if any(not isinstance(r, dict) or not _valid(r.get('name')) for r in rows):
        return delta
    names = [r['name'] for r in rows]
    observed, known = Counter(names), Counter(recent)
    # A partial window can confirm item changes, never absence. Request a scan
    # if the first visible block changed or a previously unseen name appears.
    top = sample.get('top') is True
    complete = top and sample.get('complete') is True
    delta.refresh_recent = bool(observed - known or (complete and known - observed)
                                or (top and known - observed and names != list(recent[:len(names)])))
    if top and not known - observed:
        delta.recent = names
    elif observed - known:
        # Keep the previous order until the first block can be confirmed.
        delta.recent = list(recent) + list((observed - known).elements())
    changed = {}
    ambiguous = {name for name in observed if max(observed[name], known[name], roster[name]) > 1}
    photos = {}
    for row in rows:
        name = row['name']
        if name in ambiguous:
            continue
        old = details.get(name, {})
        fields = {**old, **_public_fields(row)}
        if 'streak' in fields:
            fields['streak']=prefer_streak(old.get('streak'),fields['streak'])
        if row.get('group') is True:
            fields['group'] = True
        if type(row.get('unread')) is bool and (row['unread'] or 'unread' in old):
            fields['unread'] = row['unread']
        if row.get('touched') or fields.get('time') != old.get('time') or fields.get('unread'):
            fields.pop('preview', None)
        png = _thumbnail(row.get('avatar'))
        if png:
            fields['avatar'] = b64encode(png).decode('ascii')
            if name in roster and fields['avatar'] != getattr(friends, 'avatars', {}).get(name):
                photos[name] = fields['avatar']
        if fields != old:
            changed[name] = fields
    if changed or ambiguous.intersection(details):
        delta.details = {**details, **changed}
        for name in ambiguous:
            delta.details.pop(name, None)
    previous = getattr(friends, 'avatars', {})
    if photos or ambiguous.intersection(previous):
        delta.friends = Friends(friends, getattr(friends, 'total', None), getattr(friends, 'reason', ''),
                                {**previous, **photos})
        for name in ambiguous:
            delta.friends.avatars.pop(name, None)
    delta.changed = delta.details is not details or delta.friends is not friends or delta.recent != recent
    return delta
