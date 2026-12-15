"""只读比对导出包、独立取得的部署预期和实例正文。不会读取聊天或写入实例。"""
import argparse
import json
import subprocess
import re
from pathlib import Path
import release


LEGACY = '1fe6d42678ada476268ea590cf739c1f75429384eb537f6dde743edfc8b1e612'


def verified_source(commit, role, directory):
    if commit != LEGACY:
        files = release.package(commit, role)
        release.verify(directory, files)
        return files
    # Only audit the known first deployment. Never export a legacy package.
    if role != '问题伙伴':
        raise ValueError('首次接入记录只对应问题伙伴')
    paths = {'SOUL.md': '成员/问题伙伴/SOUL.md', 'bot.json': '成员/问题伙伴/bot.json',
             'AGENTS.md': 'AGENTS.md', '环境/Orca.md': '环境/Orca.md'}
    files = {name: release.git('show', f'{commit}:运行/{path}') for name, path in paths.items()}
    files['版本'] = (commit + '\n').encode()
    if directory.is_symlink() or not directory.is_dir() or (directory/'环境').is_symlink():
        raise ValueError('首次接入包位置无效')
    if {str(p.relative_to(directory)) for p in directory.rglob('*')} != set(files) | {'环境'}:
        raise ValueError('首次接入包文件集合不符')
    for name, content in files.items():
        if read_file(directory/name) != content:
            raise ValueError('首次接入包不符：' + name)
    files['VERSION'] = files.pop('版本')
    files['environment/orca.md'] = files.pop('环境/Orca.md')
    return files


def compare(files, expected, observed):
    # 部署适配：三段原文，之后为独立保存的项目入口与平台附加内容。
    sections = ('SOUL.md', 'AGENTS.md', 'environment/orca.md')
    prefix = b''.join(files[name] + b'\n' for name in sections)
    if not expected.startswith(prefix):
        raise ValueError('部署预期与指定提交的三段正文或分隔不符')
    binding = expected[len(prefix):].split(b'\n', 1)[0]
    version = files['VERSION'].strip()
    if not re.fullmatch(rb'\S[^\r\n]*[ \t]+' + re.escape(version), binding):
        raise ValueError('项目入口缺少对应版本')
    status = {'预期正文与发布包': '一致', '实例正文': '未验证', '新会话采用': '未验证'}
    if observed is None:
        return status
    status['实例正文'] = '一致' if observed == expected else '不一致'
    if observed != expected:
        start = 0
        for name in sections:
            end = start + len(files[name]) + 1
            if observed[start:end] != expected[start:end]:
                status['首个差异'] = name
                break
            start = end
        else:
            status['首个差异'] = '项目入口或平台附加内容'
    return status


def read_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('需要独立保存的普通文件')
    data = path.read_bytes()
    if not data.strip():
        raise ValueError('空文件不是读回证据')
    return data


def inspect(commit, role, package_dir, expected_path, observed_path=None):
    files = verified_source(commit, role, package_dir)
    expected = read_file(expected_path)
    observed = None
    if observed_path is not None:
        observed = read_file(observed_path)
        if expected_path.samefile(observed_path):
            raise ValueError('预期与读回不能是同一文件')
    return compare(files, expected, observed)


def bound_readback(home, binding, expected_path, package_dir, commit, role, read=None):
    """Read an independently selected instance, never locate one by name alone."""
    import observe
    read = read or observe.query
    if not home.is_absolute() or home.resolve(strict=True) != home or not home.is_dir():
        raise ValueError('实例目录必须是独立核实的绝对真实路径')
    if binding['name'] != '共事·'+role:
        raise ValueError('角色不匹配')
    observe.roster_check(binding, read)
    mirror = home/'bot.json'
    before = read_file(mirror)
    identity = json.loads(before, object_pairs_hook=observe.unique)
    if (identity.get('id'), identity.get('name'), identity.get('agent')) != (binding['member'],binding['name'],'codex'):
        raise ValueError('实例身份与独立绑定不一致')
    soul = home/'SOUL.md'
    body = read_file(soul)
    result = inspect(commit,role,package_dir,expected_path,soul)
    observe.roster_check(binding, read)
    if read_file(mirror)!=before or read_file(soul)!=body:
        raise ValueError('读回期间实例发生变化')
    result['实例身份']='前后两次名单与本机镜像相符'
    result['末尾换行差异'] = (body != read_file(expected_path) and body.rstrip(b'\n') == read_file(expected_path).rstrip(b'\n'))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('commit')
    parser.add_argument('role', choices=release.ROLES)
    parser.add_argument('package_dir', type=Path)
    parser.add_argument('expected', type=Path)
    parser.add_argument('--observed', type=Path)
    parser.add_argument('--home', type=Path)
    parser.add_argument('--binding', type=Path)
    args = parser.parse_args()
    try:
        if args.home or args.binding:
            if not args.home or not args.binding or args.observed:
                parser.error('--home 与 --binding 须同时提供且不能与 --observed 混用')
            import observe
            binding = json.loads(read_file(args.binding), object_pairs_hook=observe.unique)
            result = bound_readback(args.home, binding, args.expected, args.package_dir, args.commit, args.role)
        else:
            result = inspect(args.commit, args.role, args.package_dir, args.expected, args.observed)
            result['实例身份']='未验证'
        result.update({'核对提交': args.commit, '角色': args.role})
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit({'一致': 0, '不一致': 1, '未验证': 2}[result['实例正文']])
