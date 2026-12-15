import tempfile
import unittest
from pathlib import Path
import project
from observe import observe, continuity, diagnose


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.b = dict(project='P', member='M', allow=['prepare','resolve','status','topics','read','append'])

    def test_exclusion(self):
        data=dict(target='room',attempt='a',before='old',expected='new')
        self.assertEqual(project.run(self.root,self.b,'prepare',data),'unknown')
        with self.assertRaises(ValueError):
            project.run(self.root,dict(self.b,member='B'),'prepare',dict(data,attempt='b'))
        self.assertEqual(project.run(self.root,self.b,'status',data)['state'],'unknown')
        project.run(self.root,self.b,'resolve',dict(data,state='applied',evidence='readback'))
        with self.assertRaises(ValueError):
            project.run(self.root,self.b,'prepare',data)

    def test_journal(self):
        row=dict(id='A',topic='判断',date='2026-12-15',judgment='相同原文')
        for key in ['A','B']:
            project.run(self.root,self.b,'append',dict(row,id=key))
        self.assertEqual(len(project.run(self.root,self.b,'read',row)),2)
        self.assertEqual(project.run(self.root,dict(self.b,member='other'),'topics',{}),[])
        with self.assertRaises(ValueError):
            project.run(self.root,self.b,'append',row)
        with self.assertRaises(PermissionError):
            project.run(self.root,dict(self.b,allow=[]),'read',row)

    def test_resume(self):
        wait=dict(project='P',runtime='L',group='G',request='Q',attempt='a',member='M',session='S',trigger='T',until=6,previous_turn='old',**{'from':1})
        event=dict(wait,received=1,started=2,checked=3,decided=4,turn='new',receipt='r',observation='o',decision='d',prompted=False)
        self.assertIn('齐全',continuity(wait,event))
        for update in [dict(prompted=True),dict(trigger='wrong'),dict(turn='old'),dict(decided=7),dict(checked=None)]:
            self.assertNotIn('齐全',continuity(wait,dict(event,**update)))

    def test_runtime_change_stops_before_member_access(self):
        def read(*args):
            self.assertEqual(args, ('status',))
            return dict(ok=True,_meta=dict(runtimeId='new'),result=dict(runtime=dict(runtimeId='new')))
        self.assertTrue(diagnose({'runtime':'old'},read)['运行期变化'])

    def test_name_only_owner_requires_two_roster_checks(self):
        b=dict(runtime='L',member='M',name='N',session='home')
        def reader(last):
            data=iter([dict(runtime=dict(runtimeId='L')),
                       dict(bots=[dict(id='M',name='N',agent='codex')],unreachable=[]),
                       dict(bot='N',chats=[dict(id='home',home=True)]),
                       dict(bots=[dict(id=last,name='N',agent='codex')],unreachable=[])])
            return lambda *args: dict(ok=True,_meta=dict(runtimeId='L'),result=next(data))
        self.assertFalse(diagnose(b,reader('M'))['运行期变化'])
        with self.assertRaises(ValueError):
            diagnose(b,reader('replacement'))

    def test_source(self):
        b=dict(project='P',runtime='L',group='G',request='Q',member='M',session='bot-group-member-S',name='N')
        rows=[dict(role='user',text='You are responding in the shared group "G" as "N".\nOriginal human instruction (room message Q):'),dict(role='assistant',text='hello')]
        def read(*args):
            result=[dict(bots=[dict(id='M',name='N',agent='codex')],unreachable=[]),dict(bot=dict(id='M'),chats=[dict(id=b['session'])]),dict(orcaSessionId=b['session'],limited=True,entries=rows)]
            return {'ok':True,'_meta':dict(runtimeId='L'),'result':result[['list','chats','read'].index(args[1])]}
        self.assertEqual(len(observe(b,read)['candidate_turns'][0]),1)
        rows[0]['text']+='\nOriginal human instruction (room message R):'
        self.assertFalse(observe(b,read)['candidate_turns'])
        with self.assertRaises(ValueError):
            observe(dict(b,runtime='wrong'),read)
