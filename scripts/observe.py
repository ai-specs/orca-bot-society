"""Read only the pinned Orca member and session; never emit conversation text."""
import argparse
import hashlib
import json
import os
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


def observe(binding, read=query):
    project, runtime, member, name, session = [text(binding,k) for k in ('project','runtime','member','name','session')]
    if not session.startswith('bot-group-member-') or not session.removeprefix('bot-group-member-'):
        raise ValueError('需要已绑定的群成员会话')
    if check_binding(binding, read).get('home'):
        raise ValueError('不能用主聊天代替群成员会话')
    history = result(read('agent','read',session,'--limit','100'), runtime)
    if history.get('orcaSessionId')!=session or type(history.get('limited')) is not bool or not isinstance(history.get('entries'),list):
        raise ValueError('读回来源或范围不明')
    request = text(binding,'request')
    group = text(binding,'group')
    if not session.startswith('bot-group-member-') or any('\n' in v for v in (group,name,request)):
        raise ValueError('不是群成员会话或标识无效')
    header = f'You are responding in the shared group "{group}" as "{name}".'
    marker = f'Original human instruction (room message {request}):'
    turns = []
    current = None
    for row in history['entries']:
        body = row.get('text')
        if row.get('role') == 'user':
            current = None
            if not isinstance(body, str) or body.split('\n', 1)[0] != header:
                continue
            # Only a standalone, balanced history block before the instruction
            # may contain old request markers. Never splice a marker across tags.
            opening, closing = '<quoted_room_history>', '</quoted_room_history>'
            if opening in body or closing in body:
                if body.count(opening) != 1 or body.count(closing) != 1:
                    continue
                prefix, _, rest = body.partition(opening)
                quoted, end, tail = rest.partition(closing)
                if (not end or not prefix.endswith('\n') or not quoted.startswith('\n')
                        or not quoted.endswith('\n') or not tail.startswith('\n')
                        or 'Original human instruction' in prefix):
                    continue
                body = tail
            markers = [line for line in body.splitlines()
                       if line.lstrip().startswith('Original human instruction (room message ')]
            if markers != [marker]:
                continue
            current = []
            turns.append(current)
        elif (current is not None and row.get('role') == 'assistant'
              and row.get('kind') in (None, 'message') and isinstance(body, str)
              and body.strip() not in ('', 'NO_REPLY')):
            current.append(hashlib.sha256(body.encode()).hexdigest())
    # Recheck the binding after reading: never release a result across a change.
    if check_binding(binding, read).get('home'):
        raise ValueError('读回后会话归属变化')
    return {'project':project,'request':request,'limited':history['limited'],'candidate_turns':turns,
            'attempt':None,'delivery':None,'adoption':None,
            'input_observed':bool(turns), 'reply_observed':any(turns),
            'absence_proven':False}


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
    a = p.parse_args()
    def load(f):
        return json.loads(f.read_text(), object_pairs_hook=unique)
    binding = load(a.binding)
    if a.diagnose:
        report = diagnose(binding)
        print(json.dumps(report,ensure_ascii=False))
        raise SystemExit(int(report['运行期变化']))
    print(json.dumps(continuity(binding,load(a.event)) if a.event else observe(binding),ensure_ascii=False))
