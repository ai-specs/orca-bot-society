"""Private local project records. Caller supplies an independently authorized binding."""
import argparse
import datetime
import fcntl
import json
import os
import re
from pathlib import Path
from evidence import text, unique


def token(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',value):
        raise ValueError('标识无效')
    return value


def run(root, binding, action, values):
    project, member = (token(binding[k]) for k in ('project','member'))
    if not isinstance(binding.get('allow'),list) or action not in binding['allow']:
        raise PermissionError('未授予本次操作')
    if root.is_symlink() or not root.is_dir() or root.stat().st_uid!=os.getuid() or root.stat().st_mode & 0o077:
        raise PermissionError('需要本人私有项目根')
    folder = root/project
    if action in ('append','prepare'):
        folder.mkdir(mode=0o700,exist_ok=True)
    elif not folder.exists():
        raise ValueError('项目尚未初始化')
    if folder.is_symlink() or folder.stat().st_uid!=os.getuid() or folder.stat().st_mode & 0o077:
        raise PermissionError('项目位置不符')
    fd = os.open(folder,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if action in ('append','topics','read'):
            return journal(folder/member,action,values)
        return operation(folder,member,action,values)
    finally:
        os.close(fd)


def journal(folder,action,v):
    if folder.is_symlink():
        raise ValueError('不能跟随链接')
    if action=='append':
        folder.mkdir(mode=0o700,exist_ok=True)
    elif not folder.exists():
        return []
    if folder.stat().st_uid!=os.getuid() or folder.stat().st_mode & 0o077:
        raise PermissionError('私人位置不符')
    path = folder/'journal.jsonl'
    old = content(path)
    rows = [json.loads(line,object_pairs_hook=unique) for line in old.splitlines()]
    if action=='topics':
        return sorted({r['topic'] for r in rows})
    topic = text(v,'topic')
    if action=='read':
        return sorted([r for r in rows if r['topic']==topic],key=lambda r:r['date'])
    row = dict(topic=topic, date=datetime.date.fromisoformat(text(v,'date')).isoformat(),
               id=token(v['id']), judgment=text(v,'judgment'))
    if any(r['id']==row['id'] for r in rows):
        raise ValueError('条目已存在，请读回')
    if old and not old.endswith(b'\n'):
        raise ValueError('记录不完整')
    save(path,old,old+encode(row))
    return row['id']


def content(path):
    if path.is_symlink():
        raise ValueError('拒绝链接')
    if not path.exists():
        return b''
    st=path.stat()
    if not path.is_file() or st.st_uid!=os.getuid() or st.st_nlink!=1 or st.st_mode & 0o077:
        raise ValueError('非私有普通文件')
    return path.read_bytes()


def encode(data):
    return (json.dumps(data,ensure_ascii=False,sort_keys=True)+'\n').encode()


def save(path,old,new):
    tmp=path.with_suffix('.pending')
    with os.fdopen(os.open(tmp,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'wb') as f:
        f.write(new); f.flush(); os.fsync(f.fileno())
    if content(path)!=old:
        raise ValueError('写前状态变化，保留待核对文件')
    os.replace(tmp,path)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    if content(path)!=new:
        raise ValueError('读回不符')


def operation(folder,member,action,v):
    path=folder/'operations.json'
    old=content(path)
    rows=json.loads(old,object_pairs_hook=unique) if old else {}
    key=token(v['attempt'])
    target=text(v,'target')
    if action=='prepare':
        # The last successful transition can outlive a lost client receipt.
        # A fresh attempt id alone must not replay the same intended effect.
        if text(v,'expected') == text(v,'before'):
            raise ValueError('目标已是预期状态，无需再次提交')
        if any(r['target']==target and r['state']=='applied' and
               r['before']==v['before'] and r['expected']==v['expected']
               for r in rows.values()):
            raise ValueError('已有相同生效变化，需提供新一代的写前状态依据')
        if key in rows or any(r['target']==target and r['state']=='unknown' for r in rows.values()):
            raise ValueError('重复尝试或存在未决操作')
        rows[key]=dict(member=member,target=target,before=text(v,'before'),expected=text(v,'expected'),state='unknown')
    elif action in ('resolve','status'):
        row=rows[key]
        if (row['member'],row['target'])!=(member,target):
            raise ValueError('绑定不符')
        if action=='status':
            return row
        if row['state']!='unknown' or v['state'] not in ('applied','excluded'):
            raise ValueError('不能重写已核对的操作')
        row.update(state=v['state'],evidence=text(v,'evidence'))
    else:
        raise ValueError('未知操作')
    save(path,old,encode(rows))
    return rows[key]['state']


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path);p.add_argument('binding',type=Path)
    p.add_argument('action',choices=['prepare','status','resolve','topics','read','append'])
    p.add_argument('input',type=Path)
    args=p.parse_args()
    def load(path):
        return json.loads(path.read_text(),object_pairs_hook=unique)
    print(json.dumps(run(args.root,load(args.binding),args.action,load(args.input)),ensure_ascii=False))
