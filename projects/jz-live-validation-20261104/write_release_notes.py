from pathlib import Path
import json
R=Path(__file__).resolve().parent;JZ=R.parent/'JZ'
v=json.loads((JZ/'artifacts/LOCAL-VALIDATION.json').read_bytes());assert v['all_passed']
p=json.loads((JZ/'package.json').read_bytes());p['version']='0.9.2-dev';(JZ/'package.json').write_text(json.dumps(p,indent=2)+'\n')
notes='''# JZ 接入修复（0.9.2-dev）

本版修复任务后学习、真实轨迹裁剪及冻结评测接入，保留完整主工作流进化与原发布门控。

任务结束后，学习有独立的有限时限（默认600秒，最多1800秒），费用、请求数和未知预留持续累计；窗口只允许学习，不能恢复解题或反复重置。裁剪轨迹优先保留原始已接受事件与协作事件，再填充最近记录，原事件索引和证据引用保持可核实。完整主图学习的输出额度可到32K，始终受模型配置、累计请求和费用约束。

真实执行和冻结评测现在共用 native_proposal 动作解析，统一产生原生操作结构与客观命令；HLD动作门控、完成验收、输入一致性与发布阈值均保留。打包补齐许可证和运行配置数据。

681项离线测试全部通过：Node管理106、Node运行时250、Python管理115、Python原生回归207、桥接3。源码锁：SOURCEHASH。

真实验证目录为 ../jz-live-validation-20261104。已从真实轨迹提炼任务/协作经验，并由真实模型生成两个新节点及一条衔接修改的工作流候选。候选已进入独立局部与任务级对照，发布与后续继承的最终状态以该目录结果和原始账本为准。不能把候选入库当作已发布，也不能将一次机制接入试验视为长期收益证明。

'''.replace('SOURCEHASH',v['runtime_sha256'])
(JZ/'README.md').write_text(notes+(JZ/'README.md').read_text(encoding='utf-8'),encoding='utf-8')
(JZ/'RESULT.txt').write_text(notes,encoding='utf-8')
(JZ/'artifacts/STATUS.json').write_text(json.dumps({'name':'JZ','version':'0.9.2-dev','runtime_sha256':v['runtime_sha256'],
    'offline_tests_passed':681,'deployed_revision':'runtime-r5','live_validation_root':str(R),
    'publication_status':'pending_real_evaluation','clip_enabled':False},indent=2)+'\n')
