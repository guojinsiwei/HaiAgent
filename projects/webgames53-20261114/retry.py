"""One independent supplemental attempt per terminal engineering failure."""
import json,time,concurrent.futures,sys
from coordinator import R,job
tasks=json.loads((R/'base53.json').read_text())
def lane(m,h):
    while True:
        done=True
        for t in tasks:
            tid=t['id'];slug='maze-all' if tid=='maze/*' else tid
            d=R/'dispatch'/m/slug
            p=d/'result.json'
            if not p.exists():
                if not (d/'relay-error.txt').exists():done=False
                continue
            try:r=json.loads(p.read_text())
            except ValueError:done=False;continue
            if r.get('error') and r.get('score') is None and not (R/'retry-once'/m/slug).exists():job(h,m,tid,True)
        if done:return
        time.sleep(8)
if __name__=='__main__':
    lanes=([('agent-s3','surf3-new'),('zh-b','surf3-new')]*2 if 'surf' in sys.argv else [('agent-s3','cubestudio_container'),('zh-b','cubestudio_container2')]*2)
    with concurrent.futures.ThreadPoolExecutor(len(lanes)) as pool:
        list(pool.map(lambda a:lane(*a),lanes))
