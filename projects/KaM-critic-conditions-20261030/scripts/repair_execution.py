from pathlib import Path
P=Path(__file__).resolve().parents[1]
def edit(file,old,new):
 p=P/file;s=p.read_text(encoding='utf-8');assert old in s,(file,old[:70]);p.write_text(s.replace(old,new,1),encoding='utf-8')
edit('src/controller.mjs','temporal_scope:o.temporal_scope}:{})','temporal_scope:o.temporal_scope,evidence_type:o.evidence_type??\'visual\'}:{})')
edit('python/suz_agent.py','normalize_response, has_inspection_action','normalize_response, has_inspection_action, is_observation_only')
edit('python/suz_agent.py','from .upstream import load_official','from .upstream import load_official\nfrom .answer_artifact import proposed_answer')
edit('python/suz_agent.py',"'points':click_points(actions,self.screen_size),'inspectionAction':has_inspection_action(actions)})\n            if actions==['FAIL']:\n                self.stopped='solver_declared_fail'", "'points':click_points(actions,self.screen_size),'inspectionAction':has_inspection_action(actions),\n                'readOnly':is_observation_only(actions)})\n            if actions==['FAIL']:\n                self.stopped='solver_declared_fail'")
edit('python/suz_agent.py',"        if state['phase'] not in ('verifying','review_ready') or not any(c['evidence_ids'] for c in state['checks']):\n            return None", """        if state['phase'] not in ('verifying','review_ready'):return None
        if not any(c['evidence_ids'] for c in state['checks']):
            if self.config.get('reliable_evidence'):
                self.bridge.call('release_critic',kind='needs_inspection',reason='No usable observation is attached to the checks. Retrieve existing proof or inspect the missing fact; repeated DONE/WAIT cannot resolve this evidence gap.')
                self._audit('critic_empty_evidence_released',{'official_success':None})
            return None""")
edit('python/suz_agent.py',"        gate=self.bridge.call('propose',value={'actions':['DONE'],'description':'HLD GUI per-goal verdict'})", """        if self.config.get('reliable_evidence'):
            # Bounded retrieval within one review; no GUI replay and no task cutoff.
            for _ in range(2):
                snapshot=self.bridge.call('snapshot')
                if snapshot['verification']['phase'] not in ('verifying','review_ready'):break
                if not self._role('critic','verdict'):
                    self.bridge.call('release_critic',kind='protocol',reason='Archived evidence retrieval did not produce a valid verdict; preserve work and inspect the concrete unresolved condition.')
                    return None
            if self.bridge.call('snapshot')['verification']['phase'] in ('verifying','review_ready'):
                self.bridge.call('release_critic',kind='needs_inspection',reason='Evidence retrieval remains unresolved. Use the retained archive and an explicit inspection plan; do not repeat completed writes.')
                return None
        gate=self.bridge.call('propose',value={'actions':['DONE'],'description':'HLD GUI per-goal verdict'})""")
edit('python/suz_agent.py',"                if self.guidance['payload']['critic_control']['blocked']:", """                if self.config.get('reliable_evidence'):
                    try:answer=proposed_answer(response)
                    except (ValueError,TypeError):answer=None
                    self.bridge.call('proposed_answer',value=answer)
                    self.guidance=self.bridge.call('context',role='solver')
                if self.guidance['payload']['critic_control']['blocked']:""")
edit('python/suz_agent.py',"        self.bridge.call('propose',value={'actions':['WAIT'],'description':'Await useful GUI proposal; no repeated Critic on unchanged evidence','inspectionAction':False})", """        if self.config.get('reliable_evidence'):
            # An explicit read-only observation breaks the protocol stall without replaying a write.
            self.bridge.call('release_critic',kind='needs_inspection',reason='Solver repeated completion without resolving the inspection gap. Replan from retained evidence; obtain a fresh screenshot without any write.')
            self.bridge.call('propose',value={'actions':['WAIT'],'description':'Fresh read-only observation after releasing stalled verification','inspectionAction':False,'readOnly':True})
        else:
            self.bridge.call('propose',value={'actions':['WAIT'],'description':'Await useful GUI proposal; no repeated Critic on unchanged evidence','inspectionAction':False})""")
# Exact terminal repairs only; answers remain in the separate JSON artifact.
edit('python/suz_agent.py',"'a python fenced block, direct GUI calls with literals and full screenshot pixel coordinates.'", "'a single python fenced block, direct GUI calls with literals and full screenshot pixel coordinates. '\n                    'For completion write FINAL_ANSWER_JSON separately and computer.terminate(status=\"success\") with ONLY status. '\n                    'Use pyautogui.sleep(2) for a wait combined with mouse/keyboard calls. Never invent future observations or call screenshot; the environment provides images.'")
# Lower mixed computer.wait to the existing safe wait implementation; no dynamic execution.
edit('python/gui_normalize.py',"self.modules = {n: n for n in ('pyautogui', 'pyperclip', 'time')}", "self.modules = {n: n for n in ('pyautogui', 'pyperclip', 'time', 'computer')}")
edit('python/gui_normalize.py',"method = node.func.attr\n", "method = node.func.attr\n        if module=='computer' and method=='wait' and not args and not kw:\n            self.output.append('pyautogui.sleep(2)');return\n")
# Runtime worker uses one tested observation relay for initialization and every step.
edit('integrations/webarena_verified/web_worker.py',"from python.gui_sync import ObservationGate", "from python.gui_sync import ObservationGate, agent_observation")
edit('integrations/webarena_verified/web_worker.py',"agent.predict(spec['intent'],{'screenshot':obs['screenshot'],\n                    'observation_sync':obs.get('observation_sync'),'transient_keyframes':obs.get('transient_keyframes',[])},step_idx=i)", "agent.predict(spec['intent'],agent_observation(obs),step_idx=i)")
edit('python/gui_sync.py','def screenshot_reader(env):', '''def agent_observation(obs):
    """Relay synchronized frames intact; never re-read and erase the sidecar."""
    return {key:obs[key] for key in ('screenshot','observation_sync','transient_keyframes') if key in obs}

def screenshot_reader(env):''')
edit('python/run_osworld.py','from .gui_sync import ObservationGate','from .gui_sync import ObservationGate, agent_observation')
edit('python/run_osworld.py',"agent.predict(task['instruction'],{'screenshot':obs['screenshot'],\n                'observation_sync':obs.get('observation_sync'),'transient_keyframes':obs.get('transient_keyframes',[])},step_idx=step)", "agent.predict(task['instruction'],agent_observation(obs),step_idx=step)")
edit('python/run_osworld.py','obs=fresh_observation(env,obs)','if not gate.enabled:obs=fresh_observation(env,obs)')
