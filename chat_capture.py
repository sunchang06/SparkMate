"""Read already rendered server messages from the mounted NativeSession only."""
import base64
from collections import Counter
import re
from group_title import MATCH


_CAPTURE = r"""name => {
  const state = window[Symbol.for('sparkmate.liveChat')];
  // Do not invoke state.check(): on failure it may conceal or alter the live page.
  if (state?.status !== 'ready' || document.documentElement.dataset.smView !== 'on') return [];
  const all = (root, selector) => [...root.querySelectorAll(selector)];
  const one = nodes => nodes.length === 1 ? nodes[0] : null;
  const pane = one(all(document,'[data-sm-view-pane]'));
  const list = one(all(document,'[data-sm-scroll]'));
  const panelSelector = '.StackLayoutpagespageRoot,[data-e2e=chat-panel],.chat-panel,.chatPanel';
  if (!pane || !list || !pane.contains(list) || list.closest(panelSelector) !== pane) return [];
  const excluded = '[hidden],[aria-hidden=true],[inert],.StackLayoutStackLayoutV2stackLayerLeaving,'+
    '.semi-modal-content-animate-hide,.componentsemojiemojiPanel,[data-sm-emoji],'+
    '.messageMsgInputinputRow,[contenteditable]:not([contenteditable=false]),[role=textbox],'+
    'input,textarea,select,form,[class*=draft i],[class*=conversation i],[class*=preview i]';
  const visible = node => {
    if (!node?.isConnected || !node.getClientRects().length || node.closest(excluded) ||
        getComputedStyle(node).visibility !== 'visible') return false;
    for (let p=node; p && p!==pane.parentElement; p=p.parentElement) {
      if (+getComputedStyle(p).opacity === 0) return false;
    }
    return true;
  };
  if (!visible(pane) || !visible(list)) return [];
  const headings = '.StackLayoutStackChatHeadertitle,[data-e2e=chat-title],.chat-header,.chatHeader';
  const title = one(all(pane,headings).filter(visible));
  if (!title || list.contains(title) || title.closest(panelSelector) !== pane ||
      !(__GROUP_MATCH__)(title,name)) return [];
  if (all(document,'.douyin_login_new_class,[data-e2e=login-button],[class*=login-modal i]')
      .some(el=>el.getClientRects().length && !el.closest('[hidden],[aria-hidden=true]'))) return [];

  const server = '[data-message-server-id]';
  const failed = '[data-recalled=true],[data-deleted=true],[data-message-status=recalled],[data-message-status=deleted],'+
    '[data-send-status=failed],[data-send-status=pending],[data-send-status=sending],'+
    '[data-send-status=error],[class*=sendFail i],[class*=sendError i],[class*=sending i]';
  const bodySelector = '[data-e2e=msg-item-content],.MessageBoxContentactiveClickArea';
  const timeSelector = 'time,[data-e2e=message-time],[data-e2e=msg-time],.messageMessageBoxtime';
  const metadata = 'script,style,button,iframe,object,svg,audio,video,[role=toolbar],header,'+
    '[class*=avatar i],[data-e2e*=avatar i],[class*=nickname i],[class*=userName i],'+
    '[class*=senderName i],[data-e2e*=sender i],[class*=author i],[class*=reaction i],'+
    '[class*=quoted i],[class*=replyInfo i],[class*=readStatus i],'+timeSelector;
  const ordered = [], duplicates = new Set(), seen = new Set();
  for (const row of all(list,server)) {
    const id = row.dataset.messageServerId;
    if (!/^[1-9]\d{0,23}$/.test(id) || row.closest(panelSelector)!==pane ||
        row.parentElement.closest(server) || !visible(row)) continue;
    if (seen.has(id)) duplicates.add(id);
    seen.add(id);
    ordered.push({id,row});
  }
  // The compact IM normally prepends rows. Never coerce 64-bit IDs to Number.
  ordered.sort((a,b)=>b.id.length-a.id.length || (a.id===b.id?0:a.id<b.id?1:-1));
  const result = [];
  let budget = 196608;
  const thumbnail = img => {
    if (budget < 200 || !img.complete || !img.naturalWidth || !img.naturalHeight) return '';
    try {
      const c=document.createElement('canvas');
      c.width=c.height=72;
      const w=img.naturalWidth,h=img.naturalHeight,scale=Math.min(1,72/w,72/h);
      c.getContext('2d').drawImage(img,(72-w*scale)/2,(72-h*scale)/2,w*scale,h*scale);
      const data=c.toDataURL('image/png');
      if (data.length > 32768 || data.length > budget) return '';
      budget-=data.length;
      return data;
    } catch { return ''; }
  };
  const clean = text => text.replace(/[\u200b\ufeff]/g,'').trim()
    .replace(/(?:\b(?:https?|file|ftp):\/\/|\b(?:blob|data):|\bwww\.|(?:[\w-]+\.)*douyin\.com\b)[^\s<>]*/gi,'[链接]');
  for (const {id,row} of ordered) {
    if (result.length===80) break;
    if (duplicates.has(id) || row.matches(failed) || row.querySelector(failed)) continue;
    const candidates=all(row,bodySelector).filter(e=>visible(e)&&e.closest(server)===row);
    if (row.matches(bodySelector)) candidates.push(row);
    let body=one(candidates.filter(e=>candidates.every(k=>e===k||k.contains(e))));
    // Older markup puts a single plain text node on the direction marker.
    if (!body && !candidates.length) {
      const direct = [row,...all(row,'[data-from-me],.messageMessageBoxisFromMe')].filter(
        el=>el.matches('[data-from-me],.messageMessageBoxisFromMe') && visible(el) &&
        el.closest(server)===row && el.childElementCount===0);
      body = one(direct);
    }
    if (!body || body.closest(metadata) || body.closest(panelSelector)!==pane) continue;
    const flags=new Set();
    let compact=false;
    for (let el=body;el&&el!==row.parentElement;el=el.parentElement) {
      if (el.matches('.messageMessageBoxisFromMe,[data-from-me=true]')) flags.add(true);
      if (el.matches('.messageMessageBoxisFromOther,[data-from-me=false]')) flags.add(false);
      if (el.matches('.messageMessageBoxcontentBox')) compact=true;
    }
    // The known native pair of row/content classes has a positive modifier only
    // on outgoing bubbles. Do not interpret its absence on any other template.
    if (!flags.size && compact && row.matches('.messageMessageBoxmessageBox')) flags.add(false);
    if (flags.size!==1) continue;
    const mine=flags.has(true);
    let text='',kind='text',media=null;
    const walk = (el,depth) => {
      if (depth>26 || text.length>=4000) return;
      if (el.nodeType===Node.TEXT_NODE) { text+=el.nodeValue.slice(0,4000-text.length);return; }
      if (el.nodeType!==Node.ELEMENT_NODE || (el!==body && el.matches(server+','+metadata)) ||
          !visible(el)) return;
      if (el.matches('a')) { text+='[链接]';return; }
      if (el.matches('br')) { text+='\n';return; }
      if (el.matches('img')) {
        const emoji=el.matches('.MessageItemEmojiimage,[data-sticker-name],[data-e2e=msg-sticker]') ||
          el.closest('.MessageItemEmojiemojiBox,[data-e2e=message-sticker]');
        const photo=el.matches('[class*=MessageItemImage i],[data-e2e=msg-image],[data-e2e=message-image]') ||
          el.closest('[class*=MessageItemImage i],[data-e2e=message-photo]');
        if (!emoji && !photo) return;
        const label=(el.dataset.stickerName||el.alt||el.title||'').trim().replace(/^\[|\]$/g,'');
        text+=emoji ? (/^[\u3400-\u9fff]{1,12}$/.test(label)?'['+label+']':'[表情]') : '[图片]';
        if (!media) { media=el;kind=emoji?'sticker':'photo'; }
        return;
      }
      if (el!==body && el.matches('div,p') && text && !text.endsWith('\n')) text+='\n';
      for (const node of el.childNodes) walk(node,depth+1);
    };
    walk(body,0);
    text=clean(text).slice(0,4000);
    if (!text) continue;
    const times=all(row,timeSelector).filter(el=>visible(el) && !body.contains(el) &&
      el.closest(server)===row && !el.closest('[class*=quote i]'));
    const stamp=one(times)?.innerText.trim()||'';
    const item={id,mine,text,kind,time:/^[\d年月日号周星期一二三四五六天今昨前上下早晚午点分秒钟小时刚后:：.\/ -]{1,32}$/.test(stamp)?stamp:''};
    if (media) {
      const thumb=thumbnail(media);
      if (thumb) item.image=thumb;
    }
    result.push(item);
  }
  return result.reverse();
}""".replace('__GROUP_MATCH__',MATCH)

_URL = re.compile(r'(?:\b(?:https?|file|ftp)://|\b(?:blob|data):|\bwww\.|(?:[\w-]+\.)*douyin\.com\b)[^\s<>]*', re.I)
_TIME = re.compile(r'[\d年月日号周星期一二三四五六天今昨前上下早晚午点分秒钟小时刚后:：./ -]{1,32}')


def _image(value):
    prefix = 'data:image/png;base64,'
    if not isinstance(value, str) or len(value) > 32768 or not value.startswith(prefix):
        return False
    try:
        raw = base64.b64decode(value[len(prefix):], validate=True)
    except ValueError:
        return False
    return (raw.startswith(b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR\0\0\0H\0\0\0H\x08\x06\0\0\0')
            and raw.endswith(b'\0\0\0\0IEND\xaeB\x60\x82'))


def capture(dy, name):
    """Return up to 80 confirmed messages in ascending server order, or []."""
    if not isinstance(name, str) or not name.strip():
        return []
    try:
        payload = dy.evaluate(_CAPTURE, name)
    except RuntimeError:
        return []
    if not isinstance(payload, list) or len(payload) > 80:
        return []
    rows = [r for r in payload if isinstance(r, dict) and isinstance(r.get('id'), str)
            and re.fullmatch('[1-9][0-9]{0,23}', r['id'])]
    counts = Counter(r['id'] for r in rows)
    results, budget = [], 196608
    for row in rows:
        if (counts[row['id']] != 1 or type(row.get('mine')) is not bool or
                not isinstance(row.get('text'), str) or not row['text'].strip()):
            continue
        stamp, kind = row.get('time'), row.get('kind')
        item = dict(id=row['id'], mine=row['mine'], text=_URL.sub('[链接]', row['text'].strip())[:4000],
                    time=stamp if isinstance(stamp, str) and _TIME.fullmatch(stamp) else '',
                    kind=kind if kind in ('text','sticker','photo','other') else 'text')
        image = row.get('image')
        if item['kind'] in ('sticker','photo') and _image(image) and len(image) <= budget:
            item['image'] = image
            budget -= len(image)
        results.append(item)
    return sorted(results, key=lambda item: int(item['id']))
