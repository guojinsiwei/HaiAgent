"""Build a local review manifest from read-only observations. No SSH or deletion."""
import collections
import datetime
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / name).read_text(encoding='utf-8-sig'))


def rows(text):
    return {p: int(n) for line in text.splitlines() if '\t' in line for n, p in [line.split('\t', 1)]}


images = read('images.json')['images']
ownership = read('ownership.json')['owned']
final = read('final-state.json')
storage = read('storage.json')
details = read('details.json')
owners = collections.defaultdict(list)
for record in ownership:
    if record['uid'] == 1016:
        owners[record['owner']].append(record)
used = {c['ImageID'] for c in final['containers']}
candidates = []
groups = collections.defaultdict(list)
for image in images:
    tags = image.get('RepoTags') or []
    if not tags or not all(t.startswith('lhtb-branch-') for t in tags):
        continue
    owner = (image.get('Labels') or {}).get('org.bestfgs.lhtb.trial')
    journals = [r for r in owners.get(owner, []) if image['Id'] in r['images']]
    if not journals or image['Id'] in used:
        continue
    working_dir = (image.get('Labels') or {}).get('com.docker.compose.project.working_dir', '')
    label_root = re.match(r'(/var/tmp/lizh639-[^/]+|/mnt/sdb/home/lizh639/[^/]+)(?:/|$)', working_dir)
    source_experiment = label_root.group(1) if label_root else None
    journal = next((r for r in journals if source_experiment and r['path'].startswith(source_experiment + '/')), journals[0])
    path = journal['path']
    prefix = '/mnt/sdb/home/lizh639/' if path.startswith('/mnt/sdb/home/lizh639/') else '/var/tmp/'
    experiment = source_experiment or prefix + path[len(prefix):].split('/')[0]
    record = dict(id=image['Id'], tags=tags, owner=owner, ownership_record=path,
                  experiment=experiment, created_utc=datetime.datetime.fromtimestamp(image['Created'], datetime.timezone.utc).isoformat(),
                  container_references=0, virtual_size_bytes=image['Size'])
    candidates.append(record)
    groups[experiment].append(record)

assert len(candidates) == 22095, len(candidates)
assert len({r['id'] for r in candidates}) == len(candidates)
manifest = dict(server='BC-Server01', account='lizh639', uid=1016,
                observed_at=final['time'], action='REVIEW ONLY; NOT APPROVED; NOTHING DELETED',
                category='A', description='Owned historic LHTB Docker branch snapshots',
                count=len(candidates), actual_reclaimable_bytes=None,
                reclaimability_note='Docker /system/df timed out after 480 seconds. Virtual sizes include shared layers and must not be summed as physical savings.',
                impact='Intermediate Docker snapshot restoration will be lost. Host experiment files, grades, sources, logs, base images, other users containers and volumes are outside category A.',
                images=candidates)
(ROOT / 'A-owned-snapshot-candidates.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')

home_rows = rows(storage['home_du']['stdout'])
temp_rows = rows(storage['/var/tmp']['stdout'])
detail_rows = rows(details['du']['stdout'])
background = final['background_user_processes']
rss = sum(p['rss_bytes'] for p in background)
lines = [
    '学院服务器资源检查与待批准清理清单',
    f'检查时间：{final["time"]}；服务器 BC-Server01 / 172.16.108.236；账号 lizh639 (UID 1016)',
    '状态：仅检查；尚未批准；没有删除、停止、下载或修改服务器数据。',
    '',
    '资源概况',
    f'主目录 /mnt/sdb/home/lizh639：{home_rows[storage["home"]] / 2**30:.2f} GiB。/home/lizh639 为同一挂载目录，不重复计数。',
    f'系统盘 /var/tmp 下本人所属顶层目录：至少 {sum(temp_rows.values()) / 2**30:.2f} GiB。少量子目录无读取权限，数字为下限。',
    f'以上普通目录合计至少 {(home_rows[storage["home"]] + sum(temp_rows.values())) / 2**30:.2f} GiB，不含共享 Docker 存储。',
    f'排除本次检查进程后，账号后台进程 RSS 合计 {rss / 2**20:.2f} MiB；主要是桌面/音频服务，未发现实验计算进程。',
    f'当前 Docker 运行容器 0；停止容器 {len(final["containers"])}，挂载路径表明属于另一位用户，不列入清理。未发现 NVIDIA GPU 设备。',
    '', final['disk']['stdout'],
    'Docker 镜像及 containerd 存储均位于系统盘。系统盘普通用户可用空间为 0，数据盘仍有约 226 GiB。',
    '磁盘 inode 尚有余量，告急来自容量。全机内存约 503 GiB，可用约 468 GiB，内存目前不紧张。',
    '',
    'A：建议优先批准：历史 LHTB 分支快照镜像',
    f'精确候选：{len(candidates):,} 个镜像，{len(groups)} 个实验目录，{len({r["owner"] for r in candidates})} 个实验所有权标识。',
    f'占本次镜像清单 {len(images):,} 个镜像的 {len(candidates) / len(images) * 100:.2f}%。',
    '每个镜像均满足：镜像标签 org.bestfgs.lhtb.trial 匹配本人 UID 1016 的 owned.json；精确镜像 ID 位于该记录 images 数组中；当前不存在引用该镜像的容器。',
    '创建时间：2026-09-26 至 2026-10-03。',
    '影响：删除后不能从这些中间 Docker 快照恢复实验；不删除主机实验文件、代码、日志、评分结果、基础镜像、他人容器或卷。',
    '实际可释放 GiB：未能精确测得，Docker /system/df 统计 480 秒后超时。镜像标称大小重复计算共享层，不能直接求和作为可释放空间。',
    '逐镜像清单：A-owned-snapshot-candidates.json（ID、标签、所属实验、owned.json 路径）。',
    '',
]
for experiment, rs in sorted(groups.items(), key=lambda kv: len(kv[1]), reverse=True):
    lines.append(f'{len(rs):6,d} 个  {experiment}')

lines += ['', 'B：可选，确认备份后才可删除的历史实验目录（与 A 完全独立）',
          '以下目录包含结果、日志、提交源码或评分材料。整目录删除会丢失这些材料；当前仅列出，不建议未经备份直接删除。']
for path in [
    '/var/tmp/lizh639-longcli-lats-taco-recovery2-20261007',
    '/var/tmp/lizh639-lats-recovery3-six-20261008',
    '/var/tmp/lizh639-longcli-v6-raw-paired10-20261001',
    '/var/tmp/lizh639-spider2-dbt-smoke2-20261003',
    '/var/tmp/lizh639-longcli-dsh20-repair2-20261005',
    '/var/tmp/lizh639-lats-recovery4-two-20261008',
    '/mnt/sdb/home/lizh639/longcli-resume-five-20261007',
    '/mnt/sdb/home/lizh639/longcli-dh-controls-paired40-20261008',
    '/mnt/sdb/home/lizh639/longcli-dh-large20-20261007',
]:
    size = (temp_rows if path.startswith('/var/tmp/') else home_rows)[path]
    lines.append(f'{size / 2**30:7.2f} GiB  {path}')

lines += ['', 'C：可重新下载/构建的本人缓存与离线依赖（主要释放数据盘）',
          '删除后下次运行可能需要重新联网下载。uv 缓存存在与环境共享的硬链接，目录 du 大小不等于删除后释放空间。']
for path in [
    '/mnt/sdb/home/lizh639/.cache/pip',
    '/mnt/sdb/home/lizh639/.npm/_cacache',
    '/mnt/sdb/home/lizh639/terminalbench-v14-setup/offline-cache',
    '/mnt/sdb/home/lizh639/terminalbench-v14-setup/offline-source',
]:
    size = rows(details['cache']['stdout']).get(path, detail_rows.get(path))
    lines.append(f'{size / 2**30:7.3f} GiB  {path}')

lines += ['', '保留范围：2026-10-11 至 2026-10-14 的 TB4 实验及其运行环境、共享基础镜像、其他用户镜像/容器、无法确认归属的卷，均不纳入 A。',
          '建议审批：先只批准 A。执行时仍应重新核对容器引用，按精确镜像 ID 删除，完成后复测 df；不使用全局 prune。',
          '', '原始只读证据：images.json、ownership.json、storage.json、details.json、final-state.json。']
(ROOT / '清理审批清单.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
summary = dict(candidate_count=len(candidates), groups=len(groups), owners=len({r['owner'] for r in candidates}),
               ordinary_storage_GiB=(home_rows[storage['home']] + sum(temp_rows.values())) / 2**30,
               background_rss_MiB=rss / 2**20, background_processes=background)
print(json.dumps(summary, ensure_ascii=False, indent=2))
