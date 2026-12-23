"""Record disagreement between upstream trajectory judgements and submission receipts."""
from bank import *
def main():
    p=mkplan()
    memory=memories(p)
    assert len(memory)==30
    pairs=read(PAIRS)
    src={}
    for t in p['sources']:
        meta=read(BANK/t/'memory.json')
        receipt=read(solved('source',t)/'solved.json')
        src[t]=dict(predicted_success=meta['success'],items=len(meta['items']),status=receipt['status'],
            bytes_submitted=receipt['patch_bytes'],targets=[task for task in p['tasks'] if pairs[task]==t],
            no_patch_success=meta['success'] and receipt['patch_bytes']==0)
    mark=[t for t in p['tasks'] if src[pairs[t]]['no_patch_success']]
    seen={}
    for t in p['tasks']:
        for d in paths('rb',t):
            if not (d/'calls.jsonl').exists():continue
            ok=[r for r in map(json.loads,(d/'calls.jsonl').read_bytes().splitlines()) if r['event']=='ok' and r['step']==0]
            if not ok:continue
            body=read(d/'exchanges'/(ok[0]['uid']+'.json'))['body']
            assert body['messages'][0]['content'].endswith(memory[t])
            assert body['temperature']==.3 and body['model']==p['config']['model']
            assert sha(memory[t].encode())==read(d/'started.json')['memory_sha']
            seen[t]=dict(source=pairs[t],matched=True,first_uid=ok[0]['uid'])
    out=dict(at=now(),plan=p['id'],seal=sha(SEAL.read_bytes()),sources=src,flagged_targets=mark,checked=seen)
    save(ROOT/'source-audit.json',out)
    print(len(mark),mark,list(seen))
if __name__=='__main__':main()

