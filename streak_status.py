"""Read only the verified conversation header's visible streak indicators."""
import re
from group_title import MATCH

# Use the same exact progress grammar at the header, in virtual list rows and
# at the cache boundary. Never infer a recovery from an arbitrary fraction.
RECOVERY = re.compile(r'(重燃中?|复燃中?|恢复中)\s*(?:[·:：]\s*)?([0-9]{1,3})\s*[/／]\s*([1-9][0-9]{0,2})')


def recovery_label(value):
    if not isinstance(value,str) or len(value)>42:return ''
    match=RECOVERY.fullmatch(value.strip())
    if not match:return ''
    done,total=map(int,match.group(2,3))
    if done>total:return ''
    label='恢复中' if match[1]=='恢复中' else '重燃中'
    return f'{label} {done}/{total}'


def prefer_streak(previous,current):
    """Keep a verified fraction during a transient icon-only repaint."""
    if recovery_label(previous) and current in ('灰色火花','重燃中','重燃','复燃中','复燃','恢复中'):
        return previous
    return current


# A compact badge can be rendered as a single label or adjacent spans. Read
# only bounded badge nodes, never the row, message preview or unread counter.
BADGE_PROGRESS = r"""marks=>{
  const values=new Set(),labels=new Set();
  for(const mark of marks){
    for(const raw of [mark.innerText,mark.title,mark.getAttribute('aria-label'),mark.getAttribute('alt')]){
      if(typeof raw!=='string'||raw.length>64)continue;
      const v=raw.replace(/[\u200b\ufeff\s]/g,'');
      const m=v.match(/^(重燃中?|复燃中?|恢复中)(?:[·:：]?(\d{1,3})[/／]([1-9]\d{0,2}))?$/);
      if(!m)continue;
      const label=m[1]==='恢复中'?'恢复中':'重燃中';
      if(m[2]===undefined)labels.add(label);
      else if(+m[2]<=+m[3])values.add(label+' '+Number(m[2])+'/'+m[3]);
    }
  }
  if(values.size===1)return [...values][0];
  return !values.size&&labels.size===1?[...labels][0]:'';
}"""

HEADER = r"""name=>{
  const p=document.querySelector('html[data-sm-view=on] [data-sm-view-pane]');
  const visible=e=>e&&e.isConnected&&e.getClientRects().length&&
    !e.closest('[hidden],[aria-hidden=true],[data-message-server-id],[data-sm-scroll],[data-sm-emoji]')&&
    getComputedStyle(e).visibility!=='hidden';
  const titles=p&&Array.from(p.querySelectorAll('.StackLayoutStackChatHeadertitle,[data-e2e=chat-title],.chat-header,.chatHeader')).filter(visible);
  if(!titles||titles.length!==1||!(__GROUP_MATCH__)(titles[0],name))return {valid:false};
  const title=titles[0],b=title.getBoundingClientRect();
  // Match only indicators by the conversation title. Do not read bubble
  // text, the draft, member avatars, notification badges or menu counters.
  const marks=Array.from(p.querySelectorAll('[class*=streak i],[data-e2e*=streak i],[class*=flame i],'+
    '[data-e2e*=spark i],[title*=火花],[aria-label*=火花],[alt*=火花],'+
    '[title*=重燃],[aria-label*=重燃],[alt*=重燃]')).filter(e=>{
    if(!visible(e)||e.contains(title)||e.closest('.messageMsgInputinputRow,textarea,[contenteditable=true]'))return false;
    const r=e.getBoundingClientRect();
    return r.top<b.bottom+12&&r.bottom>b.top-12&&r.height<84&&r.width<285;
  });
  const counts=new Set(),states=new Set();
  let tone='';
  const badges=new Set(marks);
  for(const mark of marks)for(const child of mark.querySelectorAll('[title],[aria-label],[alt],img,svg')){
    if(visible(child))badges.add(child);
  }
  const progress=(__BADGE_PROGRESS__)(badges);
  if(progress)return {valid:true,progress};
  for(const e of badges){
    const tags=[e.innerText,e.getAttribute('title'),e.getAttribute('aria-label'),e.getAttribute('alt')]
      .map(v=>(v||'').replace(/\s+/g,' ').trim()).filter(v=>v&&v.length<=42);
    for(const tag of tags){
      const days=tag.match(/^(?:🔥|火花|连续|已连续|连续聊天|已持续)?\s*(\d{1,5})\s*(?:天|天火花)?$/u)||
                 tag.match(/(?:火花|连续聊天|连续)\D{0,5}(\d{1,5})\s*天/);
      if(days)counts.add(days[1]);
      const state=tag.match(/已点亮|待点亮|未点亮|即将熄灭|已熄灭|已中断|已续火花|可恢复|恢复中|已恢复|已重燃|已复燃|即将消失|待续火花|已续上|已断开/);
      if(state)states.add(state[0]);
    }
    const classes=e.getAttribute('class')||'';
    if(/gray|grey|inactive|extinguished/i.test(classes))tone='灰色';
    else if(!tone&&/orange|gold|yellow/i.test(classes))tone='橙色';
    if(!tone&&e.matches('img,svg,[class*=icon i]')&&/grayscale\((1|100%)\)/.test(getComputedStyle(e).filter))tone='灰色';
  }
  return {valid:true,days:counts.size===1?[...counts][0]:'',state:states.size===1?[...states][0]:'',tone};
}""".replace('__GROUP_MATCH__',MATCH).replace('__BADGE_PROGRESS__',BADGE_PROGRESS)


def read_streak(dy,name):
    """An absent or changed badge never establishes a broken streak."""
    try:
        data=dy.evaluate(HEADER,name)
    except RuntimeError:
        return None
    if not isinstance(data,dict) or not data.get('valid'):return None
    if 'progress' in data:
        value=data['progress']
        return value if value in ('重燃中','恢复中') else recovery_label(value)
    days=str(data.get('days',''))
    days=days+' 天' if re.fullmatch(r'[1-9][0-9]{0,4}',days) else ''
    state=data.get('state') or ''
    if not state and data.get('tone') in ('灰色','橙色'):
        state=data['tone']+'火花'
    if days and not state:return '火花 '+days
    return ' · '.join(item for item in (state,days) if item)
