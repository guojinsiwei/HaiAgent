"""Read the registered 12 triplets. --after waits for their terminal receipts once."""
import json, os, sys, time
from pathlib import Path
from status import ARMS, ROOT, read, report, supervisor_alive

HERE = Path(__file__).resolve().parent

def summarize(s):
    paired, joint, scores = s['paired'], s['joint'], s['scores']
    n=paired['count']
    assert len(scores)==n and 0 <= n <= 12
    passed=paired['passes']
    lead=[a for a in ARMS if passed[a]==max(passed.values())] if n else []
    lines=['# Delta 三组整题对照','',s['time']+'，三组共同有效 %d/12 题，共同通过 %d 题。'%(n,joint['count']),'']
    if n<12:lines+=['当前为部分结果，尚未完成全部三组配对。','']
    if n:
        lines+=['按共同有效题目的通过数，'+'、'.join(lead)+(' 并列。' if len(lead)>1 else ' 领先。'),'']
    lines+=['| 版本 | 通过 | 成功率 | 同题 Token | 共过 Token |','|---|---:|---:|---:|---:|']
    for a in ARMS:
        rate=f'{100*passed[a]/n:.1f}%' if n else '—'
        common=f"{joint['tokens'][a]:,}" if joint['count'] else '—'
        lines.append(f"| {a} | {passed[a]}/{n} | {rate} | {paired['tokens'][a]:,} | {common} |")
    for a in ('delta','v2'):
        gain=[t for t,v in scores.items() if v['v3']>v[a]]
        loss=[t for t,v in scores.items() if v['v3']<v[a]]
        lines+=['',f"v3 对 {a} 多通过 {len(gain)} 题（{'、'.join(gain) or '无'}），少通过 {len(loss)} 题（{'、'.join(loss) or '无'}）。"]
    lines+=['','| 题 | Delta | v2 | v3 |','|---|---:|---:|---:|']
    for task,v in scores.items():
        lines+=['| '+task+' | '+' | '.join(str(v[a]) for a in ARMS)+' |']
    lines+=['','计入各组所有已结算的物理请求。模型身份按角色记录，具体版本未披露时保留空值。','']
    for a in ARMS:
        grp=s['arms'][a]
        ids=sorted({v.get('returned_model') or '未返回' for v in s['versions'] if v['arm']==a})
        lines.append(f"- {a} 返回 {', '.join(ids) or '待核验'}。角色调用 {dict(grp['roles'])}。")
    v=s['arms']['v3']
    lines+=['',f"v3 已记录的诊断来源 {dict(v['origins'])}，触发原因 {dict(v['triggers'])}。"]
    for r in s['problems']:
        if r.get('state')!='running':
            lines+=['',f"待核验 {r.get('task')} {r.get('arm','')} {r.get('failure','')} {r.get('issues',[])}"]
    return '\n'.join(lines)+'\n'

def save(path,content):
    tmp=path.with_suffix(path.suffix+f'.{os.getpid()}.tmp')
    tmp.write_text(content,encoding='utf8')
    os.replace(tmp,path)

def main():
    os.umask(0o077)
    if '--after' not in sys.argv:
        print(summarize(report(details=True)))
        return
    while True:
        state=read(ROOT/'admissions.json')
        rows=state.get('rows',[])
        if (len(rows)==36 and all(r['state'] in ('done','engineering_failure') for r in rows)) or (
            state and not supervisor_alive(state.get('supervisor_identity') or {})):
            break
        if (HERE/'STOP').exists():
            return
        time.sleep(45)
    s=report(details=True)
    stem='comparison' if s['paired']['count']==12 else 'partial'
    save(HERE/(stem+'.json'),json.dumps(s,ensure_ascii=False,indent=2)+'\n')
    save(HERE/(stem+'.md'),summarize(s))

if __name__=='__main__':
    main()
