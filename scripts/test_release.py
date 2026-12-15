"""在临时 Git 仓库验证发布；不用本机 Bot、账号或项目资料。"""
import shutil
import tempfile
import unittest
from pathlib import Path
import release as app


class Release(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, app, 'ROOT', app.ROOT)
        self.work = Path(tmp.name)
        shutil.copytree(app.ROOT/'runtime', self.work/'runtime')
        app.ROOT = self.work
        app.git('init', '-q')
        self.a = self.commit()
        self.dest = self.work/'release-a'
        self.files = app.package(self.a, '问题伙伴')
        app.export(self.dest, self.files)

    def commit(self):
        app.git('add', 'runtime')
        app.git('-c', 'user.name=test', '-c', 'user.email=test@example.invalid', 'commit', '--no-gpg-sign', '-qm', 'test')
        return app.git('rev-parse', 'HEAD').decode().strip()

    def test_isolation(self):
        for role in app.ROLES:
            files = app.package(self.a, role)
            self.assertEqual(set(files), {'VERSION','AGENTS.md','SOUL.md','environment/orca.md','bot.json'})
            self.assertIn(role, files['SOUL.md'].decode().splitlines()[0])
        with self.assertRaises(ValueError):
            app.verify(self.dest, app.package(self.a, '交付架构师'))
        with self.assertRaises(ValueError):
            app.package(self.a[:8], '问题伙伴')

    def test_update_recovery(self):
        (self.work/'runtime/AGENTS.md').write_text('第二版')
        self.assertEqual(self.files, app.package(self.a, '问题伙伴'))
        b = app.package(self.commit(), '问题伙伴')
        with self.assertRaises(FileExistsError):
            app.export(self.dest, b)
        with self.assertRaises(ValueError):
            app.verify(self.dest, b)
        app.export(self.work/'release-b', b)
        app.export(self.work/'restored', app.package(self.a, '问题伙伴'))
        app.verify(self.work/'restored', self.files)
        app.verify(self.dest, self.files)

    def test_maintenance_is_not_a_runtime_update(self):
        (self.work/'notes.md').write_text('仅维护者阅读')
        app.git('add', 'notes.md')
        b = self.commit()
        self.assertNotEqual(self.a, b)
        for role in app.ROLES:
            self.assertEqual(app.changes(self.a, b, role), [])
        # 内容相同也不把甲伪装成乙。
        with self.assertRaises(ValueError):
            app.verify(self.dest, app.package(b, '问题伙伴'))

    def test_shared_environment_changes_without_role_edit(self):
        env = self.work/'runtime/environment/orca.md'
        original = env.read_bytes()
        env.write_text('修正摘要的观察范围')
        b = self.commit()
        for role in app.ROLES:
            self.assertEqual(app.changes(self.a, b, role), ['environment/orca.md'])
        env.write_bytes(original)
        restored = self.commit()
        self.assertNotEqual(self.a, restored)
        self.assertEqual(app.changes(self.a, restored, '问题伙伴'), [])
        self.assertEqual(app.changes(b, restored, '问题伙伴'), ['environment/orca.md'])

    def test_role_scope_and_shared_entry(self):
        with (self.work/'runtime/members/delivery-architect/SOUL.md').open('a') as f:
            f.write('仅此角色变化')
        (self.work/'runtime/AGENTS.md').write_text('共同入口变化')
        b = self.commit()
        self.assertEqual(app.changes(self.a, b, '问题伙伴'), ['AGENTS.md'])
        self.assertEqual(app.changes(self.a, b, '交付架构师'), ['AGENTS.md', 'SOUL.md'])

    def test_invalid_release_is_not_unchanged(self):
        (self.work/'runtime/members/problem-partner/bot.json').write_text('{}')
        b = self.commit()
        with self.assertRaises(ValueError):
            app.changes(self.a, b, '问题伙伴')

    def test_missing_and_extra_files(self):
        self.dest.chmod(0o700)
        extra = self.dest/'answers'
        extra.write_text('不得进入成员包')
        self.dest.chmod(0o500)
        with self.assertRaises(ValueError):
            app.verify(self.dest, self.files)
        self.dest.chmod(0o700)
        extra.unlink()
        (self.dest/'SOUL.md').unlink()
        self.dest.chmod(0o500)
        with self.assertRaises(ValueError):
            app.verify(self.dest, self.files)
        self.assertFalse((self.dest/'SOUL.md').exists())

    def test_blank_environment(self):
        (self.work/'runtime/environment/orca.md').write_text('   ')
        with self.assertRaises(ValueError):
            app.package(self.commit(), '问题伙伴')

    def test_drift(self):
        soul = self.dest/'SOUL.md'
        soul.chmod(0o600)
        with self.assertRaises(ValueError):
            app.verify(self.dest, self.files)
        soul.write_text('未批准')
        soul.chmod(0o400)
        with self.assertRaises(ValueError):
            app.verify(self.dest, self.files)
        self.dest.chmod(0o700)
        soul.unlink()
        soul.symlink_to(self.work/'runtime/members/problem-partner/SOUL.md')
        self.dest.chmod(0o500)
        with self.assertRaises(ValueError):
            app.verify(self.dest, self.files)


if __name__ == '__main__':
    unittest.main()
