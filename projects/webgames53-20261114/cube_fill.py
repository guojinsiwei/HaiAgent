import concurrent.futures,json,sys
from coordinator import R,job
tasks=json.loads((R/'base53.json').read_text())
def lane(host,method):
    for task in tasks:
        tid=task['id']; slug='maze-all' if tid=='maze/*' else tid
        if not (R/'dispatch'/method/slug).exists():job(host,method,tid)
if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda hm:lane(*hm),[('cubestudio_container2','zh-b')]*3))
