import unittest
from evidence import audit, FIELDS, unique
import readback


class Correlation(unittest.TestCase):
    def setUp(self):
        self.binding = {k: 'expected-' + k for k in FIELDS}
        self.reply = dict(self.binding, ref='r', kind='reply')

    def test_each_dimension(self):
        for field in FIELDS:
            with self.subTest(field=field):
                result = audit(self.binding, {'complete': True, 'events': [dict(self.reply, **{field:'wrong'})]})
                self.assertFalse(result['本次答复引用'])

    def test_partial_and_late(self):
        events = [dict(self.reply, ref='old', attempt='R1'), self.reply]
        events.extend(dict(self.reply, kind=k, ref=k) for k in ('quote','start','reminder','intervention'))
        result = audit(self.binding, {'complete':False, 'events':events})
        self.assertEqual(result['本次答复引用'], ['r'])
        self.assertEqual(result['其他尝试答复引用'], ['old'])
        self.assertEqual(len(result['其他事件引用']), 4)
        self.assertEqual(result['读取范围'], '不完整')
        self.assertEqual(result['接手、履行与自主接续'], '未验证')

    def test_invalid_and_absent(self):
        for rows in ([self.reply,self.reply], [{}], [dict(self.reply, kind='unknown')]):
            with self.assertRaises(ValueError):
                audit(self.binding, {'complete':True,'events':rows})
        with self.assertRaises(ValueError):
            unique([('a',1),('a',2)])
        self.assertFalse(audit(self.binding, {'complete':False,'events':[]})['本次答复引用'])

    def test_version_is_not_a_project_entry(self):
        files = {'SOUL.md':b'a','AGENTS.md':b'b','environment/orca.md':b'c','VERSION':b'abc123\n'}
        for suffix in (b'abc123',b'prefixabc123',b' abc123'):
            with self.assertRaises(ValueError):
                readback.compare(files,b'a\nb\nc\n'+suffix,None)
