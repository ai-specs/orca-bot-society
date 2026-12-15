"""只读比对导出包、独立取得的部署预期和实例正文。不会读取聊天或写入实例。"""
import argparse
import json
from pathlib import Path
import release


def compare(files, expected, observed):
    # 部署适配：三段原文，之后为独立保存的项目入口与平台附加内容。
    sections = ('SOUL.md', 'AGENTS.md', 'environment/orca.md')
    prefix = b''.join(files[name] + b'\n' for name in sections)
    if not expected.startswith(prefix):
        raise ValueError('部署预期与指定提交的三段正文或分隔不符')
    binding = expected[len(prefix):].split(b'\n', 1)[0]
    if not binding.strip().endswith(files['VERSION'].strip()):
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
    files = release.package(commit, role)
    release.verify(package_dir, files)
    expected = read_file(expected_path)
    observed = None
    if observed_path is not None:
        observed = read_file(observed_path)
        if expected_path.samefile(observed_path):
            raise ValueError('预期与读回不能是同一文件')
    return compare(files, expected, observed)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('commit')
    parser.add_argument('role', choices=release.ROLES)
    parser.add_argument('package_dir', type=Path)
    parser.add_argument('expected', type=Path)
    parser.add_argument('--observed', type=Path)
    args = parser.parse_args()
    try:
        result = inspect(args.commit, args.role, args.package_dir, args.expected, args.observed)
    except (ValueError, OSError, release.subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit({'一致': 0, '不一致': 1, '未验证': 2}[result['实例正文']])
