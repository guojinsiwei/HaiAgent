from pathlib import Path
import shutil, re, json, hashlib

root=Path(__file__).resolve().parent
src=root/'SUZ-v05'
dst=root/'SUZ-no-visual-warnings-20261028'
if dst.exists(): raise SystemExit('Refusing to overwrite candidate')
shutil.copytree(src,dst,ignore=shutil.ignore_patterns('__pycache__','.venv','node_modules'))
manifest={str(p.relative_to(src)):hashlib.sha256(p.read_bytes()).hexdigest() for p in src.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
(dst/'source-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')

def edit(name,fn):
    p=dst/name
    p.write_text(fn(p.read_text(encoding='utf-8')),encoding='utf-8')
def cut(s,start,end):
    a=s.index(start);b=s.index(end,a)
    return s[:a]+s[b:]

def controller(s):
    s=s.replace('OVERLAY_RULES','SEMANTIC_TRACE_RULES')
    s=s.replace("import { VisualWarnings } from './visual-warnings.mjs';\n",'')
    s=s.replace('visualWarnings = true, ','')
    s=s.replace('    this.warningsEnabled=visualWarnings;\n','')
    s=s.replace('    this.warnings=new VisualWarnings(this.state.visualWarnings);',
      '    // Discard retired annotation state when reading a compatible old checkpoint.\n    delete this.state.visualWarnings;')
    s=s.replace('    visualWarnings:this.warnings.state,semanticTrace:', '    semanticTrace:')
    s=s.replace('    this.warnings.observe(frame);\n','')
    s=s.replace("||this.warnings.view().some(w=>w.status==='needs_revalidation')&&s.lastMonitor!==s.step",'')
    s=s.replace("      visual_warnings:role==='critic'||!this.warningsEnabled?[]:this.warnings.view(),\n",'')
    s=s.replace('      if(diagnosisRequired)this.admitPlannerWarnings(answer.visual_warnings??[]);\n','')
    s=s.replace("      check(answer.warning_updates===undefined||Array.isArray(answer.warning_updates),'monitor warning_updates must be an array');\n",'')
    s=cut(s,'      if(this.adaptiveRecovery&&this.warningsEnabled)',"    } else if(role==='critic')")
    s=cut(s,"  admitPlannerWarnings(warnings,role='planner') {",'  roleError(role, reason)')
    return s
edit('src/controller.mjs',controller)
def prompts(s):
    s=cut(s,'visual_warnings are prior model diagnoses', 'PROMPTS.planner +=') if False else s
    a=s.index('visual_warnings are prior model diagnoses');b=s.index('`;',a)
    s=s[:a]+'You receive unannotated original screenshots.`;'+s[b+2:]
    a=s.index('Only when diagnosis_required=true, optionally return visual_warnings:');b=s.index('`;',a)
    s=s[:a]+s[b:]
    s=s.replace('const SEMANTIC_TRACE_RULES=', 'export const SEMANTIC_TRACE_RULES=')
    a=s.index('export const OVERLAY_RULES=');b=s.index('`;',a)
    s=s[:a]+s[b+2:]
    s=cut(s,'You may propose visual_warnings using','Never infer that the task is correct')
    return s
edit('src/prompts.mjs',prompts)
edit('python/runtime.py',lambda s:s.replace('            "visualWarnings": config.get("visual_warnings", True),\n',''))
edit('python/suz_agent.py',lambda s:cut(s.replace('image_metrics, render_overlay, diagnostic_crops','image_metrics, diagnostic_crops'),"            if self.config.get('visual_overlay',True)",'            data["messages"][-1]["content"].extend(extra)'))
edit('python/visual.py',lambda s:cut(s.replace(' and a separate warning overlay','').replace('Image, ImageDraw, ImageChops','Image, ImageChops'), 'def _box(value):','def diagnostic_crops('))
edit('python/local_scenarios.py',lambda s:cut(s,"            value['warning_updates'] =", "        elif role == 'planner':"))
edit('config/example.json',lambda s:json.dumps({k:v for k,v in json.loads(s).items() if k not in ['visual_warnings','visual_overlay']},indent=2)+'\n')
# Remove obsolete feature tests; their originals remain in the frozen source copy.
for name in ['src/visual-warnings.mjs','tests/warnings.test.mjs']:
    p=(dst/name).resolve()
    assert p.is_relative_to(dst.resolve())
    p.unlink()
def adversarial(s):
    a=s.index('function warnedController()');b=s.index('function appendTrace(',a)
    replacement='''test('retired warning output and checkpoint state cannot annotate Solver context', () => {
  const c = create({visualWarnings:true}); plan(c);
  act(c,1); act(c,2); monitor(c,{verdict:'stalled'});
  plan(c,{label:'Alternative menu',warning:{frame_id:'F2',target:'Save',
    box:[.4,.4,.6,.6],cause:'disabled',confidence:.9,evidence_ids:['E1','E2']}});
  assert.equal(c.planner.state.active,'D2');
  assert.equal(c.memory.state.items.length,0);
  assert.equal('visual_warnings' in c.context('solver').payload,false);
  const state=c.snapshot();state.visualWarnings={items:[{id:'V1',style:'red_cross'}]};
  const restored=new SUZController({taskId:'adversarial',instruction,state});
  assert.equal('visualWarnings' in restored.snapshot(),false);
});

test('malformed memory list cannot partly mutate Monitor state', () => {
  const c=create();plan(c);act(c,1);c.context('monitor');const before=c.snapshot();
  assert.throws(()=>c.apply('monitor',{verdict:'progress',reason:'test',evidence_ids:['E1'],memories:{}}),/memories/);
  assert.deepEqual(c.snapshot(),before);
});

'''
    return s[:a]+replacement+s[b:]
edit('tests/controller-adversarial.test.mjs',adversarial)
def demo(s):
    s=cut(s,"                value['visual_warnings']=", "            if context['memory']:")
    s=s.replace("active_verification=False,route_feedback=False,semantic_completion_audit=False)","active_verification=False,route_feedback=False,semantic_completion_audit=False,visual_overlay=True,visual_warnings=True)")
    s=s.replace("summary['visual_warnings']==1 and len(summary['overlay_files'])==1", "summary['visual_warnings']==0 and len(summary['overlay_files'])==0")
    s=s.replace("state['overlay_messages']==1", "state['overlay_messages']==0")
    return s
edit('python/offline_demo.py',demo)
def visualtest(s):
    s=s.replace('render_overlay,diagnostic_crops','diagnostic_crops')
    s=cut(s,'    def test_overlay_keeps_original_size','    def test_crop_contains_source')
    s=s.replace('test_real_solver_receives_overlay_and_merged_planner_receives_raw_crops','test_legacy_flags_cannot_enable_overlay_and_planner_retains_raw_crops')
    s=s.replace("result['visual_warnings'],1", "result['visual_warnings'],0").replace("len(result['overlay_files']),1", "len(result['overlay_files']),0")
    s=s.replace("self.assertEqual(crops[1]['metadata']['source_frame'],'F1')", "self.assertEqual(crops[1]['metadata']['source_frame'],'F1')\n        self.assertEqual(crops[0]['metadata']['source_sha256'],hashlib.sha256(raw).hexdigest())\n        self.assertEqual(raw,image())")
    return s
edit('tests/test_visual.py',visualtest)
print(dst)
