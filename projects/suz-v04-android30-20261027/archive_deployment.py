"""Archive only source and experiment evidence; never credentials or VM disks."""
import hashlib
import json
import pathlib
import sqlite3
import subprocess
import tarfile
import time

P = pathlib.Path('/data/share/lizh639')
N = P / 'suz-v04-android30-20261027'
PY = P / 'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
status_source = N / 'campaign_status.py'
source = status_source.read_text()
needle = "for row in read(H/'task-manifest.json')['tasks']:"
addition = """manual=read(N/'retro-repair-launch.json')
if manual.get('task') and manual.get('pid'):
 repairs[manual['task']]={'task':manual['task'],'stage':'launched_after_metadata_recovery','pid':manual['pid'],'receipt':'retro-repair-launch.json'}
"""
if addition not in source:
    source = source.replace(needle, addition + needle)
    compile(source, str(status_source), 'exec')
    status_source.write_text(source)
subprocess.run([str(PY), str(status_source)], check=True)
report = json.loads((N / 'progress-latest.json').read_text())
brief = {k: v for k, v in report.items() if k != 'task_records'}
notes = f"""SUZ v0.4 AndroidWorld30 部署与修复记录
快照时间：{time.strftime('%Y-%m-%d %H:%M:%S %z')}
当前统计：{json.dumps(brief, ensure_ascii=False)}

同一批历史30题，固定题目参数和种子；不按成绩挑题，不向模型提供旧答案。
CPU/KVM/软件渲染，所有模型角色统一 glm-5.3-flash；不使用GPU。
并行容量30，冷启动分批；结束的任务不占运行并发。
每题累计8元、全轮240元，包含辅助角色、重试和未结算请求的预留。
四项原始初始化失败均为零模型调用；各自真实预检后在独立初始化修复目录运行，同一题使用原预算桶。原失败记录保留。
四项：ExpenseAddMultipleFromMarkor、ExpenseDeleteSingle、RetroPlayingQueue、SimpleSmsSendReceivedAddress。
修复包括系统ANR识别、存储就绪检测、同一UI快照定位与点击，以及独立8GiB/8CPU启动资源；没有修改已运行任务代码。
Retro预检初始数据库缺少playing_queue的情况只记录为初始评分schema缺失；没有伪造预检官方分数，正式评分逻辑未修改。
Retro启动元数据KeyError已用实际预检记录校正，首次付费运行单独保存启动回执。

旧baseline：ASM引用和降级、输出恢复、启动计时、评分检查点、Clipper前置条件、原子初始化点击、窄范围HTTP400/1210一次恢复均已修复并做针对性测试。旧队列保持停止。
旧Agent S OSWorld缺失成绩已从保留虚机恢复官方评分0；新增模型调用0。
旧剪贴板题的易失状态无法从关机后虚机证明完整恢复，保留未评分；需要无提示从头重跑，本次未启动。
获准的旧SUZ HTTP400诊断只实际调用1次，14张原始图像请求成功，费用0.0545672元，计入原题8元桶，无GUI动作、无重解。
额外中性镜像试验未通过完整验证，未启用。

当前成绩包含正常未通过及步骤上限停止，不把低分统一归为工程问题。当前已评分结果不能证明新版有效。
正式结果与帧、原始模型响应继续保存在服务器各runs目录；本归档保存源代码、题单、修复证据、费用快照和结果索引，不复制密钥或虚拟机大盘。
canonical command: {PY} {N}/campaign_status.py
canonical output: {N}/progress-latest.json
"""
(N / 'DEPLOYMENT.txt').write_text(notes)
backup = N / 'accounting/budget-snapshot.sqlite'
with sqlite3.connect('file:' + str(N / 'accounting/budget.sqlite') + '?mode=ro', uri=True) as src:
    with sqlite3.connect(backup) as dst:
        src.backup(dst)

selected = set()
def add(p):
    if p.is_file():
        selected.add(p)

for name in ['DEPLOYMENT.txt', 'experiment.json', 'source-lock.json', 'launch-receipt.json',
             'build-receipt.json', 'progress-latest.json', 'verified-repairs-status.json',
             'retro-repair-launch.json', 'accounting/budget-snapshot.sqlite']:
    add(N / name)
for p in N.glob('*.py'):
    add(p)
for root in [N / 'SUZ/src', N / 'SUZ/python', N / 'SUZ/tests',
             N / 'environments/initialization-r2/harness',
             N / 'environments/initialization-r2/SUZ/src',
             N / 'environments/initialization-r2/SUZ/python']:
    if root.exists():
        for p in root.rglob('*'):
            if p.suffix in {'.py', '.mjs', '.js'} and '__pycache__' not in p.parts:
                add(p)
for env in ['androidworld', 'initialization-r2']:
    r = N / 'environments' / env
    for name in ['launch.py', 'runtime_guard.py', 'task-manifest.json', 'source-lock.json', 'ready-androidworld.json']:
        add(r / name)
    for p in (r / 'tasks').glob('*.json'):
        add(p)
    for p in (r / 'runs').rglob('result.json'):
        add(p)
for name in ['four-zero-call-proof.json', 'zero-call-repair-authorization-evidence.json',
             'infra-repairs-test.log', 'provider-recovery-tests.log', 'future-fixed-launch.py']:
    add(N / 'validation' / name)
old_repair = P / 'gui-deadline600-20261027/repair-applied-20261027'
if old_repair.exists():
    for p in old_repair.rglob('*'):
        if p.suffix in {'.py', '.mjs', '.js', '.json', '.txt', '.log'} and 'config' not in p.name.lower():
            add(p)
digest = {str(p.relative_to(P)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(selected)}
(N / 'archive-manifest.json').write_text(json.dumps(digest, indent=2))
add(N / 'archive-manifest.json')
archive = N / 'deployment-evidence-20261027.tar.gz'
with tarfile.open(archive, 'w:gz') as tf:
    for p in sorted(selected):
        tf.add(p, arcname=str(p.relative_to(P)), recursive=False)
print(json.dumps({'archive': str(archive), 'bytes': archive.stat().st_size, 'files': len(selected), 'status': brief}))
