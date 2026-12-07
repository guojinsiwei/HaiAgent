from pathlib import Path
import concurrent.futures,json,os,sys,time
R=Path(__file__).resolve().parent
sys.path[:0]=[str(R/'deps'),str(R/'runtime/yz_source')]
def one(name):
    from python.miniwob_adapter import MiniwobEnvironment
    env=MiniwobEnvironment(name,20261105);task={};started=time.time()
    try:
        obs=env.reset(task);assert obs['screenshot'] and task['instruction']
        (R/(name+'-smoke.png')).write_bytes(obs['screenshot'])
        nxt,_,_,_=env.step('pyautogui.click(5,5)\npyautogui.sleep(0.1)')
        assert nxt['screenshot'] and env.evaluate() in (0,1)
        return {'task':name,'pid':os.getpid(),'started':started,'finished':time.time(),'goal':task['instruction'],'passed':True}
    finally:env.close()
if __name__=='__main__':
    names=['form-sequence-3','search-engine','email-inbox-forward','navigate-tree']
    with concurrent.futures.ProcessPoolExecutor(max_workers=4) as pool:rows=list(pool.map(one,names))
    overlap=max(r['started'] for r in rows)<min(r['finished'] for r in rows)
    report={'passed':all(r['passed'] for r in rows) and len({r['pid'] for r in rows})==4 and overlap,'concurrent_workers':4,'overlap':overlap,'model_calls':0,'rows':rows}
    (R/'smoke.json').write_text(json.dumps(report,indent=2));print(json.dumps(report))
