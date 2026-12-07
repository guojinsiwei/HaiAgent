"""Screenshot-only OpenCUA-flow agent; official Verified grading runs separately."""
import argparse,io,json,os,re,sys,time,subprocess
from pathlib import Path
sys.path[:0]=['/opt/harness','/campaign/SUZ']
from environments import WebEnvironment
from action_bridge import DesktopActions
from runtime_preflight import verify_runtime

ANSWER_POLICY='''\nFor this benchmark, when finishing, put FINAL_ANSWER_JSON: followed by a JSON object in your Thought section, before the Action section. The object has task_type (RETRIEVE, MUTATE, or NAVIGATE), status (SUCCESS, ACTION_NOT_ALLOWED_ERROR, PERMISSION_DENIED_ERROR, NOT_FOUND_ERROR, DATA_VALIDATION_ERROR, or UNKNOWN_ERROR), retrieved_data (a list for retrieval, otherwise null), and error_details (null on success). Choose these from the requested task and your observations. Then terminate with the usual computer.terminate call in the python action block. Answer using only what you observed. Other start pages are already open as browser tabs. Do not use browser developer tools, source inspection, scripts, HTTP clients, or terminal. Only visible screenshots and keyboard/mouse actions are available.'''

class VerifiedBrowser(WebEnvironment):
    def reset(self,task_config=None):
        from playwright.sync_api import sync_playwright
        Path.home().joinpath('.Xauthority').touch(exist_ok=True)
        os.environ['XDG_SESSION_TYPE']='x11'
        self.processes=[subprocess.Popen(['Xvfb',':99','-screen','0','1280x900x24','-nolisten','tcp'])]
        time.sleep(1)
        from web_cleanup import start_fluxbox
        self.processes.append(start_fluxbox())
        self.playwright=sync_playwright().start()
        self.browser=self.playwright.chromium.launch(headless=False,args=['--no-sandbox','--disable-gpu','--disable-dev-shm-usage','--window-position=0,0','--window-size=1280,900'])
        setup=self.browser.new_context(no_viewport=True)
        setup.set_default_timeout(60000)
        headers={'X-M2-Admin-Auto-Login-User':'admin'} if 'shopping_admin' in self.task['sites'] else {}
        setup.set_extra_http_headers(headers)
        page=setup.new_page()
        for site in self.task['sites']:
            url=self.task['site_urls'][site]
            if site=='shopping_admin':
                page.goto(url+'/admin',wait_until='domcontentloaded',timeout=300000)
                if page.get_by_label('Username',exact=True).is_visible():
                    page.get_by_label('Username',exact=True).fill('admin')
                    page.locator('input[type="password"]').fill('admin1234')
                    page.get_by_role('button',name=re.compile('Sign in',re.I)).click(no_wait_after=True)
                    page.get_by_label('Username',exact=True).wait_for(state='hidden',timeout=300000)
                assert not page.get_by_label('Username',exact=True).is_visible(),'Benchmark administrator session is not ready'
            elif site=='reddit':
                page.goto(url+'/login',wait_until='domcontentloaded',timeout=300000)
                page.get_by_label('Username').fill('MarvelsGrantMan136');page.get_by_label('Password').fill('test1234');page.get_by_role('button',name='Log in').click(no_wait_after=True)
                page.wait_for_url(lambda u:'/login' not in str(u),timeout=300000,wait_until='domcontentloaded')
            elif site=='shopping':
                from shopping_login import login_shopping
                login_shopping(page,setup,url,self.directory)
            elif site=='gitlab':
                page.goto(url+'/users/sign_in',wait_until='domcontentloaded',timeout=300000)
                page.locator('#user_login').fill('byteblaze');page.locator('#user_password').fill('hello1234');page.get_by_role('button',name='Sign in',exact=True).click(no_wait_after=True)
                page.wait_for_url(lambda u:'/sign_in' not in str(u),timeout=300000,wait_until='domcontentloaded')
        storage=setup.storage_state();setup.close()
        self.context=self.browser.new_context(no_viewport=True,storage_state=storage,extra_http_headers=headers,
            record_har_path=str(self.directory/'network.har'),record_har_content='embed')
        self.context.set_default_timeout(60000)
        from browser_evidence import RequestDrain
        self.request_drain=RequestDrain(self.context)
        for url in self.task['start_urls']:
            page=self.context.new_page()
            # Before the first model call only: a timed-out initial GET may
            # retry navigation, with no agent action or reasoning replay.
            for navigation_attempt in range(3):
                try:
                    response=page.goto(url,wait_until='domcontentloaded',timeout=300000)
                    break
                except Exception as exc:
                    if type(exc).__name__!='TimeoutError' or navigation_attempt==2:raise
                    page.close();page=self.context.new_page()
            if response and response.status>=500:raise RuntimeError('Start page HTTP '+str(response.status))
        self.page=self.context.pages[0];self.page.bring_to_front()
        subprocess.run(['wmctrl','-r',':ACTIVE:','-b','add,maximized_vert,maximized_horz'],check=False)
        time.sleep(2);self.actions=DesktopActions();return {'screenshot':self.get_screenshot()}
    def close(self):
        super().close()

def extract_answer(text):
    matches=list(re.finditer(r'FINAL_ANSWER_JSON\s*:',text or ''))
    if not matches:return None
    remainder=text[matches[-1].end():].lstrip()
    try:return json.JSONDecoder().raw_decode(remainder)[0]
    except (ValueError,TypeError):return None

def main():
    p=argparse.ArgumentParser();p.add_argument('--preflight',action='store_true');args=p.parse_args()
    root=Path('/campaign');out=Path('/output');spec=json.loads((out/'agent-input.json').read_text())
    status=dict(task=spec['task_id'],stage='preflight',started=time.time());env=None;agent=None;agent_closed=False;agent_sealed=False
    def save(): (out/'worker-status.json').write_text(json.dumps(status,indent=2))
    def seal(reason):
        nonlocal agent_sealed
        if agent is None or agent_sealed:return
        agent_sealed=True
        from python.task_lifecycle import seal_task
        status.update(seal_task(agent,reason))
    def finish(reason):
        nonlocal agent_closed
        if agent is None or agent_closed:return status.get('accounting',{})
        seal(reason)
        agent_closed=True
        from python.task_lifecycle import finish_and_account
        status['accounting']=finish_and_account(agent,status['task_end_reason'],seal=False)
        return status['accounting']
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
        overrides=Path('/control/task-budget-overrides.json')
        limit=json.loads(overrides.read_text()).get('webarena_verified/suz/'+str(spec['task_id']),8) if overrides.exists() else 8
        if not isinstance(limit,(int,float)) or isinstance(limit,bool) or not 0<limit<=800:raise ValueError('Invalid authorized task budget')
        cfg=json.loads((root/'model-config.json').read_text());cfg.update(mode='suz',task_id='webarena-'+str(spec['task_id']),budget_cny=limit,
            shared_budget=dict(path='/accounting/budget.sqlite',bucket='webarena_verified/suz/'+str(spec['task_id']),total_limit_cny=800,bucket_limit_cny=limit))
        cfg.update(transport_gate_directory='/transport-gate/model',controller_gate_directory='/transport-gate/controller',provider_hold_file='/provider-control/provider-hold.json',provider_key_file='/provider-secret/api-key')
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
        status['stage']='running';save();start=time.time();steps=0;raw='';answer=None;error=None;end_reason='step_limit'
        try:
            for i in range(agent.max_steps):
                raw,actions,info=agent.predict(spec['intent'],agent_observation(obs),step_idx=i)
                (out/'last-model-output.txt').write_text(raw)
                if actions in (['DONE'],['FAIL']):
                    end_reason='agent_sentinel';answer=extract_answer(raw);break
                try:
                    batch_frames=[];done=False
                    for action in actions:
                        obs,_,done,_=observation_gate.step(env,action,obs)
                        batch_frames.extend(obs.get('transient_keyframes',[]))
                        if done:break
                    obs['transient_keyframes']=batch_frames
                except ValueError as exc:
                    agent.record_feedback('failure','GUI action rejected: '+str(exc));continue
                if not observation_gate.enabled:obs={'screenshot':env.get_screenshot()}
                steps+=1
                agent.record_feedback('unknown','Fresh screenshot returned; task success unverified')
                (out/'last-observation.png').write_bytes(obs['screenshot'])
                if done:end_reason='environment_done';break
        except Exception as exc:
            end_reason='runner_error';error=type(exc).__name__+': '+str(exc)[:500]
        seal(end_reason)
        (out/'agent_response.json').write_text(json.dumps(answer,ensure_ascii=False,indent=2))
        from browser_evidence import finalize_browser
        finalize_browser(env)
        env.close();env=None
        # Browser evidence is sealed before the potentially slow reflection call.
        accounting=finish(end_reason)
        (out/'execution.json').write_text(json.dumps(dict(**accounting,executed_batches=steps,accounted_cny=agent.client.spent,
            wall_seconds=time.time()-start,error=error,agent_status=agent.stopped,answer_present=isinstance(answer,dict)),indent=2))
        status['stage']='ready_for_official_grading'
    except Exception as exc:status.update(stage='engineering_failure',error=type(exc).__name__+': '+str(exc)[:700])
    finally:
        if env:
            try:env.close()
            except Exception as exc:status['cleanup_error']=str(exc)[:200]
        if agent:finish('runner_error')
        status['updated']=time.time();save()
if __name__=='__main__':main()
