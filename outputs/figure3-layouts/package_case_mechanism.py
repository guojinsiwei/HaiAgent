from pathlib import Path
import json,shutil,zipfile
ROOT=Path(__file__).resolve().parent;d=ROOT/'variants/24-case-mechanism-tall'
assert json.loads((d/'text-fit.json').read_text(encoding='utf8'))==[]
v=json.loads((d/'verification.json').read_text(encoding='utf8'));assert not v['outside']
v['visual_review']='Reviewed portrait case/mechanism alignment, bold labels, thick strokes, original screenshot crops and editable mxGraph output.'
(d/'verification.json').write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
out=ROOT/'细高双列-案例与机制-交付';out.mkdir(exist_ok=True)
for name in ['Figure3.svg','Figure3.drawio','Figure3.pdf','preview.png','native-preview.png','evidence.json','official-eval.json','verification.json']:shutil.copy2(d/name,out/name)
shutil.copytree(d/'original-frames',out/'original-frames',dirs_exist_ok=True)
source=out/'source';source.mkdir(exist_ok=True)
for name in ['build_case_mechanism_columns.py','build_real_case.py','common.py','engine_base.py']:shutil.copy2(ROOT/name,source/name)
shutil.copytree(ROOT/'真实案例图三-交付包/source/case-source',source/'case-source',dirs_exist_ok=True)
shutil.copy2(ROOT/'真实案例图三-交付包/case-evidence-extract.json',out/'case-evidence-extract.json')
(out/'案例机制对应与编辑说明.txt').write_text('''图三：细高双列，案例与机制逐段对应

左列讲同一个归档 WebArena Verified #244 案例；右列讲相同阶段的机制。四行左右严格对齐，用横向箭头连接。正文和标签使用 Arial Bold，主要连线 4.5 px，节点边框约 3 px，外框 2.7 px。原始截图保持原样。

1. 左：评论351的Emma与两个顾客候选，F13原截图。右：语义状态分别保留已观察事实与尚未解决的作者身份。semantic.current.source = converter。
2. 左：姓名点击、内联编辑、取消重复交互，E13–E15未获得新的身份信息。右：Monitor 比较前后状态，触发路线修订；visual_monitor_stalled。
3. 左：E16/E17/E18 返回 Marketing、All Reviews、Edit351，Olivia过滤保留。右：D3.memory_use 对 M2/M3/M5 均 apply，保留评论与候选集合，修订无效分支。右边虚线是提出的新分支，左边描述其后实际发生的执行。
4. 左：F18原图同时显示目标商品、一星评分、作者Emma Lopez与邮箱，官方评分1。右：可见证据支撑返回答案。此处采用 Evidence-grounded completion 命名，没有声称历史运行调用了当前Critic模块。

分支图概括语义路线与证据关系，节点并不一一对应独立点击。反馈与机制文字是有来源的精简概述。两个截图采用原文件视口裁切，原图与哈希记录保留在交付包。

编辑：Figure3.drawio 用 diagrams.net 打开，文字、箭头、节点、图标可编辑；截图对象可移动替换。SVG和PDF用于矢量排版，PNG用于预览。source/build_case_mechanism_columns.py + Python/Pillow 可重新生成SVG/draw.io。

Caption:
An archived task illustrates the mechanisms supporting semantic exploration. The left column shows the ambiguity between two Emma records, repeated name-cell interactions, navigation back to review #351, and the final author-email evidence. The aligned right column explains explicit facts and unknowns, progress monitoring, memory-guided branch revision, and evidence-grounded completion. Solid paths summarize observations or evidence relations; dashed routes indicate the proposed revision and the dashed loop denotes repeated interaction. The archived WebArena Verified #244 run receives an official score of 1.
''',encoding='utf8')
archive=ROOT/'图三-细高双列-案例与机制-可编辑.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
    for p in out.rglob('*'):
        if p.is_file():z.write(p,p.relative_to(out))
print(archive.stat().st_size)
