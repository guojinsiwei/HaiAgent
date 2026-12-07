from pathlib import Path
import json,hashlib,shutil,zipfile
ROOT=Path(__file__).resolve().parent
D=ROOT/'variants/26-reference-case-story'
OUT=ROOT/'参照图叙事重绘-可编辑交付'
OUT.mkdir(exist_ok=True)
assert json.loads((D/'text-fit.json').read_text(encoding='utf8'))==[]
v=json.loads((D/'verification.json').read_text(encoding='utf8'))
assert v['outside']==[]
v['visual_review']='Inspected SVG and native draw.io rendering. Revised repeat-arrow endpoint and screenshot attribution spacing. Grey contextual paths have no redundant labels. Reviewed again after changes.'
(D/'verification.json').write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
for name in ['Figure3.drawio','Figure3.svg','Figure3.pdf','preview.png','native-preview.png','evidence.json','official-eval.json','verification.json','text-fit.json']:
    shutil.copy2(D/name,OUT/name)
shutil.copytree(D/'original-frames',OUT/'original-frames',dirs_exist_ok=True)
src=OUT/'source';src.mkdir(exist_ok=True)
for name in ['build_reference_case_story.py','build_real_case.py','common.py','engine_base.py']:
    shutil.copy2(ROOT/name,src/name)
shutil.copytree(ROOT/'真实案例图三-交付包/source/case-source',src/'case-source',dirs_exist_ok=True)
shutil.copy2(ROOT/'真实案例图三-交付包/case-evidence-extract.json',OUT/'case-evidence-extract.json')
(OUT/'阅读与编辑说明.txt').write_text('''图三：参照图叙事重绘

采用左侧三段案例、右侧连续机制链，沿用同一组路线节点的位置。灰色路径提供上下文；蓝、绿、紫分别突出三个叙事阶段。问号表示作者身份未决，红色状态条表示仍未解决，绿色标记表示F18证据支持答案。所有图形与图标均重新绘制，没有复用参考论文像素，也没有机器人图标。

文件
Figure3.drawio：文字、线段、节点、人物、文档、眼睛、信封等均为原生可编辑对象；原截图为可移动替换的图像对象。
Figure3.svg / Figure3.pdf：矢量排版文件，SVG保留Arial文字对象。
preview.png：SVG预览。native-preview.png：draw.io原生渲染预览。两种渲染器的箭头大小和虚线间距略有区别。
source/build_reference_case_story.py：Python/Pillow生成源文件，依赖同目录另外三个.py文件和case-source，字体取Windows Arial。PDF、PNG是导出的成品。

内容依据
案例为WebArena Verified #244的2026-10-30归档，官方评分1，答案emma.lopez@gmail.com。
阶段1：评论351已知昵称Emma，但Customers有Emma Davis和Emma Lopez，作者身份未解决。
阶段2：E13–E15重复姓名单元格点击、内联编辑、取消，没有新增身份信息；监测触发visual_monitor_stalled。
阶段3：D3使用任务内记忆M2/M3/M5；E16–E18回到Marketing / All Reviews / Edit351，F18直接显示作者与邮箱。商品、星级和作者均有原始F18支持。

左侧路线图概括已有实体与语义关系，节点不逐一对应实际点击，也不代表额外搜索实验。第三阶段表达任务内路线修订；没有声称该历史案例调用当前Critic或测得跨任务工作流进化收益。
F18截图保持原始像素，通过SVG视口裁切展示作者栏；原图与hash记录随包提供。

Suggested caption
An archived task illustrates semantic exploration through ambiguity, stalled interaction, and route revision. The left column reuses a semantic route map to show two Emma candidates, repeated name-cell interactions, and a return to review #351. The aligned right column shows explicit author uncertainty, progress monitoring, and task-local memory guiding the revised route. The final original screenshot identifies Emma Lopez and her email; the archived run receives an official score of 1. Route maps summarize semantic relationships rather than individual clicks or additional search rollouts.
''',encoding='utf8')
manifest=[]
for p in sorted(OUT.rglob('*')):
    if p.is_file() and p.name!='delivery-manifest.json':manifest.append({'path':p.relative_to(OUT).as_posix(),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
(OUT/'delivery-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
archive=ROOT/'图三-参照图叙事重绘-可编辑.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
    for p in OUT.rglob('*'):
        if p.is_file():z.write(p,p.relative_to(OUT))
with zipfile.ZipFile(archive) as z:assert z.testzip() is None
print(json.dumps({'files':len(manifest)+1,'zip_bytes':archive.stat().st_size,'native_objects':v['native_cells'],'text_fit_issues':0,'outside':0}))
