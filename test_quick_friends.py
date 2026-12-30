"""Isolated DOM, network disabled. No real contact picker, account or chat."""
import quick_friends
from test_friend_sync import COMPACT, PANEL, LocalPageTests


class QuickFriendsTests(LocalPageTests):
    def setUp(self):
        super().setUp()
        self.roster=['用户'+str(i) for i in range(30)]

    def assert_safe(self):
        self.assertEqual(self.page.title(),'')
        self.assertFalse(self.page.locator('#selector').is_visible())

    def test_virtual_list_change_in_last_row(self):
        self.page.set_content(COMPACT)
        self.assertFalse(quick_friends.check(self.dy,self.roster))
        self.assert_safe()
        self.page.evaluate("""()=>{
          list.onscroll=()=>{
            paint();
            const n=list.querySelector('[data-index="29"] .componentsUserItemtitle');
            if(n)n.textContent='改了名字';
          };
        }""")
        self.assertTrue(quick_friends.check(self.dy,self.roster))
        self.assert_safe()

    def test_more_fewer_or_ambiguous_names_only_signal_a_recheck(self):
        self.page.set_content(COMPACT)
        self.assertTrue(quick_friends.check(self.dy,self.roster[:-1]))
        self.assertTrue(quick_friends.check(self.dy,self.roster+['另一个人']))
        self.assertFalse(quick_friends.check(self.dy,list(reversed(self.roster))))
        with_extra=self.roster[:-1]+['用户0']
        self.assertTrue(quick_friends.check(self.dy,with_extra))
        self.assert_safe()

    def test_large_roster_resumes_from_last_scan(self):
        self.page.set_content(COMPACT.replace('1920px','19200px').replace('30-start','300-start'))
        roster=['用户'+str(i) for i in range(300)]
        self.assertFalse(quick_friends.check(self.dy,roster,epoch=4))
        self.assertGreater(self.dy.host._quick_position[2],0)
        self.dy.host._quick_position=(4,300,290)
        roster[299]='旧备注'
        self.assertTrue(quick_friends.check(self.dy,roster,epoch=4))
        self.assert_safe()

    def test_avatar_path_change_and_epoch(self):
        self.page.set_content(COMPACT)
        self.page.evaluate("""()=>{
          window.asset='a';
          window.signature='1';
          const render=paint;
          list.onscroll=()=>{
            render();
            const row=list.querySelector('[data-index="11"]');
            if(row){
              const img=document.createElement('img');
              img.className='avatar';
              img.src='https://example.invalid/'+window.asset+'?sig='+window.signature;
              row.append(img);
            }
          };
          window.Image=function(){document.title='wrong'};
        }""")
        for asset,signature,epoch,expected in [('a',1,1,False),('a',2,1,False),
                ('b',3,1,True),('b',4,1,False),('c',5,2,False)]:
            self.page.evaluate('([a,s])=>{window.asset=a;window.signature=s}',[asset,signature])
            self.assertEqual(quick_friends.check(self.dy,self.roster,epoch=epoch),expected)
            self.assert_safe()

    def test_no_generic_navigation_no_draft_interference(self):
        self.page.set_content(PANEL)
        self.assertFalse(quick_friends.check(self.dy,[]))
        self.assertTrue(self.page.locator('#recent').is_visible())
        self.page.set_content(COMPACT.replace('<div class="LeftPanelHeaderheader">',
            '<textarea>草稿</textarea><div class="LeftPanelHeaderheader">'))
        self.assertFalse(quick_friends.check(self.dy,[]))
        self.assert_safe()
        self.page.evaluate('()=>selector.hidden=false')
        self.assertFalse(quick_friends.check(self.dy,[]))
        self.assertTrue(self.page.locator('#selector').is_visible())

    def test_cancel_delayed_chooser(self):
        self.page.set_content(COMPACT.replace("document.getElementById('selector').hidden=false",
            "setTimeout(()=>document.getElementById('selector').hidden=false,180)"))
        calls=iter([False,True])
        self.assertFalse(quick_friends.check(self.dy,[],lambda:next(calls,True)))
        self.page.wait_for_timeout(250)
        self.assert_safe()

    def test_user_owned_or_edited_dialog_must_stay_open(self):
        self.page.set_content(COMPACT.replace('<div class="componentsHeaderheader">',
            '<input value="正在输入"><div class="componentsHeaderheader">'))
        self.assertFalse(quick_friends.check(self.dy,[]))
        self.assertTrue(self.page.locator('#selector').is_visible())
        self.assertFalse(quick_friends.check(self.dy,[]))
        self.assertTrue(self.page.locator('#selector').is_visible())
        self.assertEqual(self.page.title(),'')
