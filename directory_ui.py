"""Extract only contact or conversation names from the embedded Douyin page."""

NAME_SCRIPT="""recent=>{
    const shown=e=>e.getClientRects().length>0&&getComputedStyle(e).visibility!='hidden';
    const box=Array.from(document.querySelectorAll('textarea,[contenteditable=true]')).find(shown);
    const scope=recent?'[class*=conversation i],[class*=session i],[data-e2e*=conversation i],[data-e2e*=session i]':'[class*=contact i],[class*=friend i],[data-e2e*=contact i],[data-e2e*=friend i],[aria-label="通讯录"],[aria-label="好友"]';
    const rows=new Set();
    for (const list of document.querySelectorAll(scope)){
      if(!shown(list))continue;
      for(const r of [list,...list.querySelectorAll('li,[role=listitem],[class*=item i],[data-e2e*=item i],a[href*="/user/"]')]){
        if(!shown(r)||r.querySelector('textarea,[contenteditable=true]'))continue;
        const rect=r.getBoundingClientRect();
        if(rect.height>130||rect.height<22||rect.width>610)continue;
        const el=r.querySelector('[class*=nickname i],[class*=name i],[class*=title i],[data-e2e*=name i]')||r.querySelector('a[href*="/user/"]')||(r.matches('a[href*="/user/"]')?r:null);
        if(el&&shown(el))rows.add(el);
      }
    }
    if(recent&&box&&!rows.size){
      const b=box.getBoundingClientRect();
      for(const img of document.querySelectorAll('img')){
        const r=img.getBoundingClientRect();
        if(r.width<26||r.width>75||r.right>b.left||b.left-r.left>410)continue;
        for(let e=img.parentElement;e;e=e.parentElement){
          const q=e.getBoundingClientRect();
          if(q.height>120||q.right>b.left+8)break;
          if(q.width>115&&e.innerText.trim()){rows.add(e);break;}
        }
      }
    }
    return [...rows].map(e=>e.innerText.trim().split(/\\n/)[0].trim()).filter(t=>t&&t.length<=64&&!['私信','好友','朋友','通讯录','消息','更多'].includes(t))
    }"""
