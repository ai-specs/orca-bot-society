"""在项目侧离线检查观察记录的对应关系，不读取聊天、不调度、不替人验收。"""
import argparse
import json
from pathlib import Path


FIELDS = ('project', 'runtime', 'group', 'request', 'attempt', 'member', 'session')


def text(obj, field):
    value = obj.get(field) if isinstance(obj, dict) else None
    if not isinstance(value, str) or not value.strip() or value.strip() != value:
        raise ValueError('缺失或含混的字段：' + field)
    return value


def audit(binding, capture):
    target = tuple(text(binding, k) for k in FIELDS)
    if not isinstance(capture, dict) or type(capture.get('complete')) is not bool or not isinstance(capture.get('events'), list):
        raise ValueError('需明确读取范围和事件列表')
    matched, late, other = [], [], []
    seen = set()
    for event in capture['events']:
        key = tuple(text(event, k) for k in FIELDS)
        ref = text(event, 'ref')
        if ref in seen:
            raise ValueError('事件引用重复')
        seen.add(ref)
        kind = text(event, 'kind')
        if kind not in ('reply', 'quote', 'start', 'reminder', 'intervention'):
            raise ValueError('无法辨认的事件类型')
        if kind == 'reply' and key == target:
            matched.append(ref)
        elif kind == 'reply' and key[:4] == target[:4] and key[4] != target[4] and key[5:] == target[5:]:
            late.append(ref)
        else:
            other.append(ref)
    return {'读取范围': '声明完整' if capture['complete'] else '不完整',
            '本次答复引用': matched, '其他尝试答复引用': late, '其他事件引用': other,
            '接手、履行与自主接续': '未验证'}


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('重复字段')
    return dict(pairs)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binding', type=Path)
    parser.add_argument('capture', type=Path)
    args = parser.parse_args()
    try:
        result = audit(*(json.loads(p.read_text(encoding='utf-8'), object_pairs_hook=unique)
                         for p in (args.binding, args.capture)))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(0 if result['本次答复引用'] else 1)
