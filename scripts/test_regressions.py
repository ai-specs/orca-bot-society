"""Local counterexamples derived from historical observations, not live Bot runs."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import observe
import project


class GroupReadback(unittest.TestCase):
    def setUp(self):
        self.binding = dict(project='P',runtime='L',group='G',request='new',member='M',
                            session='bot-group-member-S',name='N')
        self.header = 'You are responding in the shared group "G" as "N".\n'
        self.marker = 'Original human instruction (room message new):'
        self.other = self.marker.replace('new','old')
        self.history = '<quoted_room_history>\n'+self.other+'\n</quoted_room_history>\n'
        self.calls = 0
        self.changed = False

    def read(self, *args):
        if args[1]=='list':
            self.calls += 1
            who='other' if self.changed and self.calls>1 else 'M'
            value=dict(bots=[dict(id=who,name='N',agent='codex')],unreachable=[])
        elif args[1]=='chats':
            value=dict(bot=dict(id='M'),chats=[dict(id=self.binding['session'])])
        else:
            value=dict(orcaSessionId=self.binding['session'],limited=True,entries=self.rows)
        return dict(ok=True,_meta=dict(runtimeId='L'),result=value)

    def check(self, prompt, *extra):
        self.rows=[dict(role='user',text=self.header+prompt), *extra]
        return observe.observe(self.binding,self.read)

    def test_only_current_reply(self):
        result=self.check(self.history+self.marker,dict(role='assistant',kind='message',text='private reply'),
                          dict(role='user',text=self.header+self.other),dict(role='assistant',text='later'))
        self.assertTrue(result['limited'])
        self.assertEqual(len(result['candidate_turns'][0]),1)
        self.assertNotIn('private reply',str(result))
        self.assertIsNone(result['delivery'])

    def test_no_false_positive(self):
        for prompt in [self.history+self.other,self.marker+'\n'+self.history+self.marker,
                       self.history.replace('</quoted_room_history>','')+self.marker,
                       self.marker+'\n  '+self.other]:
            with self.subTest(prompt=prompt):
                self.assertFalse(self.check(prompt,dict(role='assistant',text='reply'))['input_observed'])

    def test_silent_or_status_only(self):
        result=self.check(self.marker,dict(role='assistant',text='NO_REPLY'),
                          dict(role='assistant',kind='status',text='done'))
        self.assertTrue(result['input_observed'])
        self.assertFalse(result['reply_observed'])
        self.assertFalse(result['absence_proven'])

    def test_replaced_after_read(self):
        self.changed=True
        with self.assertRaises(ValueError):self.check(self.marker)


class Replay(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.binding=dict(project='P',member='M',allow=['prepare','resolve','status'])
        self.data=dict(attempt='a',target='group',before='v1',expected='v2')

    def act(self, action, **changes):
        return project.run(self.root,self.binding,action,dict(self.data,**changes))

    def test_relabel_does_not_replay(self):
        self.act('prepare')
        self.act('resolve',state='applied',evidence='receipt')
        with self.assertRaises(ValueError):self.act('prepare',attempt='b')
        with self.assertRaises(ValueError):self.act('prepare',attempt='c',before='v2')
        self.assertEqual(self.act('prepare',attempt='d',before='v2',expected='v3'),'unknown')

    def test_excluded_can_retry(self):
        self.act('prepare')
        self.act('resolve',state='excluded',evidence='not-applied')
        self.assertEqual(self.act('prepare',attempt='b'),'unknown')

    def test_interrupted_before_replace(self):
        with patch('project.os.replace',side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):self.act('prepare')
        with self.assertRaises(FileExistsError):self.act('prepare',attempt='b')

    def test_lost_receipt_after_replace(self):
        with patch('project.os.fsync',side_effect=[None,OSError('interrupted')]):
            with self.assertRaises(OSError):self.act('prepare')
        self.assertEqual(self.act('status')['state'],'unknown')
        with self.assertRaises(ValueError):self.act('prepare',attempt='b')
