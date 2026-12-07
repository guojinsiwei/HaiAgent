"""Screenshot-only OpenCUA-flow agent; official Verified grading runs separately."""
import argparse,io,json,os,re,sys,time,subprocess
from pathlib import Path
sys.path[:0]=['/opt/harness','/campaign/SUZ']
from environments import WebEnvironment
from action_bridge import DesktopActions
from runtime_preflight import verify_runtime

ANSWER_POLICY='''\nFor this benchmark, when finishing, put FINAL_ANSWER_JSON: followed by a JSON object in your Thought section, before the Action section. The object has task_type (RETRIEVE, MUTATE, or NAVIGATE), status (SUCCESS, ACTION_NOT_ALLOWED_ERROR, PERMISSION_DENIED_ERROR, NOT_FOUND_ERROR, DATA_VALIDATION_ERROR, or UNKNOWN_ERROR), retrieved_data (a list for retrieval, otherwise null), and error_details (null on success). Choose these from the requested task and your observations. Then terminate with the usual computer.terminate call in the python action block. Answer using only what you observed. Other start pages are already open as browser tabs. Do not use browser developer tools, source inspection, scripts, HTTP clients, or terminal. Only visible screenshots and keyboard/mouse actions are available.'''

# SERVER_LOCAL_VERIFIED_BROWSER

def extract_answer(text):
    matches=list(re.finditer(r'FINAL_ANSWER_JSON\s*:',text or ''))
    if not matches:return None
    remainder=text[matches[-1].end():].lstrip()
    try:return json.JSONDecoder().raw_decode(remainder)[0]
    except (ValueError,TypeError):return None

def main():
    p=argparse.ArgumentParser();p.add_argument('--preflight',action='store_true');args=p.parse_args()
    root=Path('/campaign');out=Path('/output');spec=json.loads((out/'agent-input.json').read_text())
    status=dict(task=spec['task_id'],stage='preflight',started=time.time());env=None;agent=None
    def save(): (out/'worker-status.json').write_text(json.dumps(status,indent=2))
    save()
    try:
        verify_runtime(out/'runtime')
        env=VerifiedBrowser(spec,out);obs=env.reset();assert obs['screenshot']
        (out/'initial.png').write_bytes(obs['screenshot'])
        transport=env.transport_preflight();env.page.bring_to_front();time.sleep(.3);obs={'screenshot':env.get_screenshot()}
        (out/'transport-preflight.json').write_text(json.dumps(dict(passed=True,model_calls=0,transport=transport),indent=2))
        if args.preflight:
            receipt=transport;env.close();env=None
            (out/'preflight.json').write_text(json.dumps(dict(passed=True,model_calls=0,transport=receipt),indent=2))
            status['stage']='preflight_passed';return
        assert (root/'grader-ready.json').exists(),'Official offline grader gate missing'
        cfg=json.loads((root/'model-config.json').read_text());cfg.update(mode='suz',task_id='webarena-'+str(spec['task_id']),budget_cny=8,
            shared_budget=dict(path='/accounting/budget.sqlite',bucket='webarena_verified/suz/'+str(spec['task_id']),total_limit_cny=800,bucket_limit_cny=8))
        cfg.update(transport_gate_directory='/transport-gate',provider_hold_file='/provider-control/provider-hold.json',provider_key_file='/provider-secret/api-key')
        # This versioned worker belongs only to the independent KM repair release.
        cfg.update(reliable_evidence=True,hld_critic=True,planner_contract=True,adaptive_recovery=True,active_verification=True,require_final_answer=True,critic_backend='agent_eval_refine_km')
        cfg['gui_sync']={**cfg.get('gui_sync',{}),'enabled':True,'keyframes':True}
        from python.suz_agent import SUZAgent
        os.environ['SUZ_API_KEY']=Path('/secret/api-key').read_text().strip()
        agent=SUZAgent(cfg,out,node='/usr/local/bin/node');agent.system_prompt+=ANSWER_POLICY
        from python.gui_sync import ObservationGate, agent_observation
        observation_gate=ObservationGate(cfg,out)
        obs=observation_gate.observe(env,obs,phase='initial')
        (out/'run-config.json').write_text(json.dumps(cfg,indent=2));(out/'system-prompt.txt').write_text(agent.system_prompt)
        status['stage']='running';save();start=time.time();steps=0;raw='';answer=None;error=None
        try:
            for i in range(agent.max_steps):
                raw,actions,info=agent.predict(spec['intent'],agent_observation(obs),step_idx=i)
                (out/'last-model-output.txt').write_text(raw)
                if actions in (['DONE'],['FAIL']):answer=extract_answer(raw);break
                try:
                    batch_frames=[]
                    for action in actions:
                        obs,_,_,_=observation_gate.step(env,action,obs)
                        batch_frames.extend(obs.get('transient_keyframes',[]))
                    obs['transient_keyframes']=batch_frames
                except ValueError as exc:
                    agent.record_feedback('failure','GUI action rejected: '+str(exc));continue
                if not observation_gate.enabled:obs={'screenshot':env.get_screenshot()}
                steps+=1
                agent.record_feedback('unknown','Fresh screenshot returned; task success unverified')
                (out/'last-observation.png').write_bytes(obs['screenshot'])
        except Exception as exc:error=type(exc).__name__+': '+str(exc)[:500]
        (out/'agent_response.json').write_text(json.dumps(answer,ensure_ascii=False,indent=2))
        (out/'execution.json').write_text(json.dumps(dict(executed_batches=steps,model_requests=len(agent.client.calls),accounted_cny=agent.client.spent,
            wall_seconds=time.time()-start,error=error,agent_status=agent.stopped,answer_present=isinstance(answer,dict)),indent=2))
        env.close();env=None;status['stage']='ready_for_official_grading'
    except Exception as exc:status.update(stage='engineering_failure',error=type(exc).__name__+': '+str(exc)[:700])
    finally:
        if agent:agent.close()
        if env:
            try:env.close()
            except Exception as exc:status['cleanup_error']=str(exc)[:200]
        status['updated']=time.time();save()
if __name__=='__main__':main()
