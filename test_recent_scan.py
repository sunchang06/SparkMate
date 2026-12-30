"""Offline Douyin sidebar fixtures. No sign-in, network, typing or sending."""
import base64
import time
import unittest
from unittest.mock import patch

from accounts import probe
from conversations import scan
from friends import Friends, Snapshot, read_friends
from test_friend_sync import LocalPageTests, PANEL


class RecentTests(LocalPageTests):
    def snapshot(self):
        with patch('accounts.read_friends', return_value=Friends(['仅在好友中'], 1)):
            state, data = probe(self.dy, True)
        self.assertEqual(state, 'in')
        self.assertEqual(list(data.friends), ['仅在好友中'])
        return data

    def test_details_only_from_visible_conversation_rows(self):
        self.page.set_content("""<div class="imContainer"><div class="conversationConversationListwrapper">
          <div class="conversationConversationItemwrapper">
            <div class="commonIMAvataravatarContainer"><img id=pic></div>
            <span class="conversationConversationItemtitle">第一位</span>
            <span class="commonStreaknormalText">15</span>
            <time>昨天 21:30</time>
            <div class="conversationConversationItempreview">收到<br>太好了<span hidden>隐藏内容</span></div>
          </div>
          <div class="conversationConversationItemwrapper">
            <span class="conversationConversationItemtitle">第二位</span>
            <span class="commonStreaknormalText" hidden>88天</span><span>92</span>
            <div class=preview>别把消息中的火花 77 天当状态</div>
          </div>
          <div class="conversationConversationItemwrapper">
            <span class="conversationConversationItemtitle">最后</span>
            <div class=preview id=subtitle></div><input value="草稿">
          </div>
         </div><div data-message-server-id="1"><span class=nickname>会话内容</span></div></div>
         <script>
         window.actions=0;
         document.addEventListener('click',()=>actions++,true);
         document.addEventListener('input',()=>actions++,true);
         subtitle.textContent='长'.repeat(65);
         const c=document.createElement('canvas');c.width=55;c.height=50;
         const ctx=c.getContext('2d');ctx.fillStyle='red';ctx.fillRect(0,0,55,50);pic.src=c.toDataURL();
         </script>""")
        self.page.evaluate("pic.decode()")
        data = self.snapshot()
        self.assertEqual(list(data), ['第一位', '第二位', '最后'])
        self.assertEqual(list(data.details), list(data))
        one = data.details['第一位']
        self.assertEqual(one['streak'], '15')
        self.assertEqual(one['time'], '昨天 21:30')
        self.assertEqual(one['preview'], '收到 太好了')
        image = base64.b64decode(one['avatar'], validate=True)
        self.assertEqual(image[:8], b'\x89PNG\r\n\x1a\n')
        self.assertEqual(image[16:24], b'\0\0\0$\0\0\0$')
        self.assertEqual(data.details['第二位']['streak'], '')
        self.assertEqual(data.details['第二位']['time'], '')
        self.assertEqual(data.details['最后']['preview'], '长'*50)
        self.assertEqual(self.page.evaluate('actions'), 0)
        self.assertEqual(Snapshot(data).details, data.details)
        self.assertEqual(Snapshot(list(data)).details, {})
        self.assertNotIn('收到', repr(vars(self.dy.host)))

    def test_virtual_details_preserve_order_and_exclude_remote_duplicates(self):
        self.page.set_content("""<div class=conversation-list style="width:270px;height:240px;overflow:auto">
          <div id=spacer style="height:1440px;position:relative"></div></div><script>
          const list=document.querySelector('.conversation-list');
          function paint(){
            const index=Math.floor(list.scrollTop/48);
            spacer.innerHTML=Array.from({length:Math.min(6,30-index)},(_,k)=>{
              const n=index+k;
              return '<div data-index="'+n+'" style="height:48px;position:absolute;top:'+(n*48)+'px">'+
                '<div class="conversation-item"><span class=nickname>'+([2,24].includes(n)?'重名':'好友'+n)+'</span>'+
                '<span class="commonStreaknormalText">'+n+'天</span><span class="preview">消息 '+n+'</span></div></div>';
            }).join('');
          }
          list.onscroll=paint;paint();
          </script>""")
        data = self.snapshot()
        self.assertEqual(list(data), ['重名' if n in (2,24) else '好友'+str(n) for n in range(30)])
        self.assertEqual(len(data.details), 28)
        self.assertNotIn('重名', data.details)
        self.assertNotIn('重名', self.dy.host._recent_offsets)
        self.assertEqual(data.details['好友29']['streak'], '29天')
        self.assertEqual(data.details['好友5']['preview'], '消息 5')
        self.assertEqual(self.page.evaluate('list.scrollTop'), 0)

    def test_duplicate_without_ids_keeps_positions_and_no_details(self):
        self.page.set_content("""<div class=conversation-list>
            <div class=conversation-item><span class=nickname>同名</span><time>昨天</time></div>
            <div class=conversation-item><span class=nickname>中间</span></div>
            <div class=conversation-item><span class=nickname>同名</span><time>今天</time></div>
            </div>""")
        recent = scan(self.dy)
        self.assertEqual(recent, ['同名', '中间', '同名'])
        self.assertNotIn('同名', recent.details)
        self.assertNotIn('同名', Snapshot(recent, details={'同名': {'streak':'1'}}).details)

    def test_virtual_recycled_slots_and_cancellation(self):
        self.page.set_content("""<div class=conversation-list style="width:270px;height:250px;overflow:auto">
          <div id=holder style="height:3200px"></div></div><script>
          const list=document.querySelector('.conversation-list');
          function render(){
            const index=Math.floor(list.scrollTop/50);
            holder.innerHTML=Array.from({length:Math.min(7,64-index)},(_,i)=>{
              const n=index+i;
              return '<div class=conversation-item style="height:50px"><span class=nickname>条目'+n+
                     '</span><span class=preview>摘要'+n+'</span></div>'
            }).join('');
          }
          list.onscroll=render;render();
          </script>""")
        data = self.snapshot()
        self.assertEqual(data, ['条目'+str(n) for n in range(64)])
        self.assertEqual(data.details['条目60']['preview'], '摘要60')
        progress = []
        partial = scan(self.dy, cancel=lambda:len(progress)>=2, progress=progress.append)
        self.assertEqual(partial, [])
        self.assertEqual(len(self.dy.host._recent_offsets), 64)
        self.assertEqual(self.page.evaluate('list.scrollTop'), 0)

    def test_delayed_rows_after_directory_closed(self):
        self.page.set_content("""<div class=conversation-list id=recent></div>
            <script>setTimeout(()=>recent.innerHTML='<div class=conversation-item><span class=nickname>已加载</span></div>',650)</script>""")
        data = self.snapshot()
        self.assertEqual(list(data), ['已加载'])
        self.assertFalse(data.recent_issue)

    def test_empty_and_failed_results_are_distinct(self):
        self.page.set_content('<div class=conversation-list><p>暂无会话</p></div>')
        data = self.snapshot()
        self.assertEqual(data, [])
        self.assertFalse(data.recent_issue)
        with patch('conversations.scan', side_effect=RuntimeError('WebView busy')):
            data = self.snapshot()
        self.assertEqual(data, [])
        self.assertTrue(data.recent_issue)

    def test_friend_rows_are_never_recent_even_next_to_editor(self):
        self.page.set_content("""<div role=dialog>私信
          <div class=friend-list><div style="width:190px"><img width=36 height=36>朋友甲</div>
            <div style="width:190px"><img width=36 height=36>朋友乙</div></div>
          <textarea style="margin-left:210px"></textarea></div>""")
        data = self.snapshot()
        self.assertEqual(data, [])
        self.assertTrue(data.recent_issue)

    def test_compact_titles_with_no_photo_and_zero_height_parent(self):
        self.page.set_content("""<div class="imContainer"><div class="conversationConversationListwrapper">
          <div class="conversationConversationItemwrapper"><span class="conversationConversationItemtitle">左侧</span>
          <div class="preview">私人内容</div></div></div>
          <div class="StackLayoutStackLayoutV2stackLayerLeaving"><div class="conversationConversationItemtitle">旧会话</div></div>
          <div data-message-server-id="1"><span class="conversationConversationItemtitle">消息</span></div></div>""")
        self.assertEqual(scan(self.dy), ['左侧'])

    def test_target_jumps_to_cached_page_and_rechecks_after_reorder(self):
        self.page.set_content("""<div class="conversation-list" style="width:270px;height:240px;overflow:auto">
          <div id=spacer style="height:4800px;position:relative"></div></div><script>
          const list=document.querySelector('.conversation-list');window.moves=0;window.shift=0;
          function paint(){
            const index=Math.floor(list.scrollTop/48);
            spacer.innerHTML=Array.from({length:Math.min(6,100-index)},(_,k)=>{
              const n=index+k;
              return '<div class="conversation-item" style="height:48px;position:absolute;top:'+(n*48)+'px">'+
                     '<span class=nickname>任务'+((n+shift)%100)+'</span></div>';
            }).join('');
          }
          list.onscroll=()=>{window.moves++;paint()};paint();
          </script>""")
        self.assertEqual(len(scan(self.dy)), 100)
        self.page.evaluate('moves=0')
        self.assertEqual(scan(self.dy, target='任务88'), ['任务88'])
        self.assertLess(self.page.evaluate('moves'), 6)
        self.assertTrue(self.page.get_by_text('任务88', exact=True).count())
        self.page.evaluate('shift=54;paint()')
        self.assertEqual(scan(self.dy, target='任务88'), ['任务88'])
        self.assertTrue(self.page.get_by_text('任务88', exact=True).count())
        self.page.set_content('<button data-e2e="login-button">登录</button>')
        self.assertEqual(probe(self.dy, False), ('out', None))
        self.assertFalse(self.dy.host._recent_offsets)

    def delayed_list(self):
        self.page.set_content("""<div class="imContainer"><div class=conversationConversationListwrapper>
          <div id=scrollArea style="width:270px;height:240px;overflow:auto">
            <div id=spacer style="height:1920px;position:relative"></div>
          </div></div></div><script>
          window.delay=0;window.clicked=0;window.resets=0;window.draws=0;window.shift=0;
          document.addEventListener('click',()=>clicked++);
          function paint(){
            const start=Math.floor(scrollArea.scrollTop/48);draws++;
            spacer.innerHTML=Array.from({length:Math.min(6,40-start)},(_,k)=>{
              const n=start+k;
              return '<div data-index="'+n+'" style="height:48px;position:absolute;top:'+(n*48)+'px">'+
                '<div class="conversationConversationItemwrapper">'+
                '<span class="conversationConversationItemtitle">远处'+((n+shift)%40)+'</span></div></div>';
            }).join('');
          }
          let timer;
          scrollArea.onscroll=()=>{if(scrollArea.scrollTop===0)resets++;
            clearTimeout(timer);timer=setTimeout(paint,delay)};
          paint();
          </script>""")

    def test_target_waits_for_delayed_virtual_render_without_reset(self):
        self.delayed_list()
        data = scan(self.dy)
        self.assertEqual(len(data), 40)
        self.page.wait_for_function('()=>spacer.innerText.includes("远处0")')
        self.page.evaluate('delay=340;resets=0;draws=0')
        self.assertEqual(scan(self.dy, True, target='远处28'), ['远处28'])
        self.assertEqual(self.page.evaluate('[resets,clicked]'), [0, 0])
        self.assertLessEqual(self.page.evaluate('draws'), 2)
        self.assertTrue(self.page.get_by_text('远处28',exact=True).count())

    def test_cold_target_waits_for_each_page_to_repaint(self):
        self.delayed_list()
        self.page.evaluate('delay=155')
        self.assertEqual(scan(self.dy, True, target='远处19'), ['远处19'])
        self.assertTrue(self.page.get_by_text('远处19',exact=True).count())
        self.assertEqual(self.page.evaluate('clicked'), 0)

    def test_cached_target_waits_for_sidebar_when_only_stub_is_ready(self):
        self.delayed_list()
        scan(self.dy)
        self.page.evaluate("""()=>{
           const list=document.getElementById('scrollArea');
           list.style.overflow='hidden';list.firstElementChild.style.height='240px';
           list.firstElementChild.innerHTML='<div class="conversationConversationItemwrapper">'+
               '<span class="conversationConversationItemtitle">临时</span></div>';
           setTimeout(()=>{list.style.overflow='auto';spacer.style.height='1920px';paint()},420);
        }""")
        self.assertEqual(scan(self.dy, True, target='远处31'), ['远处31'])
        self.assertTrue(self.page.get_by_text('远处31', exact=True).count())

    def test_cached_first_window_after_partial_or_delayed_initial_render(self):
        for state, delay in [('首行', 220), ('空列表', 1800)]:
            with self.subTest(state=state):
                self.page.goto('about:blank')
                self.delayed_list()
                self.dy.host._recent_offsets={'远处2':0}
                self.page.evaluate("""([delay,stub])=>{
                    spacer.replaceChildren(...(stub?[spacer.firstElementChild]:[]));
                    scrollArea.onscroll=()=>{window.prematureScroll=true};
                    setTimeout(()=>{paint();window.lastPaint=performance.now()},delay);
                }""", [delay, state=='首行'])
                self.assertEqual(scan(self.dy, True, target='远处2'), ['远处2'])
                self.assertFalse(self.page.evaluate('!!window.prematureScroll'))
                self.assertLess(self.page.evaluate('performance.now()-lastPaint'), 500)

    def test_immediate_lookup_after_reset_does_not_accept_stale_offscreen_row(self):
        self.delayed_list()
        self.page.evaluate("""()=>{
            scrollArea.scrollTop=scrollArea.scrollHeight;paint();delay=220;
            scrollArea.scrollTop=0;
        }""")
        self.dy.host._recent_offsets={'远处38':1680}
        self.assertEqual(scan(self.dy, True, target='远处38'), ['远处38'])
        self.page.wait_for_timeout(270)
        self.assertTrue(self.page.get_by_text('远处38',exact=True).count())
        self.assertGreater(self.page.evaluate('scrollArea.scrollTop'), 1500)

    def test_delayed_target_can_cancel_and_never_trusts_cached_title(self):
        self.delayed_list()
        scan(self.dy)
        self.page.wait_for_function('()=>spacer.innerText.includes("远处0")')
        self.page.evaluate('delay=700;resets=0')
        start = time.monotonic()
        target = scan(self.dy, True, target='远处28', cancel=lambda:time.monotonic()-start>.1)
        self.assertEqual(target, [])
        self.assertLess(time.monotonic()-start, .4)
        self.assertEqual(self.page.evaluate('[clicked,resets]'), [0, 0])

    def test_synced_remote_duplicate_never_returns_a_single_hit(self):
        self.delayed_list()
        self.page.evaluate("""()=>{const draw=paint;paint=()=>{draw();
          for(const n of document.querySelectorAll('[data-index="4"],[data-index="23"]'))
            n.querySelector('span').textContent='同名';
        };paint()}""")
        self.assertEqual(scan(self.dy).count('同名'), 2)
        with self.assertRaisesRegex(RuntimeError,'同名'):
            scan(self.dy, True, target='同名')
        self.assertEqual(self.page.evaluate('clicked'), 0)

    def test_interrupt_returns_from_friend_tab_before_opening_a_message(self):
        self.page.set_content(PANEL.replace('setTimeout(()=>friends.hidden=false,700)', 'friends.hidden=false'))
        checks = iter([False, True])
        self.assertIsNone(read_friends(self.dy, cancel=lambda:next(checks, True)))
        self.assertTrue(self.page.locator('#recent').is_visible())
        self.assertFalse(self.page.locator('#friends').is_visible())

    def test_cancel_during_loading_releases_control(self):
        self.page.set_content('<div class=conversation-list aria-busy=true></div>')
        start = time.monotonic()
        stop = lambda:time.monotonic()-start > .08
        with patch('accounts.read_friends', return_value=Friends(['已读好友'], 1)):
            state, data = probe(self.dy, True, cancel=stop)
        self.assertIsNone(data)
        self.assertLess(time.monotonic()-start, .48)


if __name__ == '__main__':
    unittest.main()
