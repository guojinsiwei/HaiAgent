"""Move original Planner-contract Critic review into an explicit Graph operation."""
from pathlib import Path
R=Path(__file__).resolve().parent/'source'
def edit(name,old,new):
    p=R/name;s=p.read_text(encoding='utf-8');assert old in s,(name,old[:70]);p.write_text(s.replace(old,new),encoding='utf-8')
edit('yz_source/src/main-workflow.mjs',"'failure_review','dispatch'","'failure_review','review_contract','dispatch'")
edit('yz_source/src/main-workflow.mjs',"'planner','contract','monitor_needed','retain_contract'","'planner','contract','review_contract','retain_contract'")
edit('yz_source/src/main-workflow.mjs',"  r('critic_contract'", "  op('review_contract','review_contract','monitor_needed','retain_contract'),\n  r('critic_contract'")
edit('yz_source/src/main-workflow.mjs',"const accepted=events.some(e=>e.type==='role_applied'&&e.role===n.role&&(e.stage??null)===n.stage&&e.step===x.step);", "const accepted=events.some(e=>(e.type==='role_applied'&&e.role===n.role&&(e.stage??null)===n.stage||e.type==='contract_proposed'&&n.role==='planner'&&n.stage==='contract')&&e.step===x.step);")
edit('yz_source/src/main-workflow.mjs',"    if(n.type==='capture_completion'", "    if(n.type==='review_contract'&&input.outcome==='success')check(events.some(e=>e.type==='role_applied'&&e.role==='planner'&&e.stage==='contract'),'contract review lacks accepted native contract');\n    if(n.type==='capture_completion'")
edit('yz_source/src/controller.mjs',"  mainNext(value) {return mainNext(this,value);}","""  mainNext(value) {return mainNext(this,value);}
  stageContract(value) {
    const p=this.state.mainWorkflowExecution?.pending;
    check(p?.type==='role'&&p.role==='planner'&&p.stage==='contract'&&!this.state.contractReady,'contract draft outside Graph operation');
    check(value&&Array.isArray(value.obligations)&&value.obligations.length>0,'contract draft requires obligations');
    this.state.pendingContract={value:clone(value),frame:this.state.current};
    this.event('contract_proposed',{frame:this.state.current});return {staged:true};
  }""")
edit('yz_source/src/rpc.mjs',"      else if(request.op==='apply')", "      else if(request.op==='stage_contract')result=controller.stageContract(request.value);\n      else if(request.op==='apply')")
edit('yz_source/src/evaluation-rpc.mjs',"      else if(r.op==='apply'", "      else if(mainScope&&r.op==='stage_contract')result=controller.stageContract(r.value);\n      else if(r.op==='apply'")
edit('yz_source/python/suz_agent.py',"                if self.goal_policy_v061 and role=='planner' and stage=='contract':\n                    value=self._review_public_contract(value,context,images)","""                if role=='planner' and stage=='contract' and _workflow is not None:
                    self.bridge.call('stage_contract',value=value)
                    _workflow['draft_value']=copy.deepcopy(value)
                    return True
                if self.goal_policy_v061 and role=='planner' and stage=='contract':
                    value=self._review_public_contract(value,context,images)""")
edit('yz_source/python/main_workflow_execution.py',"def _failure_review(agent,proposal):", """def _review_contract(agent):
    try:
        state=agent.bridge.call('snapshot');draft=state.get('pendingContract')
        if not draft or draft['frame']!=state['current']:raise ValueError('current Graph contract draft required')
        context=agent.bridge.call('context',role='planner',stage='contract')
        value=agent._review_public_contract(draft['value'],context,context['images'])
        agent.bridge.call('apply',role='planner',stage='contract',value=value)
        return True
    except (ValueError,TypeError,KeyError) as error:
        agent._recover('contract',str(error));return False


def _failure_review(agent,proposal):""")
edit('yz_source/python/main_workflow_execution.py',"            elif kind=='capture_completion':", "            elif kind=='review_contract':outcome='success' if _review_contract(agent) else 'failure'\n            elif kind=='capture_completion':")
edit('additive/graph.py',"          'capture_completion':dict(","          'review_contract':dict(id='unique',type='review_contract',on_success='node',on_failure='node'),\n          'capture_completion':dict(")
print('Contract Critic review now has its own Graph node')
