"""Extract only a public Douyin work address from a video opened in a live chat."""
import re
from urllib.parse import parse_qs, urlsplit

SITES = frozenset(('douyin.com', 'www.douyin.com', 'm.douyin.com',
                   'iesdouyin.com', 'www.iesdouyin.com'))
WORK = re.compile(r'/(?:share/)?(video|note)/([1-9][0-9]{5,21})/?')


def video_url(raw):
    """Drop tracking parameters. Never treat a message's server ID as a work ID."""
    if not isinstance(raw, str) or not raw or len(raw) > 4096 or re.search(r'[\x00-\x20\\]', raw):
        return ''
    try:
        u = urlsplit(raw)
        if u.scheme != 'https':
            return ''
        if u.netloc == 'v.douyin.com' and re.fullmatch(r'/[a-zA-Z0-9_-]{4,50}/?', u.path):
            return 'https://v.douyin.com/' + u.path.strip('/') + '/'
        if u.netloc not in SITES:
            return ''
        match = WORK.fullmatch(u.path)
        if match:
            return 'https://www.douyin.com/' + match[1] + '/' + match[2]
        args = parse_qs(u.query, max_num_fields=80)
        for key in ('modal_id', 'aweme_id'):
            values = args.get(key, [])
            if len(values) == 1 and re.fullmatch('[1-9][0-9]{5,21}', values[0]):
                return 'https://www.douyin.com/video/' + values[0]
    except (ValueError, UnicodeError):
        pass
    return ''


# Runs only within MOUNT's verified pane. No chat text, author, identifier
# of the sender, private API response or media bytes cross into the player.
VIDEO_HOOK = r"""
 const workURL=raw=>{
   if(typeof raw!=='string'||!raw||raw.length>4096||/[\x00-\x20\\]/.test(raw))return '';
   try{
     const url=new URL(raw,location.protocol==='https:'?location.href:'https://www.douyin.com/');
     if(url.protocol!=='https:'||url.username||url.password||url.port)return '';
     if(url.hostname==='v.douyin.com'&&/^\/[\w-]{4,50}\/?$/.test(url.pathname))
       return url.origin+url.pathname;
     if(!/^(?:(?:www|m)\.)?(?:douyin|iesdouyin)\.com$/.test(url.hostname))return '';
     const route=url.pathname.match(/^\/(?:share\/)?(video|note)\/([1-9]\d{5,21})\/?$/);
     if(route)return 'https://www.douyin.com/'+route[1]+'/'+route[2];
     for(const key of ['modal_id','aweme_id']){
       const ids=url.searchParams.getAll(key);
       if(ids.length===1&&/^[1-9]\d{5,21}$/.test(ids[0]))return 'https://www.douyin.com/video/'+ids[0];
     }
   }catch{}
   return '';
 };
 // Both IM renderers currently expose a play icon but no anchor. Read only
 // the clicked component's own work ID. Never use a neighbouring message,
 // message-server-id, sender, share ID or a rounded JS number.
 const nativeCard='.MessageItemShareAwemecontainer,.BulletBulletVideocontainer';
 const nativeURL=card=>{
   try{
     const key=Object.keys(card).find(k=>k.startsWith('__reactFiber$'));
     const row=card.closest('[data-message-server-id]');
     if(!key||!row||!list.contains(row))return '';
     let f=card[key];
     for(let depth=0;f&&depth<10;depth++,f=f.return){
       if(f.stateNode===row)break;
       const raw=f.memoizedProps?.message?.content;
       if(!raw)continue;
       const value=typeof raw==='string'?JSON.parse(raw):raw;
       const id=value?.itemId??value?.item_id;
       if(typeof id!=='string'||!/^[1-9]\d{5,21}$/.test(id))return '';
       return 'https://www.douyin.com/'+([true,1,'1'].includes(value.is_slides)?'note':'video')+'/'+id;
     }
   }catch{}
   return '';
 };
 const cardURL=target=>{
   if(!list.contains(target)||target.closest('[contenteditable=true],input,textarea,[class*=avatar i],[class*=reaction i]'))return '';
   const native=target.closest(nativeCard);
   if(native&&native.querySelector('[class*=playIcon]')){
     const url=nativeURL(native);
     if(url)return url;
   }
   const attr='[data-aweme-id],[data-video-id],[data-item-id],[data-share-url],[data-video-url],a[href]';
   const urlFor=node=>{
     for(const s of ['href','data-share-url','data-video-url']){
       const url=workURL(node.getAttribute(s));
       if(url)return url;
     }
     for(const s of ['data-aweme-id','data-video-id','data-item-id']){
       if(s==='data-item-id'&&!node.matches('[class*=video i],[class*=aweme i],[data-e2e*=video i]'))continue;
       const id=node.getAttribute(s);
       if(id&&/^[1-9]\d{5,21}$/.test(id))return 'https://www.douyin.com/video/'+id;
     }
     return '';
   };
   const direct=target.closest(attr);
   if(direct&&list.contains(direct)){
     const url=urlFor(direct);
     if(url)return url;
   }
   const card=target.closest('[class*=aweme i],[class*=video i],[data-e2e*=video i],[data-e2e=msg-item-content],.MessageBoxContentactiveClickArea');
   if(!card||!list.contains(card)||target.closest('a,button:not([class*=play i])'))return '';
   const urls=new Set(Array.from(card.querySelectorAll(attr),urlFor).filter(Boolean));
   return urls.size===1?[...urls][0]:'';
 };
 const sendVideo=url=>{
   if(!url||state.status!=='ready'||!matches()||!live(pane)||!live(title))return false;
   try{
     window.chrome.webview.postMessage({sharedVideo:url});
     return true;
   }catch{return false}
 };
 let gestureUntil=0;
 const videoClick=ev=>{
   if(!['pointerdown','mousedown','click','auxclick','keydown'].includes(ev.type)||!list.contains(ev.target))return false;
   if(ev.type==='keydown'&&!['Enter',' '].includes(ev.key))return false;
   if(ev.type!=='keydown'&&ev.button>1)return false;
   gestureUntil=performance.now()+2000;
   const url=cardURL(ev.target);
   // A removed or unavailable work may have no item ID. Do not let its
   // native handler replace the conversation with an error or sign-in page.
   const card=ev.target.closest?.(nativeCard);
   if(!url&&(!card||!card.querySelector('[class*=playIcon]')||
      ev.target.closest('[class*=author i],[class*=avatar i]')))return false;
   if(ev.type==='click'||ev.type==='auxclick'||ev.type==='keydown'&&!ev.repeat){
     if(url)sendVideo(url);
     else try{window.chrome.webview.postMessage({sharedVideo:''})}catch{}
   }
   if(ev.cancelable)ev.preventDefault();
   ev.stopImmediatePropagation();
   return true;
 };
 // Some cards have no anchor and call a router from a delegated click.
 // Only redirect work routes during a recent interaction inside the message list.
 const restoreVideo=[];
 for(const [obj,key,pos] of [[window,'open',0],[history,'pushState',2],[history,'replaceState',2]]){
   const orig=obj[key];
   const own=Object.getOwnPropertyDescriptor(obj,key);
   const hook=function(...args){
     if(gestureUntil>performance.now()&&sendVideo(workURL(String(args[pos]||''))))
       return key==='open'?null:undefined;
     return Reflect.apply(orig,this,args);
   };
   try{
     obj[key]=hook;
     restoreVideo.push(()=>{
       if(obj[key]!==hook)return;
       if(own)Object.defineProperty(obj,key,own);else delete obj[key];
     });
   }catch{}
 }
"""
