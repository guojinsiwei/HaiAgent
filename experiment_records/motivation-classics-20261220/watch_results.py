"""Refresh aggregate receipts locally on the host. No LLM calls."""
from bank import *
import analyze,report,contextlib,io
def run():
    own=singleton('watch_results')
    last=-1
    while True:
        try:
            with contextlib.redirect_stdout(io.StringIO()):report.run()
            data=read(ROOT/'status.json')
            n=len(list((ROOT/'probes').glob('*/done.json')))
            if n!=last:
                analyze.main();last=n
            if (ROOT/'HOLD').exists():break
            s=data['dispatch'];g=data['grading']
            if not s['active'] and not g['active'] and (ROOT/'secondary.json').exists():
                r=read(ROOT/'secondary.json')
                if (len(r['complete'])+len(r['errors'])==len(r['eligible']) and not P('/proc',str(g['pid'])).exists()):break
            if not s['active'] and not g['active'] and (time.time()-(ROOT/'dispatch.json').stat().st_mtime)>10800:break
        except Exception as e:
            print(now(),'report error',type(e).__name__,redact(e),flush=True)
        time.sleep(60)
if __name__=='__main__':run()

