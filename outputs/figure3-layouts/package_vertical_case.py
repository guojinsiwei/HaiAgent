from pathlib import Path
import shutil,json,zipfile
ROOT=Path(__file__).resolve().parent
d=ROOT/'variants/20-case-vertical-template'
assert json.loads((d/'text-fit.json').read_text(encoding='utf8'))==[]
v=json.loads((d/'verification.json').read_text(encoding='utf8'));assert not v['outside']
v['visual_review']='SVG and native mxGraph render inspected; labels, screenshots, branch retention and arrow directions checked.'
(d/'verification.json').write_text(json.dumps(v,indent=2),encoding='utf8')
out=ROOT/'竖向案例图-交付包';out.mkdir(exist_ok=True)
for name in ['Figure3.svg','Figure3.drawio','Figure3.pdf','preview.png','native-preview.png','evidence.json','official-eval.json','verification.json']:
    shutil.copy2(d/name,out/name)
shutil.copytree(d/'original-frames',out/'original-frames',dirs_exist_ok=True)
source=out/'source';source.mkdir(exist_ok=True)
for name in ['build_vertical_case.py','build_real_case.py','common.py','engine_base.py']:
    shutil.copy2(ROOT/name,source/name)
shutil.copytree(ROOT/'真实案例图三-交付包/source/case-source',source/'case-source',dirs_exist_ok=True)
shutil.copy2(ROOT/'真实案例图三-交付包/case-evidence-extract.json',out/'case-evidence-extract.json')
(out/'案例分析与图注.txt').write_text('''竖向真实案例图：WebArena Verified #244

参照用户提供图的任务条、累积路径、反馈条、底部结果构图。使用同一历史任务中的三个阶段，未建立方法间对比。路径是实际导航关系的简化表达；三个阶段均在一次任务内，不能当成三次 rollout 或真实搜索树统计。

具体任务：Get the email address of the customer who is the most unhappy with Olivia zip jacket.
实验来源：projects/kam-yz-engineering-rerun-20261029/semantic-audit/yz-semantic-audit-20261030-103405；归档为 2026-10-30 审计快照，截图来自此前实验运行。

阶段 1（蓝色）：顾客列表有 Emma Davis 与 Emma Lopez。E13–E15 重复姓名单元格/内联编辑/取消操作，未得到将差评作者与某个账户绑定的新证据。F13 展示两个候选顾客及邮箱。Monitor 记录停滞循环。
阶段 2（绿色）：Planner 提出的新路线将信息源转向评论详情。实际 E16 点击 Marketing (50,470)，E17 点击 All Reviews (421,548)。F17 中评论 351 的昵称为 Emma、评论表达失望。
阶段 3（紫色）：E18 点击评论 351 的 Edit (1194,645)。F18 同时展示 Olivia 1/4 Zip Light Jacket、作者 Emma Lopez (emma.lopez@gmail.com) 和一星评分。官方 AgentResponseEvaluator score = 1.0，返回邮箱与期望一致。

分析要点：原分支停滞来自可见界面的语义与预期不一致——姓名单元格触发内联编辑，无法提供作者身份关联。新的评论详情页面提供了商品、作者、评分的直接关系，消除了两个同名候选之间的歧义。该案例可说明证据驱动的路线修订，不能单凭一个实例推断模块的平均收益。图中的灰色分支表示此前实际走过的路线。

图中反馈为对日志的精简概述，未冒充原始模型逐字输出。截图原文件未改，局部使用可追溯视口裁切。正式评分原文件、截图 SHA256 和动作证据摘录随包保存。

编辑：Figure3.drawio 可用 diagrams.net 打开；文字、图形、路径和反馈图标均可编辑，截图对象可移动替换。Figure3.svg 为矢量源，Figure3.pdf 为排版导出，preview.png 为预览。source/build_vertical_case.py + Python/Pillow 可重新生成 SVG/draw.io；source/case-source 已包含必要的原始素材。

英文图注建议：
Evidence-guided route revision in an archived WebArena Verified task (#244). Name-cell interactions on the Customers page repeatedly enter inline editing without identifying the review author. The agent redirects navigation through Marketing and All Reviews, then opens review #351. The review detail links the target product and one-star rating to Emma Lopez and her email address; the archived run receives an official score of 1. Blue, green and purple highlight successive phases of this single task, while gray preserves earlier observed branches. Navigation is simplified and screenshot insets show original evidence.
''',encoding='utf8')
zpath=ROOT/'图三-参考模板-竖向真实案例-可编辑.zip'
with zipfile.ZipFile(zpath,'w',zipfile.ZIP_DEFLATED) as z:
    for p in out.rglob('*'):
        if p.is_file():z.write(p,p.relative_to(out))
print(zpath.stat().st_size)
