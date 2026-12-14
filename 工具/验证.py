"""在临时 Git 仓库验证发布；不用本机 Bot、账号或项目资料。"""
import shutil
import tempfile
import unittest
from pathlib import Path
import 发布 as app


class Release(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, app, 'ROOT', app.ROOT)
        self.work = Path(tmp.name)
        shutil.copytree(app.ROOT/'运行', self.work/'运行')
        app.ROOT = self.work
        app.git('init', '-q')
        self.a = self.commit()
        self.dest = self.work/'版本甲'
        self.files = app.package(self.a, '问题伙伴')
        app.export(self.dest, self.files)

    def commit(self):
        app.git('add', '运行')
        app.git('-c', 'user.name=test', '-c', 'user.email=test@example.invalid', 'commit', '--no-gpg-sign', '-qm', 'test')
        return app.git('rev-parse', 'HEAD').decode().strip()

    def test_isolation(self):
        for role in app.ROLES:
            files = app.package(self.a, role)
            self.assertEqual(set(files), {'版本','AGENTS.md','SOUL.md','环境/Orca.md','bot.json'})
            self.assertIn(role, files['SOUL.md'].decode().splitlines()[0])
        with self.assertRaises(ValueError):
            app.verify(self.dest, app.package(self.a, '交付架构师'))
        with self.assertRaises(ValueError):
            app.package(self.a[:8], '问题伙伴')

    def test_update_recovery(self):
        (self.work/'运行/AGENTS.md').write_text('第二版')
        self.assertEqual(self.files, app.package(self.a, '问题伙伴'))
        b = app.package(self.commit(), '问题伙伴')
        with self.assertRaises(FileExistsError):
            app.export(self.dest, b)
        with self.assertRaises(ValueError):
            app.verify(self.dest, b)
        app.export(self.work/'版本乙', b)
        app.export(self.work/'恢复', app.package(self.a, '问题伙伴'))
        app.verify(self.work/'恢复', self.files)
        app.verify(self.dest, self.files)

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
        soul.symlink_to(self.work/'运行/成员/问题伙伴/SOUL.md')
        self.dest.chmod(0o500)
        with self.assertRaises(ValueError):
            app.verify(self.dest, self.files)


if __name__ == '__main__':
    unittest.main()
