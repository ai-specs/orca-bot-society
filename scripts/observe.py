"""Read only the pinned Orca member and session; no conversation text by default."""
import argparse
import hashlib
import json
import os
import re
from datetime import datetime, timezone
import subprocess
from pathlib import Path
from evidence import text, unique


def query(*args):
    cli = os.environ['ORCA_CLI_COMMAND']
    data = subprocess.check_output([cli, *args, '--environment', 'local', '--json'], timeout=25)
    return json.loads(data, object_pairs_hook=unique)


def result(response, runtime):
    if response.get('ok') is not True or response.get('_meta', {}).get('runtimeId') != runtime:
        raise ValueError('运行环境不符或命令失败')
    return response['result']


def roster_check(binding, read):
    runtime, member, name = (text(binding,k) for k in ('runtime','member','name'))
    roster = result(read('bot','list'), runtime)
    matches = [b for b in roster['bots'] if b['id']==member or b['name'].strip().casefold()==name.casefold()]
    if roster.get('unreachable') != [] or len(matches)!=1 or (matches[0]['id'], matches[0]['name'], matches[0]['agent']) != (member,name,'codex'):
        raise ValueError('实例不唯一或不匹配')


def check_binding(binding, read=query):
    runtime, member, name, session = (text(binding,k) for k in ('runtime','member','name','session'))
    roster_check(binding, read)
    response = result(read('bot','chats','--bot',name), runtime)
    owner = response['bot']
    if isinstance(owner, str):
        if owner != name:
            raise ValueError('会话所属名称不符')
        # Orca may echo only a name. Confirm the instance again before any read.
        roster_check(binding, read)
    elif not isinstance(owner,dict) or owner.get('id')!=member or owner.get('name',name)!=name:
        raise ValueError('会话所属实例不符')
    matches = [c for c in response['chats'] if c.get('id')==session]
    if len(matches)!=1 or matches[0].get('closed'):
        raise ValueError('会话无法唯一确认或已关闭')
    return matches[0]


def diagnose(binding, read=query):
    previous = text(binding,'runtime')
    status = read('status')
    current = text(status['_meta'],'runtimeId')
    if result(status,current)['runtime']['runtimeId'] != current:
        raise ValueError('状态与响应标识不同')
    report = {'运行期变化':current!=previous,'允许自动改绑':False,'实例和会话':'未核对'}
    # A changed runtime is not permission to query a new target.
    if current == previous:
        check_binding(binding,read)
        report['实例和会话']='与指定记录相符'
    return report


def parse_input(body, group, name):
    """Return (request, original text), never an instruction from quoted history."""
    if not isinstance(body, str):
        return None
    header = f'You are responding in the shared group "{group}" as "{name}".'
    first, _, tail = body.partition('\n')
    # Orca also puts its room protocol on the same line as the identity.
    if first != header and not first.startswith(header + ' Your Home transcript is separate.'):
        return None
    opening, closing = '<quoted_room_history>', '</quoted_room_history>'
    if opening in body or closing in body:
        if body.count(opening) != 1 or body.count(closing) != 1:
            return None
        prefix, _, rest = body.partition(opening)
        quoted, end, tail = rest.partition(closing)
        if (not end or not prefix.endswith('\n') or not quoted.startswith('\n')
                or not quoted.endswith('\n') or not tail.startswith('\n')
                or 'Original human instruction' in prefix):
            return None
    marker = 'Original human instruction (room message '
    if marker in first or tail.count(marker) != 1:
        return None
    match = re.search(r'^Original human instruction \(room message ([^\s()]+)\):(?:\n|\Z)', tail, re.M)
    if match:
        return match[1], tail[match.end():]


def member_history(binding, read, *, strict=False):
    runtime, group, name, session = (text(binding, k) for k in ('runtime','group','name','session'))
    if not re.fullmatch(r'bot-group-member-\S+', session) or any(
            ch in v for v in (group, name) for ch in '\r\n"'):
        raise ValueError('需要明确的群及成员会话')

    def check():
        chat = check_binding(binding, read)
        if strict and ('title' not in chat or 'home' not in chat):
            raise ValueError('无法确认群会话属性')
        if chat.get('home', False) is not False or chat.get('title', group) != group:
            raise ValueError('不是指定群的成员会话')

    check()
    history = result(read('agent','read',session,'--limit','100'), runtime)
    if (history.get('orcaSessionId') != session or type(history.get('limited')) is not bool
            or not isinstance(history.get('entries'), list)):
        raise ValueError('读回来源或范围不明')
    check()
    return history


def turns(history, group, name):
    found, skipped = [], 0
    current = None
    for pos, row in enumerate(history['entries'], 1):
        if not isinstance(row, dict) or not isinstance(row.get('role'), str):
            current = None
            skipped += 1
            continue
        body = row.get('text')
        if row.get('role') == 'user':
            current = None
            parsed = parse_input(body, group, name) if row.get('kind') in (None, 'message') else None
            if parsed is None:
                skipped += 1
                continue
            request, original = parsed
            current = dict(request=request, original=original, position=pos, replies=[], other_events=0)
            found.append(current)
        elif current is not None:
            if (row.get('role') == 'assistant' and row.get('kind') in (None, 'message')
                    and isinstance(body, str) and body.strip() not in ('', 'NO_REPLY')):
                current['replies'].append(body)
            else:
                current['other_events'] += 1
    return found, skipped


def digest(body):
    return hashlib.sha256(body.encode()).hexdigest()


def observe(binding, read=query):
    project, request, group, name = (text(binding, k) for k in ('project','request','group','name'))
    history = member_history(binding, read)
    found, _ = turns(history, group, name)
    candidates = [[digest(body) for body in turn['replies']]
                  for turn in found if turn['request'] == request]
    return {'project':project,'request':request,'limited':history['limited'],'candidate_turns':candidates,
            'attempt':None,'delivery':None,'adoption':None,
            'input_observed':bool(candidates), 'reply_observed':any(candidates),
            'absence_proven':False}


def review(binding, selector, read=query, *, messages=False):
    """One on-demand read per bound member. No dispatch, retries or persistence."""
    project, runtime, group = (text(binding, k) for k in ('project', 'runtime', 'group'))
    members = binding.get('members')
    if (not isinstance(members, list) or not members or any(
            len({text(m, key) for m in members}) != len(members) for key in ('member','name','session'))):
        raise ValueError('成员、实例和会话须分别唯一')
    if not isinstance(selector, dict) or set(selector) not in ({'request'}, {'contains'}):
        raise ValueError('仅指定一项：request 或 contains')
    key, = selector
    value = text(selector, key)
    status = read('status')
    if result(status, runtime)['runtime']['runtimeId'] != runtime:
        raise ValueError('运行期已变化，需重新核对绑定')
    observed, matches = {}, set()
    for m in members:
        name = m['name']
        history = member_history(dict(m, runtime=runtime, group=group), read, strict=True)
        found, skipped = turns(history, group, name)
        observed[name] = dict(limited=history['limited'], entries=len(history['entries']),
                              unrecognized_inputs=skipped, turns=found,
                              observed_at=datetime.now(timezone.utc).isoformat())
        for t in found:
            if ((key == 'request' and value == t['request']) or
                    (key == 'contains' and value in t['original'])):
                matches.add(t['request'])
    report = dict(project=project, group=group, source='orca agent read', members=observed,
                  candidates=len(matches), delivery=None, absence_proven=False)
    # Don't expose text or other request IDs on a miss or ambiguous lookup.
    selected = next(iter(matches)) if len(matches) == 1 else None
    originals = {t['original'] for item in observed.values() for t in item['turns']
                 if t['request'] == selected}
    if selected and (len(originals) != 1 or not next(iter(originals)).strip()):
        raise ValueError('同一请求的原文有冲突或缺失')
    if selected:
        report['request'] = selected
        original, = originals
        report['original_sha256'] = digest(original)
        if messages:
            report['original'] = original
    for item in observed.values():
        subset = []
        for t in item['turns']:
            if t['request'] == selected:
                item_ref = dict(position=t['position'], other_events=t['other_events'],
                                reply_sha256=[digest(body) for body in t['replies']])
                if messages:
                    item_ref['replies'] = t['replies']
                subset.append(item_ref)
        item['turns'] = subset
    return report


def continuity(wait, event):
    for k in ('project','runtime','group','request','attempt','member','session','trigger'):
        if text(wait,k)!=text(event,k):
            return '关联不符'
    if not (type(wait.get('from')) is int and type(wait.get('until')) is int and wait['from']<wait['until']):
        raise ValueError('等待范围无效')
    stamps = [event.get(k) for k in ('received','started','checked','decided')]
    if any(type(t) is not int for t in stamps):
        return '缺少接续依据'
    if stamps!=sorted(stamps) or stamps[0]<wait['from']:
        return '时序不符'
    refs = [text(event,k) for k in ('receipt','turn','observation','decision')]
    if len(set(refs))!=4 or refs[1]==text(wait,'previous_turn'):
        return '引用不独立或不是新回合'
    if event.get('prompted') is not False:
        return '有提示或介入未查清'
    return '逾期，需核实原文' if stamps[-1]>wait['until'] else '接续线索齐全，需核实原文'


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('binding', type=Path)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--event',type=Path)
    mode.add_argument('--diagnose',action='store_true')
    mode.add_argument('--review', type=Path, help='受邀复查一项群内委托，提供私有选择文件')
    p.add_argument('--messages', action='store_true', help='仅在获准查看原文时使用')
    a = p.parse_args()
    if a.messages and not a.review:
        p.error('--messages 只适用于 --review')
    def load(f):
        return json.loads(f.read_text(), object_pairs_hook=unique)
    if a.review:
        try:
            report = review(load(a.binding), load(a.review), messages=a.messages)
        except (KeyError, ValueError, TypeError, OSError, subprocess.SubprocessError) as exc:
            p.error(str(exc) if type(exc) is ValueError else '复查失败，请核对绑定、选择文件和 Orca 响应')
        print(json.dumps(report, ensure_ascii=False))
        raise SystemExit(0 if report['candidates'] == 1 else 1)
    binding = load(a.binding)
    if a.diagnose:
        report = diagnose(binding)
        print(json.dumps(report,ensure_ascii=False))
        raise SystemExit(int(report['运行期变化']))
    print(json.dumps(continuity(binding,load(a.event)) if a.event else observe(binding),ensure_ascii=False))
