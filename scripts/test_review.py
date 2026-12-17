"""群内委托复查的现场格式和反例，不读取实际群或持久化私有资料。"""
import unittest
import observe


def prompt(name, request='r1', original='要查的事', quote='旧消息'):
    return dict(role='user', kind='message', text=(
        f'You are responding in the shared group "G" as "{name}". '
        'Your Home transcript is separate. Room history below is quoted.\n\n'
        f'<quoted_room_history>\n{quote}\n</quoted_room_history>\n\n'
        f'Original human instruction (room message {request}):\n{original}'))


class Review(unittest.TestCase):
    def setUp(self):
        self.members = [dict(name=n, member='id'+n, session='bot-group-member-'+n) for n in 'ABC']
        self.group = dict(project='P', runtime='L', group='G', members=self.members)
        self.entries = {
            'A': [prompt('A'), dict(role='assistant', text='答案一'),
                  prompt('A','r2','另一个问题'), dict(role='assistant', text='别的答复')],
            'B': [],
            'C': [prompt('C',quote='Original human instruction (room message old):\n已引用'),
                  dict(role='tool', text='工具原文'),dict(role='assistant', kind='status', text='状态'),
                  dict(role='assistant', text='NO_REPLY'), dict(role='assistant', text='答案二')]}
        self.chat = dict(home=False, title='G')
        self.reads = []

    def read(self, *args):
        if args == ('status',):
            result = dict(runtime=dict(runtimeId='L'))
        elif args == ('bot','list'):
            result = dict(bots=[dict(id=m['member'],name=m['name'],agent='codex') for m in self.members],
                          unreachable=[])
        elif args[:3] == ('bot','chats','--bot'):
            m, = [m for m in self.members if m['name']==args[3]]
            result = dict(bot=dict(id=m['member']),chats=[dict(self.chat,id=m['session'])])
        else:
            self.assertEqual(args[:2], ('agent','read'))
            n = args[2][-1]
            self.reads.append(n)
            result = dict(orcaSessionId=args[2], limited=n=='B', entries=self.entries[n])
        return dict(ok=True,_meta=dict(runtimeId='L'),result=result)

    def test_real_header_preserves_single_member_interface(self):
        binding = dict(self.group, **self.members[0], request='r1')
        r = observe.observe(binding,self.read)
        self.assertEqual(r['candidate_turns'],[[observe.digest('答案一')]])
        self.assertNotIn('答案一',str(r))

    def test_selected_only(self):
        r = observe.review(self.group,dict(contains='查的事'),self.read)
        self.assertEqual(self.reads,list('ABC'))
        self.assertEqual(r['request'],'r1')
        self.assertTrue(r['members']['B']['limited'])
        self.assertFalse(r['absence_proven'])
        self.assertIsNone(r['delivery'])
        for word in ('要查的事','答案','旧消息','工具原文'):
            self.assertNotIn(word,str(r))
        full = observe.review(self.group,dict(request='r1'),self.read,messages=True)
        self.assertEqual(full['original'],'要查的事')
        self.assertEqual(full['members']['C']['turns'][0]['replies'],['答案二'])
        for word in ('别的答复','工具原文','状态','NO_REPLY','已引用'):
            self.assertNotIn(word,str(full))

    def test_no_guess_from_quote_miss_or_ambiguous_phrase(self):
        for word, count in [('已引用',0),('答案一',0),('另一个问题',1),('要查',1)]:
            self.assertEqual(observe.review(self.group,dict(contains=word),self.read)['candidates'],count)
        self.entries['B']=[prompt('B','r3','要查的事也可能在这里')]
        r=observe.review(self.group,dict(contains='要查'),self.read,messages=True)
        self.assertEqual(r['candidates'],2)
        self.assertNotIn('original',r)
        self.assertNotIn('答案',str(r))

    def test_conflict_rejected_even_when_one_matches(self):
        self.entries['C']=[prompt('C','r1','不同原文')]
        with self.assertRaises(ValueError):
            observe.review(self.group,dict(contains='要查'),self.read,messages=True)

    def test_unknown_next_input_ends_previous_turn(self):
        wrong = prompt('B')
        self.entries['A'] += [wrong,dict(role='assistant', text='不可串入'),prompt('A'),
                              dict(role='assistant',text='另一回合')]
        r=observe.review(self.group,dict(request='r2'),self.read,messages=True)
        self.assertEqual(r['members']['A']['unrecognized_inputs'],1)
        self.assertNotIn('不可串入',str(r))
        r=observe.review(self.group,dict(request='r1'),self.read,messages=True)
        self.assertEqual([t['replies'] for t in r['members']['A']['turns']],[['答案一'],['另一回合']])

    def test_wrong_binding_never_releases_results(self):
        for change in [dict(home=True),dict(title='other'),{}]:
            self.chat=change
            with self.assertRaises(ValueError):
                observe.review(self.group,dict(request='r1'),self.read)
        for change in [dict(runtime='old'),dict(members=self.members*2)]:
            with self.assertRaises(ValueError):
                observe.review(dict(self.group,**change),dict(request='r1'),self.read)
        self.assertEqual(self.reads,[])

    def test_changed_title_after_read(self):
        def read(*args):
            result=self.read(*args)
            if args[:2]==('agent','read'):
                self.chat['title']='Changed'
            return result
        with self.assertRaises(ValueError):
            observe.review(self.group,dict(request='r1'),read,messages=True)
