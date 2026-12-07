from pathlib import Path
import shutil,json
ROOT=Path(__file__).resolve().parent
SRC=ROOT/'source'
JZ=ROOT.parent/'JZ'
ignore=shutil.ignore_patterns('__pycache__','*.pyc','node_modules','.test-tmp')
for name in ('lib','yz_source'):
    shutil.copytree(JZ/name,SRC/name,dirs_exist_ok=True,ignore=ignore)
shutil.copyfile(JZ/'cli.mjs',SRC/'cli.mjs')

def edit(name,old,new):
    p=SRC/name;s=p.read_text(encoding='utf-8');assert old in s,(name,old[:80]);p.write_text(s.replace(old,new),encoding='utf-8')

# Completion policy is an explicit graph operation. All paths use one native
# dispatch and evidence recorder; the graph decides which review it requires.
edit('yz_source/src/main-workflow.mjs',"['success','failure'].includes(n.mode)","['success','solver_success'].includes(n.mode)")
edit('yz_source/src/main-workflow.mjs',"check(c.state.contractReady,'solver requires task contract');",'')
edit('yz_source/src/main-workflow.mjs',"(n.mode==='success'?'completion_requested':'failure_requested')","'completion_requested'")
edit('yz_source/src/main-workflow.mjs',"on_fail:'failure_review'","on_fail:'failure_recover'")
edit('yz_source/src/main-workflow.mjs',"  op('failure_review','failure_review','finish_failure','failure_recover'),\n",'')
edit('yz_source/src/main-workflow.mjs',"  op('finish_failure','finalize','end','failure_recover',{mode:'failure'}),\n",'')
edit('yz_source/src/controller.mjs',"const allowed=auditOK&&(!this.activeVerification||this.verification.allows(this.state.current))&&\n        actions.length===1&&this.state.review?.accepted===true&&this.state.review.frame===this.state.current;",
"""const execution=this.state.mainWorkflowExecution;
      const pending=execution?.pending;
      const node=this.collaborationEvolution?.workflow?.nodes.find(n=>n.id===pending?.node_id);
      const solverOnly=execution?.status==='operation'&&node?.type==='finalize'&&node.mode==='solver_success'&&
        this.state.completionCandidate?.frame===this.state.current;
      const allowed=actions.length===1&&(solverOnly||(auditOK&&(!this.activeVerification||this.verification.allows(this.state.current))&&
        this.state.review?.accepted===true&&this.state.review.frame===this.state.current));""")
start="""      const reviewed=!this.goalPolicyV061||(this.state.failureReview?.frame===this.state.current&&
        this.state.failureReview.decision==='fail'&&this.state.failureReview.goal_status==='unmet'&&
        this.state.failureReview.blocker_type==='irreducible');
      const allowed=actions.length===1&&reviewed;"""
edit('yz_source/src/controller.mjs',start,"const reviewed=false;const allowed=false;")
edit('yz_source/python/main_workflow_execution.py',"        validate_actions(actions)\n", "        validate_actions(actions)\n        if actions==['FAIL']:raise ValueError('Voluntary abandonment is forbidden; continue with a GUI action or evidence-based recovery')\n")
edit('yz_source/python/main_workflow_execution.py',"if mode=='success':","if mode in ('success','solver_success'):")
edit('yz_source/python/main_workflow_execution.py',"agent.stopped='visually_accepted' if mode=='success' else 'solver_declared_fail'", "agent.stopped='visually_accepted' if mode=='success' else 'solver_declared_done'")
edit('yz_source/python/main_workflow_execution.py',"    if not proposal or proposal['actions']!=['FAIL']:return False", "    return False  # Model-initiated failure is prohibited for every graph.\n    if not proposal or proposal['actions']!=['FAIL']:return False")
edit('yz_source/python/suz_agent.py',"'To finish use computer.terminate(status=\"success\") or computer.terminate(status=\"fail\").'", "'To finish use computer.terminate(status=\"success\"). Voluntary abandonment and fail/infeasible termination are forbidden. Continue inspecting or recovering until successful completion or the external execution budget ends.'")
# Public answer extraction is shared by live and frozen execution.
edit('yz_source/python/main_workflow_execution.py',"            answer=proposed_answer(response)\n", "            answer=proposed_answer(response)\n            if agent.config.get('require_final_answer'):\n                from additive.web_answer import validate_answer\n                validate_answer(__import__('json').dumps(answer))\n")

# Keep the original registry, four-trajectory cadence, two independent learning
# lanes and local executable publication protocol, upgrading only graph schema.
p=SRC/'additive/evolution.py';s=p.read_text(encoding='utf-8')
a=s.index('                               graph_schema={');b=s.index("                if self.config.get('design')",a)
s=s[:a]+"                               graph_schema=__import__('additive.graph',fromlist=['graph_schema']).graph_schema())\n"+s[b:]
s=s.replace("if self.config.get('design')=='solver_seed_v1':","if self.config.get('design')=='fullgraph_paired_v1':")
s=s.replace("starting_workflow='Solver only; no mandatory helper roles'","starting_workflow='Current graph is authoritative; add or remove roles as evidence supports'")
s=s.replace('For a review loop use distinct draft and final Solver nodes in an acyclic graph.', 'Review/recovery loops are allowed within shared graph bounds. A solver_success finalize submits a current Solver claim; success finalize requires native Critic verification. Never create failure termination.')
p.write_text(s,encoding='utf-8')
print('Native full executor copied and patched')
