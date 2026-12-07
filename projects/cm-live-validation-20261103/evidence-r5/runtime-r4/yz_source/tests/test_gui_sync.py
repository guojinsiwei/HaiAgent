import hashlib,io,json,tempfile,unittest
from PIL import Image,ImageDraw
from python.gui_sync import ObservationGate,difference
from python.ui_interruptions import classify_lines

def png(color='white',small=False):
    im=Image.new('RGB',(640,480),color)
    if small:ImageDraw.Draw(im).rectangle((300,220,310,230),fill='black')
    b=io.BytesIO();im.save(b,format='PNG');return b.getvalue()
class Clock:
    def __init__(self):self.t=0
    def now(self):return self.t
    def sleep(self,n):self.t+=n
class Reader:
    def __init__(self,frames):self.frames=list(frames);self.calls=0;self.actions=[]
    def get_screenshot(self):
        self.calls+=1;x=self.frames.pop(0) if len(self.frames)>1 else self.frames[0]
        if isinstance(x,Exception):raise x
        return x
    def step(self,action,pause):self.actions.append((action,pause));return {'screenshot':b'stale'},0,False,{}
class OCR:
    def __init__(self,loading=False):self.loading=loading;self.calls=0
    def inspect(self,b):
        self.calls+=1;return dict(status='ok',source_sha256=hashlib.sha256(b).hexdigest(),loading_hint=self.loading,interruptions=[])
def gate(clock,**kw):
    return ObservationGate({'gui_sync':{'enabled':True,'interval':.25,'min_wait':.5,'unchanged_grace':1.,
        'stable_samples':3,'max_wait':2.,**kw}},clock=clock.now,sleep=clock.sleep,ocr=OCR())

class SynchronizationTests(unittest.TestCase):
    def test_returns_final_stable_screen_instead_of_step_stale_image(self):
        c=Clock();e=Reader([png('red'),png('blue'),png('blue'),png('blue'),png('blue')]);g=gate(c)
        obs,*_=g.step(e,'click',{'screenshot':png()})
        self.assertEqual(obs['screenshot'],png('blue'));self.assertTrue(obs['observation_sync']['visual_stable'])
        self.assertEqual(e.actions,[('click',0)]);self.assertLess(c.t,2)
    def test_unchanged_screen_gets_grace_but_no_action_replay(self):
        c=Clock();e=Reader([png()]);obs,*_=gate(c).step(e,'click',{'screenshot':png()})
        self.assertGreaterEqual(c.t,1);self.assertEqual(e.actions,[('click',0)])
        self.assertFalse(obs['observation_sync']['changed_since_action'])
    def test_delayed_transition_within_grace_is_observed(self):
        c=Clock();e=Reader([png()]*4+[png('black')]*5)
        obs,*_=gate(c).step(e,'click',{'screenshot':png()})
        self.assertEqual(obs['screenshot'],png('black'))
    def test_perpetual_animation_returns_uncertainty_without_stopping_task(self):
        c=Clock();e=Reader([png('red'),png('blue')]*10)
        obs=gate(c).observe(e,{},previous=png())
        self.assertEqual(obs['observation_sync']['reason'],'sampling_window_elapsed')
        self.assertFalse(obs['observation_sync']['visual_stable']);self.assertLessEqual(c.t,2.01)
    def test_loading_text_overrides_pixel_stability(self):
        c=Clock();g=gate(c);g.ocr=OCR(True)
        obs=g.observe(Reader([png()]),{})
        self.assertFalse(obs['observation_sync']['visual_stable']);self.assertTrue(obs['observation_sync']['loading_hint'])
    def test_missing_frames_reacquired_without_reexecuting_action(self):
        c=Clock();e=Reader([b'invalid',RuntimeError('capture lost'),png(),png(),png(),png()])
        obs,*_=gate(c).step(e,'save',{'screenshot':png()})
        self.assertEqual(obs['observation_sync']['read_errors'],2);self.assertEqual(len(e.actions),1)
    def test_no_fresh_screenshot_raises_even_if_old_step_image_is_valid(self):
        c=Clock();e=Reader([b'bad'])
        with self.assertRaisesRegex(RuntimeError,'not replayed'):gate(c).observe(e,{'screenshot':png()})
        self.assertEqual(e.actions,[])
    def test_small_local_motion_survives_global_average(self):
        d=difference(png(),png(small=True));self.assertLess(d['mean'],.003);self.assertGreater(d['max_tile'],.018)
    def test_dimension_change_is_not_stable(self):
        b=io.BytesIO();Image.new('RGB',(320,240),'white').save(b,format='PNG')
        self.assertTrue(difference(png(),b.getvalue())['resized'])
    def test_ocr_recheck_detects_dialog_appearing_during_analysis(self):
        c=Clock();e=Reader([png()]*3+[png('black')]*8)
        obs=gate(c).observe(e,{})
        self.assertEqual(obs['screenshot'],png('black'))
        self.assertEqual(obs['observation_sync']['source_sha256'],hashlib.sha256(png('black')).hexdigest())
    def test_baseline_opt_out_keeps_existing_execution(self):
        c=Clock();e=Reader([png()]);g=ObservationGate({'mode':'opencua_baseline','gui_sync':{'enabled':True}},clock=c.now,sleep=c.sleep)
        obs,*_=g.step(e,'click',{})
        self.assertEqual(e.actions,[('click',2)]);self.assertEqual(e.calls,0);self.assertEqual(obs['screenshot'],b'stale')
    def test_sync_logs_do_not_award_success_or_dispatch_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            c=Clock();g=gate(c);g.directory=__import__('pathlib').Path(d)
            obs=g.observe(Reader([png()]),{})
            row=json.loads((g.directory/'observation-events.jsonl').read_text())
            self.assertEqual(row['automatic_gui_actions'],0);self.assertEqual(row['application_ready'],'unverified')
            self.assertEqual(row['source_sha256'],hashlib.sha256(obs['screenshot']).hexdigest())

class InterruptionTests(unittest.TestCase):
    def rows(self,*texts):return [{'text':t,'box':[200,100+i*45,500,125+i*45]} for i,t in enumerate(texts)]
    def test_permission_confirmation_and_update_classification(self):
        for kind,lines in [('permission_request',self.rows('This website wants to access your camera','Allow Block')),
                           ('unsaved_confirmation',self.rows('Save changes?','Save Discard Cancel')),
                           ('update_notice',self.rows('Software update available','Install Later')),
                           ('advertisement',self.rows('Sponsored special offer','Close'))]:
            result=classify_lines(lines)['interruptions'];self.assertEqual(result[0]['kind'],kind)
            self.assertFalse(result[0]['automatic_action'])
    def test_isolated_article_keyword_is_not_an_auto_popup(self):
        self.assertEqual(classify_lines(self.rows('An article about software update available notifications'))['interruptions'],[])
    def test_far_away_button_does_not_validate_popup(self):
        rows=self.rows('Software update available');rows.append({'text':'Install Later','box':[200,800,500,830]})
        self.assertEqual(classify_lines(rows)['interruptions'],[])
    def test_loading_sentence_in_document_does_not_trigger_loading_wait(self):
        self.assertFalse(classify_lines(self.rows('This article explains loading a document'))['loading_hint'])
        self.assertTrue(classify_lines(self.rows('Loading...'))['loading_hint'])
