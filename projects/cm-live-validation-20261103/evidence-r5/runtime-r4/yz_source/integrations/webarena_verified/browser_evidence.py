"""Evaluation-only capture of actual browser state; never feeds the agent."""
import json,time
from pathlib import Path
from urllib.parse import urlsplit

class RequestDrain:
    def __init__(self,context):
        self.context=context;self.pending={};self.finished=[]
        context.on('request',self.started)
        context.on('requestfinished',lambda r:self.ended(r,False))
        context.on('requestfailed',lambda r:self.ended(r,True))
    def started(self,r):
        if r.method not in ('GET','HEAD','OPTIONS'):
            self.pending[id(r)]={'url':r.url,'method':r.method,'started':time.time()}
    def ended(self,r,failed):
        row=self.pending.pop(id(r),None)
        if row:self.finished.append({**row,'failed':failed,'finished':time.time()})
    def wait(self,out,timeout=600,quiet=3):
        start=time.monotonic();idle=None
        while time.monotonic()-start<timeout:
            pages=[p for p in self.context.pages if not p.is_closed()]
            if not pages:break
            pages[0].wait_for_timeout(200)
            if self.pending:idle=None
            elif idle is None:idle=time.monotonic()
            elif time.monotonic()-idle>=quiet:break
        receipt={'passed':not self.pending,'pending':list(self.pending.values()),'settled':self.finished,'wait_seconds':time.monotonic()-start}
        Path(out,'request-drain.json').write_text(json.dumps(receipt,indent=2))
        if self.pending:raise TimeoutError('Business requests still pending; see request-drain.json')
        return receipt

FORM_JS=r'''() => Array.from(document.forms).filter(f => f.getClientRects().length && !f.querySelector('input[type=password]')).map(f => ({
  url:location.href, id:f.id, action:f.action,
  fields:Array.from(new FormData(f).entries()).filter(([k,v]) => typeof v === 'string' && !/token|csrf|form_key|password/i.test(k))
}))'''

def capture_forms(context,out):
    """Record real DOM values via aborted real fetches in Chromium's HAR.

    The dummy endpoint never reaches the application. This mirrors the
    benchmark's form-state event channel, and never submits the actual form.
    Only the official evaluator's form identifier selects the DOM object.
    Expected field values never enter this collector or the agent input.
    """
    out=Path(out);records=[]
    spec=out/'evidence-config.json'
    targets=json.loads(spec.read_text()).get('form_ids',[]) if spec.exists() else []
    if len(targets)>1:raise ValueError('Multiple form targets cannot share the official latest-event channel')
    context.route('**/dummy_bin',lambda route:route.abort())
    try:
        for page in list(context.pages):
            if page.is_closed() or urlsplit(page.url).scheme not in ('http','https'):continue
            forms=page.evaluate(FORM_JS)
            if forms:page.screenshot(path=str(out/('form-state-'+str(len(records))+'.png')))
            for form in forms:
                if not form['id'] or form['id'] not in targets:
                    records.append({**form,'capture':'not_evaluator_target'});continue
                # Preserve actual DOM id; official normalizer handles punctuation.
                fields=[['form_id',form['id']]]+form['fields']
                outcome=page.evaluate('''async fields => {
                    try {await fetch('/dummy_bin',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams(fields)});return 'unexpected_response';}
                    catch(e){return 'aborted';}
                }''',fields)
                records.append({**form,'capture':outcome,'transport':'actual_browser_fetch_aborted_by_route'})
                if outcome!='aborted':raise RuntimeError('Form evidence endpoint unexpectedly responded')
        (out/'form-state.json').write_text(json.dumps({'evaluation_only':True,'forms':records},ensure_ascii=False,indent=2))
    finally:context.unroute('**/dummy_bin')

def finalize_browser(env):
    env.request_drain.wait(env.directory)
    capture_forms(env.context,env.directory)
