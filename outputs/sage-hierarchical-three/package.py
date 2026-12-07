from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from PIL import Image
import xml.etree.ElementTree as E
import json,hashlib,shutil
from build import TITLES
R=Path(__file__).resolve().parent
assert all(not x['warnings'] for x in json.loads((R/'text-qa.json').read_text(encoding='utf8')))
assert all(not x['collisions'] for x in json.loads((R/'collision-review.json').read_text(encoding='utf8')))
assert len(E.parse(R/'editable/SAGE-three-hierarchies.drawio').findall('diagram'))==3
(R/'review').mkdir(exist_ok=True)
rows=[]
for n in range(1,4):
    ids=[x.get('id') for x in E.parse(R/f'editable/{n:02}-SAGE.drawio').findall('.//mxCell')]
    assert len(ids)==len(set(ids))
    svg=E.parse(R/f'editable/{n:02}-SAGE.svg')
    assert not svg.findall('.//{http://www.w3.org/2000/svg}image')
    assert len(svg.findall('.//{http://www.w3.org/2000/svg}text'))>25
    im=Image.open(R/f'previews/{n:02}-SAGE.png')
    assert im.size==(4400,2400)
    im.resize((1650,900)).save(R/f'review/{n:02}.png')
    rows.append({'figure':n,'title':TITLES[n-1],'native_objects':len(ids)-2,'drawio_sha256':hashlib.sha256((R/f'editable/{n:02}-SAGE.drawio').read_bytes()).hexdigest()})
ref=Path(r'C:/Users/54177/AppData/Local/Temp/codex-clipboard-2014b8a5-d842-4e1f-978b-7b9c3cf09ae7.png')
shutil.copy2(ref,R/'style-reference.png')
(R/'manifest.json').write_text(json.dumps({'style_reference_sha256':hashlib.sha256(ref.read_bytes()).hexdigest(),'method_source':'../sage-method/SAGE中文方法论初稿.docx; ../sage-method/build_method.py','figures':rows,'validation':'Editable SVG text and vectors without raster embedding; unique Draw.io IDs; three-page combined file; text fit; orthogonal line/text collision audit; 4400x2400 previews. Assistant visually inspected all three figures. Editor round-trip not tested.'},ensure_ascii=False,indent=2),encoding='utf8')
(R/'使用说明.txt').write_text('''SAGE 层级科研图风格 · 三幅可编辑总览

风格依据 style-reference.png：Times New Roman 衬线字体、深蓝细线、虚线分区、浅绿语义层级、浅橙工作流区域、浅黄反馈区域及外围蓝色反馈线。

01 层级语义汇聚与工作流进化：左侧交互轨迹，中间执行证据—语义状态—路线假设，右侧图版本进化，底部条件经验反馈。
02 任务交互与训练进化双层结构：上层任务内交互、中间证据与经验、下层训练阶段的工作流更新。
03 中心角色图与条件证据回路：中心条件角色图，任务、路线、执行、经验四周分布，底部工作流更新。

用 Draw.io / diagrams.net 打开 editable/SAGE-three-hierarchies.drawio，底部切换三页。每幅另有独立 Draw.io 和 SVG。文字、线条、边框与节点都是独立矢量对象；SVG 保留文本。字体为 Times New Roman。连接线部分采用固定折点，移动模块后检查端点。previews 中为 4400×2400 高清 PNG，review 为屏幕缩图。

方法依据 ../sage-method/SAGE中文方法论初稿.docx。参考图仅提供视觉样式，图中机制采用 SAGE 方法稿：任务内语义路线与条件经验随实际交互更新；任务内图结构固定、底层 LLM 权重固定；完成训练轨迹支持工作流候选提案；父图与候选在相同冻结截图和请求前缀下进行真实模型调用，止于首个 GUI 动作请求，零 GUI 执行；采用或保留版本在后续任务边界生效。图版本检查不构成性能收益证明。任务经验在新任务重置，最终图冻结用于测试。角色图为概念示意，条件分支以活动版本为准。

已检查：文本框宽高、正交连线穿字、SVG 无位图嵌入、Draw.io 对象 ID 唯一、合并文件三页、高清 PNG 渲染及压缩包完整性。三幅预览已由助手逐幅查看。未进行图形编辑器内保存往返测试。

复现：python build.py → python check_collisions.py → node render.cjs → python package.py。engine.py 为原生 SVG / Draw.io 导出器。依赖 Pillow、sharp；render.cjs 中 sharp 路径需按机器修改。
''',encoding='utf8')
parts=['<!doctype html><html lang="zh"><meta charset="utf-8"><title>SAGE 层级科研图三幅总览</title><style>body{font:18px Arial,"Microsoft YaHei";max-width:1750px;margin:30px auto;background:#f2f4f5;color:#243749}article{background:white;padding:25px;margin:30px 0;border:1px solid #b7c7da}img{width:100%}a{margin-right:24px;color:#315e9b}p{line-height:1.7}</style><h1>SAGE 层级科研图三幅总览</h1><p><a href="editable/SAGE-three-hierarchies.drawio">合并 Draw.io</a><a href="使用说明.txt">使用说明</a></p>']
for n,title in enumerate(TITLES,1):parts.append(f'<article><h2>{n:02} {title}</h2><img src="previews/{n:02}-SAGE.png"><p><a href="editable/{n:02}-SAGE.drawio">Draw.io</a><a href="editable/{n:02}-SAGE.svg">SVG</a><a href="previews/{n:02}-SAGE.png">高清 PNG</a></p></article>')
parts.append('</html>');(R/'index.html').write_text('\n'.join(parts),encoding='utf8')
with ZipFile(R/'SAGE-three-editable-hierarchies.zip','w',ZIP_DEFLATED) as z:
    for p in R.rglob('*'):
        if p.is_file() and p.suffix not in ['.zip','.pyc']:z.write(p,p.relative_to(R))
with ZipFile(R/'SAGE-three-editable-hierarchies.zip') as z:assert z.testzip() is None
print('Verified and packaged three editable SAGE hierarchy figures.')
