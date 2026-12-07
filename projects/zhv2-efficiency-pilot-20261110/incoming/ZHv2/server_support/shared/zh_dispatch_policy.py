"""ZH solving first, unchanged graded-count fairness for the remaining queue."""
import json
from pathlib import Path
VERSION='zh_solve_first_v1'
def metadata(case,arm=None):
 case=Path(case);job={}
 for p in [case,*case.parents]:
  if (p/'execution.json').exists():
   try:job=json.loads((p/'execution.json').read_text())
   except (OSError,ValueError):pass
   break
 group='ZH' if ('zh-v3' in case.parts or job.get('variant')=='ZH') else job.get('config',{}).get('arm',arm or 'unknown')
 split=job.get('task',{}).get('split');purpose=job.get('purpose','')
 stage='solve' if split in ('train','heldout') and purpose not in ('evaluation','evolution','validation','development') else 'evolution_validation' if split in ('development','validation') or purpose=='evaluation' else 'unknown'
 return {'group':group,'stage':stage,'case':str(case),'policy_version':VERSION}
def fair_choose(tickets,counts,turn,now):
 if not tickets:return None
 oldest=min(tickets,key=lambda t:(t['at'],t['name']))
 aged=[t for t in tickets if now-t['at']>=600]
 if aged:return min(aged,key=lambda t:(t['at'],t['name']))['name']
 if turn%4==3:return oldest['name']
 return min(tickets,key=lambda t:(counts.get(t['group'],0)-(now-t['at'])/30,t['at'],t['name']))['name']
def choose(tickets,counts,turn,now):
 eligible=[t for t in tickets if t.get('group')=='ZH' and t.get('stage')=='solve']
 if eligible:return min(eligible,key=lambda t:(t['at'],t['name']))['name']
 return fair_choose(tickets,counts,turn,now)
def select_ticket(tickets,counts,dispatch,now,legacy='fair'):
 if not tickets:return None,'empty'
 # Old queue owners still execute their old selector. Preserve one common
 # order until those tickets drain; mixed algorithms must never deadlock.
 if any(t.get('policy_version')!=VERSION for t in tickets):
  if legacy=='fifo':return min(tickets,key=lambda t:(t['name']))['name'],'legacy_fifo_drain'
  return fair_choose(tickets,counts,dispatch.get('turn',0),now),'legacy_fair_drain'
 selected=choose(tickets,counts,dispatch.get('non_zh_turn',0),now)
 item=next(t for t in tickets if t['name']==selected)
 return selected,'ZH_first_solve' if item.get('group')=='ZH' and item.get('stage')=='solve' else 'graded_count_fair'
def granted(dispatch,group,mode,now):
 dispatch.update(turn=dispatch.get('turn',0)+1,last_group=group,last_at=now,mode=mode,policy_version=VERSION)
 if mode!='ZH_first_solve':dispatch['non_zh_turn']=dispatch.get('non_zh_turn',0)+1
 return dispatch
