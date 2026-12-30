"""Synthetic, network-blocked WebView fixtures for the passive list watcher."""
import unittest

from friends import Friends
from live_directory import SAMPLE, merge
from test_friend_sync import COMPACT, PANEL, LocalPageTests


class PassiveDirectoryTests(LocalPageTests):
    def sample(self, generation=0):
        return self.dy.evaluate(SAMPLE, generation)

    def test_native_recovery_survives_full_scan_and_live_progress(self):
        from conversations import scan
        self.page.set_content("""<div class=imContainer><div class=conversationConversationListwrapper>
        <div class=conversationConversationItemwrapper>
          <span class=conversationConversationItemtitle>一</span>
          <div class=ConversationItemTagNextToTitlewrapper><div class=commonStreakstreakContainer>
            <i class=commonStreakicon></i>
            <div id=progress class="commonStreaknormalText commonStreaklabelText">重燃中 1/3</div>
            <div class=commonStreakbackGround></div></div></div>
        </div><div class=conversationConversationItemwrapper>
          <span class=conversationConversationItemtitle>二</span>
          <div class=preview><span class=commonStreaknormalText>重燃中 2/3</span></div>
        </div></div></div>""")
        full=scan(self.dy)
        self.assertEqual(full.details['一']['streak'],'重燃中 1/3')
        self.assertEqual(full.details['二']['streak'],'')
        first=merge(self.sample(),[],list(full),{})
        self.assertEqual(first.details['一']['streak'],'重燃中 1/3')
        self.assertNotIn('二',first.details)
        self.page.evaluate("progress.innerHTML='<span>重燃中</span><span>2 / 3</span>'")
        second=merge(self.sample(),[],list(full),first.details)
        self.assertEqual(second.details['一']['streak'],'重燃中 2/3')
        self.assertFalse(second.refresh_recent)
        self.page.evaluate("progress.textContent='11'")
        third=merge(self.sample(),[],list(full),second.details)
        self.assertEqual(third.details['一']['streak'],'11')

    def test_observe_without_navigation_and_avoid_duplicate_work(self):
        self.page.set_content(PANEL + """<script>
          window.actions=[];
          for(const type of ['click','input','scroll'])document.addEventListener(type,()=>actions.push(type),true);
        </script>""")
        data = self.sample()
        self.assertEqual(data['total'], 3)
        self.assertEqual(data['recent'][0]['name'], '群聊')
        self.assertNotIn('friends', data)
        self.assertEqual(self.sample(), {})
        self.page.evaluate("document.querySelectorAll('[role=tab]')[1].innerText='好友（4）'")
        self.assertTrue(merge(self.sample(), ['甲','乙','丙'], ['群聊'], {}).refresh_friends)
        self.assertEqual(self.sample(), {})
        self.assertEqual(self.sample(1)['total'], 4)
        self.assertEqual(self.page.evaluate('actions'), [])

    def test_avatar_time_and_message_change_but_never_message_body(self):
        self.page.set_content("""<div class="conversationConversationListwrapper">
         <div class="conversationConversationItemwrapper">
           <span class="commonIMAvataravatarContainer"><img id=face></span>
           <span class="conversationConversationItemtitle">朋友</span>
           <time id=clock>11:01</time><span class="commonStreaknormalText" id=days>10</span>
           <div class=preview><span id=p>不应读取</span><span class=nickname>其他人</span><time>12:04</time></div>
           <b id=dot class=unreadCount hidden>3</b>
         </div></div>
         <article><div class=conversation-list><li><span class=nickname>视频</span></li></div></article>
         <div data-message-server-id="1"><div class=conversation-list><li><span class=nickname>聊天</span></li></div></div>
         <script>async function picture(color){
           const c=document.createElement('canvas');c.width=c.height=50;
           const g=c.getContext('2d');g.fillStyle=color;g.fillRect(0,0,50,50);
           face.src=c.toDataURL();await face.decode();
         }</script>""")
        self.page.evaluate("picture('red')")
        sample = self.sample()
        self.assertNotIn('不应读取', str(sample))
        self.assertNotIn('其他人', str(sample))
        roster = Friends(['朋友'], 1)
        first = merge(sample, roster, ['朋友'], {'朋友':{'preview':'过时了','time':'11:01'}})
        self.assertEqual(first.recent, ['朋友'])
        self.assertEqual(first.details['朋友']['streak'], '10')
        self.assertEqual(first.details['朋友']['time'], '11:01')
        self.assertEqual(first.details['朋友']['preview'], '过时了')
        self.assertTrue(first.friends.avatars['朋友'].startswith('iVBOR'))
        self.assertFalse(roster.avatars)
        self.assertFalse(first.refresh_recent)
        self.assertEqual(self.sample(), {})
        self.page.evaluate("p.textContent='仍不读取'")
        sample = self.sample()
        self.assertNotIn('仍不读取', str(sample))
        second = merge(sample, first.friends, first.recent, first.details)
        self.assertTrue(second.changed)
        self.assertNotIn('preview', second.details['朋友'])
        self.page.evaluate("()=>{clock.textContent='11:02';days.textContent='11';dot.hidden=false;return picture('blue')}")
        third = merge(self.sample(), second.friends, second.recent, second.details)
        self.assertTrue(third.details['朋友']['unread'])
        self.assertEqual(third.details['朋友']['time'], '11:02')
        self.assertEqual(third.details['朋友']['streak'], '11')
        self.assertNotEqual(third.friends.avatars, first.friends.avatars)
        self.assertEqual(third.friends.avatars['朋友'], third.details['朋友']['avatar'])
        self.page.evaluate('dot.hidden=true')
        self.assertFalse(merge(self.sample(), third.friends, third.recent, third.details).details['朋友']['unread'])
        self.assertEqual(self.sample(), {})

    def test_virtual_friend_picker_has_only_visible_signal(self):
        self.page.set_content(COMPACT)
        self.assertNotIn('total', self.sample())
        self.page.evaluate('selector.hidden=false')
        data = self.sample()
        self.assertEqual(data['total'], 30)
        self.assertEqual(data['friends'], ['用户'+str(i) for i in range(6)])
        roster = Friends(['用户'+str(i) for i in range(30)], 30)
        self.assertFalse(merge(data, roster, [], {}).refresh_friends)
        self.page.evaluate("document.querySelector('.componentsUserItemtitle').textContent='新名字'")
        self.assertTrue(merge(self.sample(), roster, [], {}).refresh_friends)
        self.assertEqual(self.page.evaluate('list.scrollTop'), 0)
        self.assertFalse(self.page.title())

    def test_badges_elsewhere_are_not_contact_counts(self):
        self.page.set_content("""<section><div role=tablist><button role=tab>好友 (123)</button></div></section>
          <div class=imContainer><button role=tab>关注 (92)</button>
          <div class=recommend><button role=tab>互相关注 (12)</button></div></div>""")
        self.assertNotIn('total', self.sample())

    def test_virtual_window_has_no_authority_to_replace_or_reorder(self):
        self.page.set_content("""<div id=box class=conversation-list style="height:80px;overflow:auto">
          <div style="height:800px"><div class=item data-index=4><span class=nickname>丁</span></div>
          <div class=item data-index=5><span class=nickname>乙</span><time>8:29</time></div></div>
          </div>""")
        self.page.evaluate("box.scrollTop=200")
        data = self.sample()
        self.assertFalse(data['top'])
        delta = merge(data, [], ['甲','乙','丙','丁'], {})
        self.assertFalse(delta.refresh_recent)
        self.assertEqual(delta.recent, ['甲','乙','丙','丁'])
        self.assertEqual(delta.details, {'乙':{'time':'8:29'}})
        self.assertEqual(self.page.evaluate('box.scrollTop'), 200)
        self.page.evaluate("box.setAttribute('aria-busy','true')")
        self.assertNotIn('recent', self.sample())


class MergeTests(unittest.TestCase):
    def test_partial_and_duplicate_and_empty(self):
        old = ['A','B','C']
        data = {'top':True,'recent':[{'name':'B','time':'昨天'}, {'name':'D'}]}
        delta = merge(data, [], old, {})
        self.assertTrue(delta.refresh_recent)
        self.assertEqual(delta.recent, ['A','B','C','D'])
        self.assertEqual(merge({'top':True,'complete':True,'recent':[]}, [], old, {}).recent, old)
        rows = [{'name':'A','time':'8:00'}, {'name':'A','time':'9:00'}]
        delta = merge({'recent':rows}, [], old, {})
        self.assertTrue(delta.refresh_recent)
        self.assertNotIn('A', delta.details)
        self.assertEqual(delta.recent.count('A'), 2)
        self.assertFalse(merge({'recent':rows}, [], ['A','A'], {}).changed)
        roster = Friends(['A'], 1, avatars={'A':'old'})
        delta = merge({'recent':rows}, roster, old, {'A':{'preview':'stale'}})
        self.assertEqual(delta.friends.avatars, {})
        self.assertEqual(delta.details, {})
        self.assertEqual(roster.avatars, {'A':'old'})

    def test_reorder_full_set_and_reject_invalid_fields(self):
        rows = [{'name':'B','streak':'秘密','preview':'隐私'}, {'name':'A','time':'9:00'}]
        delta = merge({'top':True,'complete':True,'recent':rows}, [], ['A','B'], {})
        self.assertEqual(delta.recent, ['B','A'])
        self.assertEqual(delta.details, {'A':{'time':'9:00'}})
        self.assertFalse(delta.refresh_recent)
        self.assertFalse(merge({}, [], ['A'], {}).changed)
        self.assertFalse(merge({'total':False,'recent':[{'name':'A\n'}]}, ['A'], ['A'], {}).changed)
