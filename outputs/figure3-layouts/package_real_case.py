from pathlib import Path
import json, shutil, zipfile
from build_real_case import ROOT,AUDIT,ATTEMPT

dest=ROOT/'真实案例图三-交付包';dest.mkdir(exist_ok=True)
for slug,title in [('18-case-timeline','01-横向证据链'),('19-case-panels','02-四分格案例')]:
    src=ROOT/'variants'/slug;out=dest/title;out.mkdir(exist_ok=True)
    v=json.loads((src/'verification.json').read_text(encoding='utf8'))
    assert not v['outside']
    assert not json.loads((src/'text-fit.json').read_text(encoding='utf8'))
    v['visual_review']='Reviewed original screenshots, crop boundaries, text, arrows, SVG and native mxGraph render.'
    (src/'verification.json').write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
    for name in ['Figure3.drawio','Figure3.svg','Figure3.pdf','preview.png','native-preview.png','evidence.json','official-eval.json','verification.json']:
        shutil.copy2(src/name,out/name)
    shutil.copytree(src/'original-frames',out/'original-frames',dirs_exist_ok=True)
source=dest/'source';source.mkdir(exist_ok=True)
for name in ['build_real_case.py','common.py','engine_base.py']:shutil.copy2(ROOT/name,source/name)
local=source/'case-source';(local/'case-evidence/244').mkdir(parents=True,exist_ok=True)
for frame in ['F13','F17','F18']:shutil.copy2(AUDIT/f'case-evidence/244/{frame}.png',local/f'case-evidence/244/{frame}.png')
shutil.copy2(AUDIT/'case-evidence/frames-manifest.json',local/'case-evidence/frames-manifest.json')
attempt=local/'attempts/webarena_verified/244/kam-yz-login-repair-20261030--current_directory';attempt.mkdir(parents=True,exist_ok=True)
shutil.copy2(ATTEMPT/'official-eval.json',attempt/'official-eval.json')
case=json.loads((AUDIT/'case-244.json').read_text(encoding='utf8'))
subset={k:case[k] for k in ['task','instruction','routes','route_history','route_execution','controller_events','monitor','official_eval','proposed_answer'] if k in case}
(dest/'case-evidence-extract.json').write_text(json.dumps(subset,ensure_ascii=False,indent=2),encoding='utf8')
(dest/'说明与图注.txt').write_text('''图三：真实案例分析，两种排版

01 横向证据链：三个关键界面 + 局部证据放大 + 底部演化循环。
02 四分格案例：身份歧义、监测与改道、证据确认、跨任务演化。

两版均采用 WebArena Verified 244 的本地归档截图（2026-10-30 审计快照），官方 AgentResponseEvaluator score = 1.0，答案为 emma.lopez@gmail.com。
截图原文件保持不变。局部放大使用原图的 SVG 视口裁切；标注框、文本、箭头、流程节点为独立对象。没有生成或重绘界面内容。

观察到的真实过程：顾客列表存在两个 Emma；反复操作姓名单元格进入内联编辑，未解决评论作者身份问题。Monitor 记录循环，Planner 转向评论详情路线。实际 E16/E17/E18 分别点击 Marketing、All Reviews、评论 351 的 Edit。F18 将目标商品、Emma Lopez 邮箱及一星评分同时呈现。最终官方评分为 1。

演化区域标为 schematic：它说明完成训练轨迹、候选图修改、相同冻结决策输入上的父/候选检查、采纳或保留并应用于下一任务的机制。本归档案例不证明随后实际发生了工作流更新，也不单独支持模块收益或当前版本效果的因果结论。
图中图结构变化属于示例；本地检查只考察下一动作的可执行性，不执行完整 GUI rollout。任务内图固定，基础模型权重固定，任务内记忆在新任务重置。
图标缩写：C Converter；P Planner；S Solver；M Monitor；O Observation；A Action；F Feedback。

编辑：用 diagrams.net / draw.io 打开 Figure3.drawio。文字、箭头、图形均可编辑，截图对象可以移动或替换。SVG 也保留文本与图形；PDF 用于排版；preview.png 用于查看。native-preview.png 为实际 mxGraph 渲染核验结果。
source/build_real_case.py 可用 Python + Pillow 重新生成原生 SVG/draw.io（含自带归档素材）；PNG/PDF 为随包已导出的版本。

英文图注建议：
Figure 3. Evidence-guided semantic exploration in an archived WebArena Verified task (#244), with a schematic of between-task workflow evolution. The customer list leaves the review author ambiguous between two Emma records. After repeated interactions provide no new identity evidence, the agent redirects exploration to the review detail, where the target product, author email and one-star rating are jointly visible. The archived run receives an official score of 1. The evolution panel illustrates the method and does not assert that this case produced an observed graph update.
''',encoding='utf8')
archive=ROOT/'图三-真实案例分析-两种排版-可编辑.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
    for p in dest.rglob('*'):
        if p.is_file():z.write(p,p.relative_to(dest))
print(str(archive));print(archive.stat().st_size)
