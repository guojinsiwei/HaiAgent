"""Prepare review-only candidates; no remote access or mutations."""
import collections
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parent
def read(name):return json.loads((ROOT/name).read_text(encoding='utf-8-sig'))
inventory=read('remaining-images.json')
df=read('remaining-df-images.json')['df']
provenance=read('trial-provenance.json')
usage={r['Id']:r for r in df['Images']}
known=collections.defaultdict(list)
for metadata in provenance['metadata']:
    records=metadata['records']
    if metadata['path'].endswith('/images.json') and isinstance(records,list):
        for r in records:
            if r.get('image'):known[r['image']].append(metadata['path'])
    elif metadata['path'].endswith('/preparation.json') and isinstance(records,dict):
        for ref in records.get('transport_refs',{}).values():known[ref].append(metadata['path'])
groups=collections.defaultdict(list)
uncertain_lhtb=[]
recent=[]
for r in inventory['images']:
    tags=r.get('RepoTags') or []
    evidence=sorted({path for ref in tags for path in known.get(ref,[])})
    category=None
    if any(ref.startswith('dockerproxy.net/alexgshaw/') for ref in tags) and evidence:
        category='B1'
    elif any('/lhtb-' in ref for ref in tags):
        if evidence:category='B2'
        else:uncertain_lhtb.append(r)
    elif tags==['spider2-dbt-smoke2-20261003/runtime:1'] and (r.get('Labels') or {}).get('experiment')=='spider2-dbt-smoke2-20261003':
        category='B3'
        evidence=['image experiment label; local experiment_records/spider2-dbt-smoke2-20261003/README.md']
    project=(r.get('Labels') or {}).get('com.docker.compose.project','').lower()
    trial_keys=[k for k in provenance['trials'] if project==k or project.startswith(k+'__')]
    if trial_keys:
        recent.append(dict(id=r['Id'],tags=tags,paths=[p for k in trial_keys for p in provenance['trials'][k]]))
    if category and not r['Containers']:
        u=usage[r['Id']]
        groups[category].append(dict(id=r['Id'],tags=tags,digests=r.get('RepoDigests',[]),descriptor=r['Descriptor'],
            size_bytes=u['Size'],shared_size_bytes=u['SharedSize'],exclusive_size_bytes=u['Size']-u['SharedSize'],
            container_references=r['Containers'],evidence=evidence))
assert len(groups['B1'])==36 and len(groups['B2'])==15 and len(groups['B3'])==1
summary={k:dict(count=len(rs),virtual_GiB=sum(r['size_bytes'] for r in rs)/2**30,
    exclusive_GiB=sum(r['exclusive_size_bytes'] for r in rs)/2**30) for k,rs in groups.items()}
swerebench=[r for r in df['Images'] if any(ref.startswith('swerebenchv2/') for ref in r.get('RepoTags') or [])]
manifest=dict(observed_at=inventory['time'],status='REVIEW ONLY; no deletion authorized for these groups',
    description='Historic experiment images with no current container references; public image caches may also be reused by other server users.',
    size_note='Size - SharedSize is Docker-reported exclusive per-image content. Group-internal shared layers are excluded, and filesystem free-space recovery must be measured after deletion. This is not a promise of exact recovery.',
    summary=summary,groups=groups,recent_tb4_not_included=recent,
    unconfirmed_lhtb=[dict(id=r['Id'],tags=r['RepoTags']) for r in uncertain_lhtb],
    administrator_review_swerebench=dict(count=len(swerebench),exclusive_GiB=sum(r['Size']-r['SharedSize'] for r in swerebench)/2**30,
        ownership='Unknown; not a personal cleanup candidate until ownership and future use are confirmed'))
(ROOT/'B-other-image-candidates.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
titles={'B1':'旧 TerminalBench 2（2026-09-25 固定 36 题）','B2':'LHTB 公共任务基础镜像（已匹配本人记录的 15 个）','B3':'Spider2-DBT 2026-10-03 试跑运行时'}
lines=['剩余镜像清理候选（本轮只读检查，未删除）',f'清单时间：{inventory["time"]}；剩余镜像：{len(inventory["images"]):,} 个。','',
       '以下三组均无当前容器引用。公共基础镜像可能被其他用户复用；删除后重跑需重新下载或构建。',
       '独占空间为 Docker Size - SharedSize 的统计参考值，不计组内共享层；实际可释放空间以清理前后磁盘差值为准。','']
for key in ('B1','B2','B3'):
    rs=groups[key];s=summary[key]
    lines += [f'{key}：{titles[key]}',f'数量：{s["count"]}；标称合计：{s["virtual_GiB"]:.2f} GiB；报告独占层合计：{s["exclusive_GiB"]:.2f} GiB。']
    for r in sorted(rs,key=lambda x:x['exclusive_size_bytes'],reverse=True):
        lines.append(f'  独占 {r["exclusive_size_bytes"]/2**30:.3f} GiB；标称 {r["size_bytes"]/2**30:.3f} GiB；{r["tags"][0]}')
    lines.append('')
total=sum(s['exclusive_GiB'] for s in summary.values())
lines += [f'上述本人历史实验候选：共 52 个镜像，报告独占层合计 {total:.2f} GiB。',
          f'近期 TB4 任务镜像：{len(recent)} 个已与本人 trial 目录匹配，未列入 B1/B2/B3；是否结束或需续跑，应单独确认。',
          '另有两个同类 LHTB 镜像（su2-airfoil、spice-ephemeris）未匹配到本人镜像记录，未纳入 B2。','',
          f'管理员核对项：swerebenchv2 镜像 {len(swerebench)} 个，报告独占层约 {manifest["administrator_review_swerebench"]["exclusive_GiB"]:.2f} GiB，归属不明，不列入本人可直接清理范围。',
          '逐镜像 ID、摘要、全部标签和归属依据：B-other-image-candidates.json。']
(ROOT/'其他镜像清理候选.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')
print(json.dumps(dict(summary=summary,total_exclusive_GiB=total,recent_tb4_count=len(recent),admin_swerebench=manifest['administrator_review_swerebench']),ensure_ascii=False,indent=2))
