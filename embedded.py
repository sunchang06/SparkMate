import json,time
from adapters import MissingSticker
from group_title import MATCH

class BeforeSendError(RuntimeError):
    """The adapter stopped before submitting any message."""

CONFIRM_TIMEOUT=8.0
OPEN_TIMEOUT=5.5

SIDEBAR_VISIBLE=r"""()=>Array.from(document.querySelectorAll(
 '.conversationConversationListwrapper,[data-e2e=conversation-list],[aria-label=私信列表],.conversation-list'
)).some(e=>e.getClientRects().length>0&&getComputedStyle(e).visibility!=='hidden'&&
 !e.closest('[hidden],[aria-hidden=true],.StackLayoutStackLayoutV2stackLayerLeaving'))"""

SCRIPT=r"""
(action,name,message,baseline,extension)=>{
 const visible=e=>!!e&&e.getClientRects().length>0&&getComputedStyle(e).visibility!=='hidden'&&!e.closest('.semi-modal-content-animate-hide,.StackLayoutStackLayoutV2stackLayerLeaving');
 const all=(sel,root=document)=>Array.from(root.querySelectorAll(sel)).filter(visible);
 const label=e=>(e?.innerText||'').replace(/[\u200b\ufeff]/g,'').trim();
 // Searching for the login button is on every open/receipt path. Avoid
 // forcing a layout read on unrelated video and message descendants.
 const exact=t=>Array.from(document.querySelectorAll('span,div,a,p,button,h2,h3,h4,strong')).filter(e=>
   (t!=='登录'||e.textContent.includes('登'))&&visible(e)&&label(e)===t&&![...e.children].some(c=>label(c)===t));
 const fail=error=>({error});
 if(all('[class*=login-modal i],[data-e2e=login-button],.douyin_login_new_class').length||
    all('button,[role=button],[class*=login i]').some(e=>label(e)==='登录'||[...e.querySelectorAll('span,p,div,a')].some(n=>n.textContent.includes('登')&&visible(n)&&label(n)==='登录')))return fail('登录已失效，请重新登录抖音');
 const gesture=el=>{
   const r=el.getBoundingClientRect();
   for(const type of ['pointerover','mouseover','pointerdown','mousedown','pointerup','mouseup','click']){
     const C=type.startsWith('pointer')?PointerEvent:MouseEvent;
     el.dispatchEvent(new C(type,{button:0,buttons:type.endsWith('down')?1:0,bubbles:true,cancelable:true,view:window,detail:1,clientX:r.x+r.width/2,clientY:r.y+r.height/2}));
   }
 };
 if(action==='recent'){
   const tab=all('[role=tab],[class*=tab i]').find(e=>/^(会话|消息|最近聊天)$/.test(label(e)));
   if(tab&&!tab.closest('header,nav,[data-e2e=im-entry]'))tab.click();
   return true;
 }
 const titles=all('.StackLayoutStackChatHeadertitle');
 const compact=!!(titles.length||all('.imContainer .conversationConversationListwrapper').length);
 if(action==='backDone'){
   const leaving=[...document.querySelectorAll('.imContainer .StackLayoutStackLayoutV2stackLayerLeaving')];
   for(const layer of leaving){
     for(const anim of layer.getAnimations()){
       if(anim.animationName!=='StackLayoutStackLayoutV2leaveOut')continue;
       anim.finish();
       if(document.hidden)layer.dispatchEvent(new AnimationEvent('animationend',{bubbles:true,animationName:anim.animationName}));
     }
   }
   return !leaving.length&&!titles.length;
 }
 if(titles.length>1)return fail('有多个打开的私信窗口，无法确认目标');
 if(action==='viewStart'&&!compact)return 'needsPanel';
 const pane=titles[0]?.closest('.StackLayoutpagespageRoot');
 const root=pane||document;
 const boxes=all(compact?'.messageEditorinputArea[contenteditable=true],.messageMsgInputcontainer textarea':'[contenteditable=true],textarea',root);
 const edit=boxes.length===1?boxes[0]:null;
 const draft=()=>edit?(edit.value??edit.innerText).replace(/[\u200b\ufeff]/g,'').trim():'';
 // Attachments and quoted replies can be siblings of the contenteditable.
 // Never treat toolbar icons, a picker or a previous message as a draft.
 const nonTextDraft=()=>{
   if(!edit)return false;
   if(edit.querySelector('img,video,audio,[data-mention],[data-sticker-name],[data-attachment]'))return true;
   const container=edit.closest('.messageMsgInputcontainer,[data-e2e=chat-input],.message-input-container');
   const composer=(container||edit).closest('.messageMsgInputinputRow')||container;
   if(!composer)return false;
   const selected='[data-attachment-id],[data-reply-to],[data-quote-id],[data-upload-state="uploading"],'+
     '[data-e2e="attachment-preview"],[data-e2e="upload-preview"],[data-e2e="reply-preview"],[data-e2e="quote-preview"],'+
     '[class*=attachmentPreview i],[class*=uploadPreview i],[class*=filePreview i],[class*=imagePreview i],'+
     '[class*=quotePreview i],[class*=replyPreview i],[class*=selectedAttachment i],input[type=file]';
   return all(selected,composer).some(e=>{
     if(e.closest('[hidden],[aria-hidden=true],[data-message-server-id],.componentsemojiemojiPanel,[role=toolbar]'))return false;
     if(e.matches('input[type=file]'))return !!e.files?.length;
     return !!(e.dataset.attachmentId||e.dataset.replyTo||e.dataset.quoteId||e.dataset.uploadState==='uploading'||
               label(e)||e.querySelector('img,video,audio,canvas')||e.matches('img,video,audio,canvas'));
   });
 };
 const hasDraft=()=>!!draft()||nonTextDraft();
 if(action==='composerBusy')return !edit||hasDraft();
 const r=edit?.getBoundingClientRect();
 const viewing=action==='viewStart'||action==='viewSelect'||action==='viewReady';
 const displayMatch=__GROUP_MATCH__;
 const observing=action==='catalog'&&message==='visible';
 const heads=compact?titles.filter(e=>(viewing||observing)?displayMatch(e,name,action==='viewReady'):label(e)===name):exact(name).filter(e=>{
    const b=e.getBoundingClientRect();
    return r&&b.left>=r.left-36&&b.right<=r.right+15&&b.bottom<r.top&&
      e.closest('[class*=header i],[data-e2e*=header i],header,[class*=title i]')&&
      !e.closest('[class*=conversation i],[class*=message-item i],[data-message-server-id]');
 });
 if(action==='select'||viewing){
   // A message preview can itself contain the target's name. Only open a
   // conversation title, never an arbitrary matching descendant or button.
   const candidates=compact?all('.imContainer .conversationConversationItemwrapper .conversationConversationItemtitle').filter(e=>label(e)===name):
     exact(name).filter(e=>viewing?
       e.closest('[class*=conversation i],[class*=session i],[data-e2e*=conversation i],[data-e2e*=session i],[aria-label=私信列表]')&&
       e.closest('[class*=nickname i],[class*=name i],[class*=title i],[data-e2e*=name i]')&&
       !e.closest('[data-message-server-id],[class*=message-item i],[contenteditable=true],textarea,button,[role=button][class*=send i],header'):
       e.closest('[aria-label=好友列表],[class*=friend i],[class*=contact i],[class*=conversation i],[class*=session i],[data-e2e*=contact i]')&&!e.closest('[data-message-server-id],[class*=message-item i]'));
   if(candidates.length>1)return fail('发现同名会话，请先设置唯一备注');
   const ready=heads.length===1&&(edit||(viewing&&pane&&all('.messageMessageListlist,[data-message-server-id]',pane).length));
   if(action==='viewReady')return ready?'ready':'pending';
   if(ready)return 'current';
   if(hasDraft()&&!heads.length)return fail('当前会话有草稿，请先处理');
   if(titles.length){
     if(label(titles[0])===name)return 'selected';
     if(!edit||hasDraft())return fail('当前会话有草稿或输入框尚未就绪，请先处理');
     const back=all('.StackLayoutStackTitleBarbackBtn',root);
     if(back.length!==1)return fail('当前会话不是目标，未能安全返回列表');
     back[0].dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));
     return 'back';
   }
   if(all('.GroupMangerCreateGroupModalbox').length)return fail('联系人面板正在使用，请先关闭');
   if(!candidates.length)return 'missing';
   const el=candidates[0];
   if(viewing&&el.closest('[contenteditable=true],textarea,[data-message-server-id],.messageMsgInputinputRow,.componentsemojiemojiPanel,[class*=publishBtn i],[data-e2e*=send i]'))return fail('无法安全识别会话标题');
   el.scrollIntoView({block:'center',inline:'nearest'});
   if(!el.isConnected||!visible(el)||label(el)!==name)return fail('会话列表已变化，请重新定位');
   const selectedGroup=Symbol.for('sparkmate.selectedGroup');
   delete window[selectedGroup];
   const row=el.closest('.conversationConversationItemwrapper');
   if(viewing&&row&&row.querySelector('img.commonConversationIconnoDrag,[data-e2e=group-avatar]')){
     const img=row.querySelector('img.commonConversationIconnoDrag');
     window[selectedGroup]={name,at:performance.now(),icon:img?.currentSrc||img?.src||''};
   }
   gesture(el);
   return 'selected';
 }
 if(!edit||heads.length!==1){
   if(action==='ready')return 'pending';
   return fail('未能核对当前私信标题和输入框，已停止');
 }
 if(action==='ready'||action==='check'){
    if(hasDraft())return fail('已有草稿，请先处理');
    return 'ready';
 }
 const records=()=>all('[data-message-server-id]',root).filter(e=>/^[1-9]\d*$/.test(e.dataset.messageServerId));
 const highWater=()=>records().reduce((m,e)=>BigInt(e.dataset.messageServerId)>BigInt(m)?e.dataset.messageServerId:m,'0');
 const imageId=img=>{
   const src=img?.getAttribute('src')||'';
   return src.split(/[?#]/)[0].split('/').at(-1).split('~')[0].replace(/\.(gif|png|webp|jpg|jpeg)$/i,'');
 };
 if(action==='receipt'){
   if(!baseline||hasDraft())return false;
   return records().some(row=>{
     if(BigInt(row.dataset.messageServerId)<=BigInt(baseline.last))return false;
     const own=row.querySelector('.messageMessageBoxisFromMe,[data-from-me=true]');
     if(!own||row.querySelector('[data-send-status=failed],[data-send-status=pending],[class*=sendFail i],[class*=sendError i]'))return false;
     const body=own.querySelector('[data-e2e=msg-item-content],.MessageBoxContentactiveClickArea')||own;
     if(baseline.catalog)return !!extension&&extension({body},'receipt',baseline);
     if(message!=='[续火花]')return label(body)===message.trim();
     const img=body.querySelector('img.MessageItemEmojiimage,.MessageItemEmojiemojiBox img,img[data-sticker-name]');
     if(!img)return false;
     const tag=img.getAttribute('data-sticker-name')||img.getAttribute('alt')||img.title;
     return tag==='续火花'||(!!baseline.asset&&imageId(img)===baseline.asset);
   });
 }
 const focusKey=Symbol.for('sparkmate.autoTextFocus');
 if(action==='verify'){
   if(nonTextDraft()||draft()!==message||document.activeElement!==edit||edit[focusKey]!==baseline)
     return fail('草稿或输入焦点不符，已停止提交');
   delete edit[focusKey];
   return {last:highWater()};
 }
 if(hasDraft())return fail('已有草稿，请先处理');
 if(action==='catalog'){
   // All picker actions, including the final click, share the same login,
   // conversation and draft checks as the original sender.
   if(!pane||!extension||pane.closest('[hidden],[aria-hidden=true]'))return fail('当前不是可核对的抖音私信会话');
   return extension({pane,edit,all,label,highWater},message,baseline);
 }
 if(action==='focus'){
   edit.focus();
   if(hasDraft())return fail('已有草稿，请先处理');
   if(document.activeElement!==edit)return false;
   edit[focusKey]=baseline;
   return true;
 }
 if(action==='beforeText')return document.activeElement===edit&&edit[focusKey]===baseline;
 if(action==='sticker'||action==='checkSticker'||action==='openSticker'){
   const picks=new Set();
   if(compact){
     for(const item of all('.componentsemojiemojiPanel .emojiEmojiItememojiItem')){
        if(label(item.querySelector('.emojiEmojiItememojiItemDesc'))!=='续火花')continue;
        const hit=item.querySelector('.emojiEmojiItemimgBox img')||item.querySelector('.emojiEmojiItemimgBox');
        if(visible(hit))picks.add(hit);
     }
   }else{
     for(const e of [...all('img[alt="续火花"],img[title="续火花"],[aria-label="续火花"]'),...exact('续火花')]){
       if(e.closest('[data-message-server-id],[class*=message-item i],[class*=conversation i],[contenteditable=true]'))continue;
       const item=e.closest('button,[role=button],li,[class*=item i]');
       if(!item)continue;
       const panel=item.closest('[class*=emoji i],[class*=sticker i],[class*=emoticon i],section,[role=dialog]');
       if(panel&&(panel.querySelectorAll('img').length>1||/比心|毁灭博士|雷神|笑死|在干嘛/.test(label(panel))))picks.add(item);
     }
   }
   if(picks.size>1)return fail('续火花表情不唯一，已停止');
   if(picks.size===1){
      if(action!=='sticker')return 'found';
      const el=[...picks][0];
      const receipt={last:highWater(),asset:imageId(el.matches('img')?el:el.querySelector('img'))};
      gesture(el);
      return receipt;
   }
   if(action!=='openSticker')return 'missing';
   if(compact&&all('.componentsemojiemojiPanel').length)return 'opening';
   const icons=compact?all('.messageMsgInputinputAction svg.messageMsgInputiconAction',root):
      all('[title*=表情],[aria-label*=表情],[data-e2e*=emoji i]').filter(e=>!e.closest('[data-message-server-id],[contenteditable=true]')&&Math.abs(e.getBoundingClientRect().y-r.y)<110);
   if(icons.length>1)return fail('有多个表情按钮，无法确认');
   if(!icons.length)return 'missing';
   gesture(icons[0]);return 'opening';
 }
 return fail('未知的私信操作');
}
""".replace('__GROUP_MATCH__',MATCH)
class Embedded:
    def __init__(self,host):self.host=host
    def open(self,home):
        self.host.request('start')
    def close(self):pass
    def evaluate(self,fn,*args):
        valid="location.protocol==='https:'&&['douyin.com','www.douyin.com'].includes(location.hostname)"
        if self.host.mock:valid="location.href==='about:blank'"
        source='('+valid+')?('+fn+')(...'+json.dumps(args)+'):({error:"请等待抖音首页加载，或返回抖音官网"})'
        value=self.host.request('js',source)
        if value is None:raise RuntimeError('页面未就绪，请刷新后再试')
        if isinstance(value,dict) and value.get('error'):raise RuntimeError(value['error'])
        return value
    def panel(self):
        from accounts import enter_messages
        state=enter_messages(self)
        if state=='out':raise RuntimeError('登录已失效，请在抖音登录页完成验证，完成后自动同步')
        if state!='panel':
            if self.evaluate("()=>!!document.querySelector('[contenteditable=true]') && !!document.querySelector('header,[class*=header i]')"):return
            raise RuntimeError('暂未识别到抖音消息列表，后台将自动重试')
    def names(self,recent):
        self.panel()
        if not recent:
            from friends import read_friends
            return read_friends(self)
        self.evaluate(SCRIPT,'recent')
        time.sleep(.45)
        from conversations import scan
        return scan(self,True)
    def _wait(self,name,action,expected,timeout):
        end=time.monotonic()+timeout
        while True:
            if self.evaluate(SCRIPT,action,name)==expected:return True
            if time.monotonic()>=end:return False
            time.sleep(.055)

    def _locate(self,name,*,viewing):
        if not isinstance(name,str) or not name.strip():
            raise BeforeSendError('请先选择任务对象')
        select='viewSelect' if viewing else 'select'
        # An already mounted compact chat can be checked and left in one
        # round trip. Avoid toggling its IM entry or rescanning the whole feed.
        selected=self.evaluate(SCRIPT,'viewStart',name) if viewing else 'needsPanel'
        if selected=='current':return
        if selected=='needsPanel':
            self.panel()
            selected=self.evaluate(SCRIPT,select,name)
        if selected=='back':
            if not self._wait(name,'backDone',True,3):
                raise BeforeSendError('未能退出上一条会话，请先检查私信窗口')
            selected=self.evaluate(SCRIPT,select,name)
            if selected=='missing' and not self.evaluate(SIDEBAR_VISIBLE):
                # A collapsed drawer may still contain many detached/hidden
                # virtual rows. Reopen the inbox before looking for a person.
                self.panel()
                selected=self.evaluate(SCRIPT,select,name)
        if selected=='missing':
            from conversations import scan
            cancel=getattr(self,'cancel_search',None) if viewing else None
            found=scan(self,True,target=name,cancel=cancel)
            if cancel and cancel():raise BeforeSendError('已切换会话')
            if name not in found:
                if viewing:
                    if name in getattr(self.host,'_recent_offsets',{}):
                        raise BeforeSendError('抖音会话列表尚未恢复，请重试或刷新会话')
                    raise BeforeSendError('最近会话中未找到该对象，暂时无法查看消息')
                from friends import read_friends
                matches=read_friends(self,target=name)
                if matches.count(name)!=1:raise BeforeSendError('未找到唯一的目标好友')
            selected=self.evaluate(SCRIPT,select,name)
        if selected not in ('current','selected'):
            raise BeforeSendError('未找到该私信会话，请先在抖音与好友建立会话')
        if not self._wait(name,'viewReady' if viewing else 'ready','ready',OPEN_TIMEOUT):
            raise BeforeSendError('未能打开目标会话，或私信标题与输入框不匹配')

    def open_conversation(self,name):
        """Only navigate to an existing conversation. Leave the editor untouched."""
        try:
            self._locate(name,viewing=True)
        except BeforeSendError:
            raise
        except Exception as exc:
            raise BeforeSendError(str(exc)) from exc

    def run(self,name,msg,test):
        def do(action,baseline=None):
            return self.evaluate(SCRIPT,action,name,msg,baseline)
        try:
            self._locate(name,viewing=False)
            if msg=='[续火花]':
                state=do('openSticker')
                if state!='found' and not self._wait(name,'checkSticker','found',3.2):
                    raise MissingSticker('未找到原生续火花表情，未提交')
                if test:return
            else:
                if test:return
                # A page can restore a saved draft asynchronously on focus.
                # Verify the same empty editor and chat again before typing.
                token=str(time.monotonic_ns())
                if not do('focus',token):raise BeforeSendError('无法聚焦私信输入框')
                time.sleep(.10)
                if not do('beforeText',token):raise BeforeSendError('输入框或焦点已变化，未填写消息')
                self.host.request('text',msg)
                time.sleep(.25)
                baseline=do('verify',token)
        except (BeforeSendError,MissingSticker):
            raise
        except Exception as exc:
            raise BeforeSendError(str(exc)) from exc

        # No automatic retry or text fallback beyond the submission boundary.
        if msg=='[续火花]':
            baseline=do('sticker')
            if baseline=='missing':raise BeforeSendError('表情已关闭，未提交')
        else:
            self.host.request('enter')
            self.host.request('up')
        deadline=time.monotonic()+CONFIRM_TIMEOUT
        if isinstance(baseline,dict) and 'last' in baseline:
            while time.monotonic()<deadline:
                time.sleep(.25)
                if do('receipt',baseline) is True:return
        raise RuntimeError('未确认本人新增的匹配消息，请检查抖音，避免重复发送')
