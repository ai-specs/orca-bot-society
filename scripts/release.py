"""从本仓库的完整提交导出单成员只读版本。只创建新目录，不接触 Orca。"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ROLES = {'问题伙伴': 'problem-partner', '交付架构师': 'delivery-architect', '实践探索者': 'explorer'}


def git(*args):
    return subprocess.check_output(['git', '-C', ROOT, *args])


def package(commit, role):
    if not re.fullmatch('[0-9a-f]+', commit) or role not in ROLES:
        raise ValueError('要求完整提交标识和已定义的角色')
    if git('rev-parse', '--verify', commit + '^{commit}').decode().strip() != commit:
        raise ValueError('不是完整提交标识')
    files = {}
    for name in ('AGENTS.md', 'environment/orca.md', 'SOUL.md', 'bot.json'):
        path = 'runtime/' + (f'members/{ROLES[role]}/' if name in ('SOUL.md', 'bot.json') else '') + name
        if not git('ls-tree', commit, '--', path).startswith(b'100644 blob '):
            raise ValueError('缺少普通文件：' + path)
        files[name] = git('show', commit + ':' + path)
    for name, data in files.items():
        if not data.decode('utf-8').strip():
            raise ValueError('发布内容为空：' + name)
    config = json.loads(files['bot.json'])
    if config != {'name': '共事·' + role, 'agent': 'codex'} or not files['SOUL.md'].decode().startswith('# ' + config['name'] + '\n'):
        raise ValueError('定义与角色不一致')
    files['VERSION'] = (commit + '\n').encode()
    return files


def changes(before, after, role):
    """仅比较成员实际取得的源文件，不把提交变化解释为部署指令。"""
    old = package(before, role)
    new = package(after, role)
    return sorted(name for name in old.keys() | new.keys()
                  if name != 'VERSION' and old.get(name) != new.get(name))


def verify(dest, files):
    expected = set(files) | {'environment'}
    if dest.is_symlink() or not dest.is_dir():
        raise ValueError('版本目录无效')
    for folder in (dest, dest/'environment'):
        if folder.is_symlink() or not folder.is_dir() or folder.stat().st_mode & 0o222:
            raise ValueError('目录并非只读或是链接')
    if {str(p.relative_to(dest)) for p in dest.rglob('*')} != expected:
        raise ValueError('文件集合有差异')
    for name, data in files.items():
        path = dest/name
        if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o222 or path.read_bytes() != data:
            raise ValueError('内容或权限不符：' + name)


def export(dest, files):
    dest.mkdir(mode=0o700)
    (dest/'environment').mkdir(mode=0o700)
    for name, data in files.items():
        path = dest/name
        with path.open('xb') as stream:
            stream.write(data)
        path.chmod(0o400)
    (dest/'environment').chmod(0o500)
    dest.chmod(0o500)
    verify(dest, files)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('动作', choices=['导出', '核对', '比较'])
    parser.add_argument('提交')
    parser.add_argument('角色', choices=ROLES)
    parser.add_argument('目标', help='导出或核对的目录；比较时为另一完整提交')
    args = parser.parse_args()
    os.umask(0o077)
    if args.动作 == '比较':
        result = changes(args.提交, args.目标, args.角色)
        print(json.dumps({'角色': args.角色, '原提交': args.提交, '目标提交': args.目标,
                          '包内源文件变化': result}, ensure_ascii=False))
    else:
        action = export if args.动作 == '导出' else verify
        action(Path(args.目标), package(args.提交, args.角色))
        print(args.动作, args.角色, args.提交, '通过')
