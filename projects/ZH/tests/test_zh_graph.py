"""ZH staged actions, conditional hand-off, and unchanged weak starting point."""
import copy
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from additive.agent import MinimalGUIAgent
from additive.config import make_solver_seed_config
from additive.graph import validate_graph,iter_roles,execution_signature,solver_seed_graph

def graph():
    return {'entry':'draft','max_visits':8,'nodes':[
        {'id':'draft','role':'solver','when':'always','next':'review'},
        {'id':'review','role':'monitor','when':'always','next':{'condition':'stalled','true':'plan','false':'final'}},
        {'id':'plan','role':'planner','when':'always','next':'final'},
        {'id':'final','role':'solver','when':'always','next':None}]}

class Client:
    live=False
    def __init__(self):self.calls=[]
    def complete(self,role,messages):
        data=json.loads(messages[1]['content'][0]['text']);self.calls.append((role,data))
        if role=='monitor':return {'verdict':'stalled','reason':'draft click misses the visible field'}
        route={'hypothesis':'fill the visible field','steps':['click field'],'progress_signal':'caret visible','abandon_when':'field missing'}
        if role=='planner':return route
        return {'action':{'type':'gui','code':'pyautogui.click(%d,20)'%(50 if data.get('draft_review') else 10)},
                'route_verdict':'progress','route':route,'local_experiences':[]}

class ZHGraphTests(unittest.TestCase):
    def test_initial_is_identical_single_solver(self):
        c=Client();a=MinimalGUIAgent(make_solver_seed_config('full'),c)
        a.next_action('fill field',b'frame')
        self.assertEqual(a.version['graph'],solver_seed_graph())
        self.assertEqual([r for r,_ in c.calls],['solver'])

    def test_review_changes_draft_only_final_dispatched(self):
        c=Client();config=make_solver_seed_config('full')
        version={'version_id':'zh-test','graph':graph(),'task_experiences':[],'collaboration_experiences':[]}
        a=MinimalGUIAgent(config,c,version=version)
        action=a.next_action('fill field',b'frame')
        self.assertEqual([r for r,_ in c.calls],['solver','monitor','planner','solver'])
        self.assertEqual(action['codes'],['pyautogui.click(x=50, y=20)'])
        self.assertEqual(a.transitions,[])
        self.assertEqual(c.calls[1][1]['unexecuted_action_draft']['codes'],['pyautogui.click(x=10, y=20)'])
        self.assertEqual(c.calls[-1][1]['draft_review']['verdict'],'stalled')
        self.assertEqual([e['action_dispatch'] for e in a.events if e['role']=='solver'],['draft_only','final'])
        c.calls=[];a.next_action('fill field',b'new-frame')
        self.assertNotIn('unexecuted_action_draft',c.calls[0][1])

    def test_edges_use_state_after_role_executes(self):
        state={'stalled':False};roles=iter_roles(graph(),make_solver_seed_config('full')['features'],state)
        self.assertEqual(next(roles)['role'],'solver');self.assertEqual(next(roles)['role'],'monitor')
        state['stalled']=True
        self.assertEqual([n['role'] for n in roles],['planner','solver'])

    def test_false_branch_skips_planner(self):
        self.assertEqual([n['role'] for n in iter_roles(graph(),make_solver_seed_config('full')['features'],{'stalled':False})],['solver','monitor','solver'])

    def test_signature_ignores_order_and_names_but_tracks_branches(self):
        original=graph();other=copy.deepcopy(original);other['nodes'].reverse()
        self.assertEqual(execution_signature(original),execution_signature(other))
        other['nodes'][2]['next']['true']='final'
        # The now-unreachable planner is removed, giving a genuinely different path.
        other['nodes']=[n for n in other['nodes'] if n['id']!='plan']
        self.assertNotEqual(execution_signature(original),execution_signature(other))

    def test_rejects_unbounded_or_unactionable_paths(self):
        for mode in ('cycle','unknown','terminal_monitor','terminal_conditional','branch_null'):
            g=graph()
            if mode=='cycle':g['nodes'][2]['next']='draft'
            if mode=='unknown':g['nodes'][1]['next']['true']='missing'
            if mode=='terminal_monitor':g['nodes'][3]['role']='monitor'
            if mode=='terminal_conditional':g['nodes'][3]['when']='stalled'
            if mode=='branch_null':g['nodes'][1]['next']['false']=None
            with self.subTest(mode=mode),self.assertRaises(ValueError):validate_graph(g)

    def test_always_false_branch_is_not_a_behavior_change(self):
        parent=graph();parent['nodes'][1]['next']='final'
        parent['nodes']=[n for n in parent['nodes'] if n['id']!='plan']
        candidate=graph();candidate['nodes'][1]['next']={'condition':'always','true':'final','false':'plan'}
        self.assertEqual(execution_signature(parent),execution_signature(candidate))
        for stalled in (False,True):
            features=make_solver_seed_config('full')['features']
            p=[n['role'] for n in iter_roles(parent,features,{'stalled':stalled})]
            c=[n['role'] for n in iter_roles(candidate,features,{'stalled':stalled})]
            self.assertEqual(p,c)

if __name__=='__main__':unittest.main()
