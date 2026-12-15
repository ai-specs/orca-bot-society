import tempfile
import unittest
from pathlib import Path
import readback
import release


class Readback(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.commit = release.git('rev-parse', 'HEAD').decode().strip()
        self.role = '问题伙伴'
        self.files = release.package(self.commit, self.role)
        self.bundle = root/'bundle'
        release.export(self.bundle, self.files)
        self.expected = root/'expected'
        self.observed = root/'observed'
        self.data = b'\n'.join(self.files[k] for k in ('SOUL.md','AGENTS.md','environment/orca.md')) + b'\nproject: demo ' + self.files['VERSION'] + b'platform limits\n'
        self.expected.write_bytes(self.data)

    def check(self, source=None):
        return readback.inspect(self.commit, self.role, self.bundle, self.expected, source)

    def test_missing_is_unknown(self):
        self.assertEqual(self.check()['实例正文'], '未验证')

    def test_equal_is_not_adoption(self):
        self.observed.write_bytes(self.data)
        result = self.check(self.observed)
        self.assertEqual(result['实例正文'], '一致')
        self.assertEqual(result['新会话采用'], '未验证')

    def test_drift(self):
        for name in ('SOUL.md','AGENTS.md','environment/orca.md'):
            self.observed.write_bytes(self.data.replace(self.files[name], b'changed'))
            self.assertEqual(self.check(self.observed)['首个差异'], name)
        self.observed.write_bytes(self.data[:-1])
        self.assertEqual(self.check(self.observed)['实例正文'], '不一致')

    def test_bad_expected(self):
        for marker in (self.files['VERSION'], self.files['SOUL.md']):
            self.expected.write_bytes(self.data.replace(marker,b'wrong'))
            with self.assertRaises(ValueError):
                self.check()

    def test_self_comparison(self):
        with self.assertRaises(ValueError):
            self.check(self.expected)
        self.observed.write_bytes(b'')
        with self.assertRaises(ValueError):
            self.check(self.observed)



    def test_binding(self):
        import json
        home = (self.expected.parent/'instance').resolve()
        home.mkdir()
        b=dict(name='共事·问题伙伴',member='m',runtime='r')
        obj=dict(id='m',name=b['name'],agent='codex')
        (home/'bot.json').write_text(json.dumps(obj))
        soul=home/'SOUL.md'
        soul.write_bytes(self.data)
        def read(*args):
            return dict(ok=True,_meta=dict(runtimeId='r'),result=dict(bots=[obj],unreachable=[]))
        def check():
            return readback.bound_readback(home,b,self.expected,self.bundle,self.commit,self.role,read)
        self.assertEqual(check()['实例正文'],'一致')
        soul.write_bytes(self.data.rstrip(b'\n'))
        self.assertTrue(check()['末尾换行差异'])
        (home/'bot.json').write_text(json.dumps(dict(obj,id='other')))
        with self.assertRaises(ValueError):check()
