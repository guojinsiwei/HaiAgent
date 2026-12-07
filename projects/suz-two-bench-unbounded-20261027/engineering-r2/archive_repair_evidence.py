"""Archive safe repair evidence and preserve original-result checksums."""
import hashlib,json,pathlib,sqlite3,tarfile,time
P=pathlib.Path('/data/share/lizh639');C=P/'gui-methods-transport-r2-20261027';F=C/'opencua-r1';Q=P/'suz-two-bench-unbounded-20261027';M=P/'gui-methods-3x80-20261026/opencua-r1'
assert json.loads((C/'validated.json').read_text())['passed']
plan=json.loads((Q/'control/engineering-repair-plan.json').read_text());state=json.loads((Q/'queue-state.json').read_text());jobs=json.loads((Q/'comparison-jobs.json').read_text());records=[]
for tag in plan['target_tasks']:
 method,b,task=tag.split('/',2);key=next(str(i) for i,j in enumerate(jobs) if (j['method'],j['benchmark'],j['task'])==(method,b,task));row=state['rows'][key]
 old=M/'environments'/b/method/'runs'/method/task;new=F/'environments'/b/method/'runs'/method/task
 artifacts={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in old.iterdir() if p.is_file() and p.name in ['result.json','worker-status.json','cost-ledger.jsonl','model-responses.jsonl','last-observation.png']}
 hist=Q/'engineering-repair-history/engineering-r2'/(key+'.json');proof=json.loads(hist.read_text()) if hist.exists() else {}
 if proof.get('original_result_sha256'):assert artifacts['result.json']==proof['original_result_sha256'],'Original result changed'
 records.append(dict(task=tag,queue_key=key,stage=row['stage'],revision=row.get('engineering_repair_revision'),original=str(old),rerun=str(new),original_artifacts=artifacts))
(C/'six-repair-status.json').write_text(json.dumps(dict(time=time.time(),records=records),ensure_ascii=False,indent=2))
with sqlite3.connect('file:'+str(C/'accounting/budget.sqlite')+'?mode=ro',uri=True) as src:
 with sqlite3.connect(C/'validation/budget-snapshot.sqlite') as dst:src.backup(dst)
status=json.loads((Q/'status.json').read_text());canary=json.loads((C/'validation/provider-canary/receipt.json').read_text())
text='''两benchmark工程修复与补跑记录
北京时间：%s
独立修复版本：%s
原活动版本：%s（未修改）
原6项故障：4项接口响应解析/传输异常；2项CPU虚机启动后截图服务始终无法连接。
传输修复：识别实际JSON/SSE格式，正确处理末尾无空行/无DONE但有完整finish+官方usage的响应；缺少usage或finish仍拒绝执行。一次有预算约束的非流式恢复保留旧未知费用预留，不重复执行GUI动作。新增错误格式、字节数和哈希诊断，不记录密钥。
因原失败日志没有保存原始响应，无法唯一断言四项失败均由某一种SSE格式引起；已修复可复现的兼容缺口并验证恢复链路。
虚机修复：仅在新副本提高客户机RAM至6GiB/容器8GiB，冷启动串行化，保留CPU/KVM和官方镜像、初始化、评分逻辑。
验证：11项解析测试、4项实际计费器恢复测试、3项补跑接入测试通过；真实流式/非流式各1次通过，费用%.8f元，计入原ASM故障题8元桶。
两项原启动故障题均完成真实重置、连续GUI操作和官方评分预检；Web环境实际预检通过。物理预检不调用模型。
补跑：验证通过才放行；干净初始环境、无旧答案或轨迹提示。原结果和日志留在原路径，新的结果存独立副本路径。
预算：仍是原每题累计8元、基线原总上限5760元；包括历史运行、辅助角色、验证与补跑。未知费用不退款、不扩大额度。
队列：%d/%d并发，复用原24个运行子进程；没有停止或修改其他运行任务。后续未开始及同类故障项也可使用验证后的修复副本，每题每修复版本只补跑一次。
六项状态：%s
'''%(time.strftime('%Y-%m-%d %H:%M:%S',time.gmtime(time.time()+28800)),F,M,canary['accounted_cny'],status['own_active'],status['max_active'],json.dumps(records,ensure_ascii=False))
(C/'REPAIR-REPORT.txt').write_text(text)
files=[]
for p in C.rglob('*'):
 if not p.is_file() or p.is_symlink():continue
 if any(v in p.parts for v in ['secrets','secret','accounting','runs','preflight','preflights','assets','vm','OSWorld','.venv','sites','archives','__pycache__','fixed-memory']):continue
 if p.suffix in ['.py','.json','.mjs','.txt','.log','.sqlite'] and p.stat().st_size<2_000_000:files.append(p)
for p in (Q/'engineering-repair-history/engineering-r2').glob('*.json'):files.append(p)
with tarfile.open(C/'repair-evidence.tar.gz','w:gz') as tf:
 for p in files:tf.add(p,arcname=str(p.relative_to(P)),recursive=False)
print(json.dumps(dict(report=str(C/'REPAIR-REPORT.txt'),records=records,archive_bytes=(C/'repair-evidence.tar.gz').stat().st_size),ensure_ascii=False))
