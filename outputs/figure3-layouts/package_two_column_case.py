from pathlib import Path
import json,shutil,zipfile
ROOT=Path(__file__).resolve().parent
d=ROOT/'variants/23-case-two-columns'
assert json.loads((d/'text-fit.json').read_text(encoding='utf8'))==[]
v=json.loads((d/'verification.json').read_text(encoding='utf8'));assert not v['outside']
v['visual_review']='SVG and native mxGraph renders inspected. Cross-column arrow carries evidence within one task; original candidate and author screenshot crops are visible; no text outside canvas.'
(d/'verification.json').write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
out=ROOT/'两列案例图-可编辑交付';out.mkdir(exist_ok=True)
for name in ['Figure3.svg','Figure3.drawio','Figure3.pdf','preview.png','native-preview.png','evidence.json','official-eval.json','verification.json']:
    shutil.copy2(d/name,out/name)
shutil.copytree(d/'original-frames',out/'original-frames',dirs_exist_ok=True)
source=out/'source';source.mkdir(exist_ok=True)
for name in ['build_two_column_case.py','build_compact_case.py','build_real_case.py','common.py','engine_base.py']:shutil.copy2(ROOT/name,source/name)
shutil.copytree(ROOT/'真实案例图三-交付包/source/case-source',source/'case-source',dirs_exist_ok=True)
shutil.copy2(ROOT/'真实案例图三-交付包/case-evidence-extract.json',out/'case-evidence-extract.json')
(out/'图注与编辑说明.txt').write_text('''图三：两列真实案例

布局：左列定位阻塞信息，右列利用保留证据修订路线。阅读顺序为左上 1、左下 2、右上 3、右下 4。中间箭头将已知评论及候选顾客的信息传递给右上路线修订。两个外框均描述同一次任务。
配色采用此前六种样式中的 01 蓝绿珊瑚。

案例：归档 WebArena Verified #244，2026-10-30 审计快照，官方评分 1.0。F13 的顾客列表显示 Emma Davis 与 Emma Lopez；E13–E15 姓名单元格操作陷入内联编辑回环。评论 351 线索此前已经出现。D3 提案保留该线索，并转向评论详情。E16–E18 经 Marketing、All Reviews、Edit 351 到达详情页；F18 显示作者 Emma Lopez 及其邮箱。

图中路径概括语义路线及可见证据关系，节点不代表每个节点都对应一次实际点击。绿色虚线是执行前的提案。Storefront 为提出但未执行的备选。反馈条是精简概述。原截图使用视口裁切，文件像素保持不变，原始截图和 SHA256 记录随包提供。

编辑：用 diagrams.net 打开 Figure3.drawio；文字、节点、箭头、图标可编辑，截图可移动替换。SVG 保留矢量图形，PDF 用于排版，preview.png 为预览。source/build_two_column_case.py 使用 Python/Pillow 可再生 SVG/draw.io。

Caption:
Two-column case study of evidence-guided route revision in an archived WebArena Verified task (#244). Left: two Emma records leave the review author ambiguous, and repeated name-cell interactions provide no new identity evidence. Right: the agent retains the known review and candidate set, proposes inspecting review attribution, and observes the author email on review #351. The connecting arrow represents retained evidence within the same task. Solid paths summarize observed routes or evidence relations; dashed green paths indicate the proposed revision. The archived run receives an official score of 1.
''',encoding='utf8')
zpath=ROOT/'图三-两列真实案例-可编辑.zip'
with zipfile.ZipFile(zpath,'w',zipfile.ZIP_DEFLATED) as z:
    for p in out.rglob('*'):
        if p.is_file():z.write(p,p.relative_to(out))
print(zpath.stat().st_size)
