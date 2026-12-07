from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from PIL import Image
import xml.etree.ElementTree as E
import json,hashlib,shutil
from sketch import TITLES
R=Path(__file__).resolve().parent
assert all(not x['warnings'] for x in json.loads((R/'text-qa.json').read_text(encoding='utf8')))
assert all(not x['collisions'] for x in json.loads((R/'collision-review.json').read_text(encoding='utf8')))
assert len(E.parse(R/'editable/SAGE-three-sketches.drawio').findall('diagram'))==3
rows=[]
for n in range(1,4):
    ids=[x.get('id') for x in E.parse(R/f'editable/{n:02}-SAGE.drawio').findall('.//mxCell')]
    assert len(ids)==len(set(ids))
    svg=E.parse(R/f'editable/{n:02}-SAGE.svg')
    assert not svg.findall('.//{http://www.w3.org/2000/svg}image')
    assert len(svg.findall('.//{http://www.w3.org/2000/svg}text'))>30
    Image.open(R/f'previews/{n:02}-SAGE.png').resize((1650,900)).save(R/f'review/{n:02}.png')
    rows.append({'figure':n,'title':TITLES[n-1],'native_objects':len(ids)-2,'drawio_sha256':hashlib.sha256((R/f'editable/{n:02}-SAGE.drawio').read_bytes()).hexdigest()})
ref=Path(r'C:/Users/54177/AppData/Local/Temp/codex-clipboard-45570c55-3b2d-4d9b-b201-8542ab98ce62.png')
shutil.copy2(ref,R/'style-reference.png')
(R/'manifest.json').write_text(json.dumps({'style_reference_sha256':hashlib.sha256(ref.read_bytes()).hexdigest(),'figures':rows,'validation':'SVG contains editable text and vectors, no raster images; unique Draw.io IDs; three pages; text fit and orthogonal-line checks; rendered previews inspected by assistant.'},ensure_ascii=False,indent=2),encoding='utf8')
readme='''SAGE 手绘论文风格三幅总览

风格依据用户最新提供的 style-reference.png：橄榄绿标题栏、灰米色背景、黑色轮廓、悬挂式模块标签、手写风格标题与衬线正文、彩色角色符号、明确的反馈连线。方法内容来自 SAGE 最新方法稿，不沿用参考图的原语编译、流网络训练、奖励函数或安全模块。

01 角色库—语义探索—交互执行：最接近参考图的三栏组织，中部下方展开工作流进化。
02 交互与进化双回路：顶层任务交互，中层语义探索与经验反馈，底层工作流更新。
03 中心工作流与证据环路：角色图居中，任务、路线、执行和证据分布四周，更新过程置于底部。

编辑：用 Draw.io / diagrams.net 打开 editable/SAGE-three-sketches.drawio，底部切换三页；各幅还有独立 .drawio、.svg。字体、标签、图标和线条均为矢量对象，SVG 中的文字保持可编辑。建议安装 Comic Sans MS 与 Times New Roman 以保持相同外观。部分连接线带固定折点，移动模块后请检查端点。PNG 为 4400×2400 高清预览，review 为屏幕浏览缩图。

内容：底层 LLM 权重固定，角色按条件调用；任务内经验含条件、结论、例外与执行证据引用；完成训练轨迹用于提案与同上下文配对检查；局部检查止于首个动作请求，不执行 GUI；后续任务绑定采用的图版本，最终图冻结测试。角色图属于概念示意，具体分支以活动版本为准。三幅均为完整总览的不同构图。

核验：三页 XML、对象 ID、SVG 无位图嵌入、文字宽高、正交连线穿字及 PNG 渲染检查已完成。图形编辑器内的保存往返未测试。

复现入口 sketch.py；engine.py 导出原生 Draw.io / SVG；design.py 与 redraw.py 提供矢量绘图工具；render.cjs 用 sharp 渲染。运行 sketch.py，勿运行旧工具模块中的独立生成入口。依赖 Pillow 与 sharp，render.cjs 的依赖路径需按机器调整。
'''
(R/'使用说明.txt').write_text(readme,encoding='utf8')
parts=['<!doctype html><html lang="zh"><meta charset="utf-8"><title>SAGE 手绘风格三幅总览</title><style>body{font:18px Arial,"Microsoft YaHei";max-width:1750px;margin:30px auto;background:#eeeee5;color:#242722}article{background:white;padding:25px;margin:30px 0;border:1px solid #b6c395}img{width:100%}a{margin-right:24px;color:#456b3b}p{line-height:1.7}</style><h1>SAGE 手绘论文风格三幅总览</h1><p><a href="editable/SAGE-three-sketches.drawio">合并 Draw.io</a><a href="使用说明.txt">使用说明</a></p>']
for n,title in enumerate(TITLES,1):parts.append(f'<article><h2>{n:02} {title}</h2><img src="previews/{n:02}-SAGE.png"><p><a href="editable/{n:02}-SAGE.drawio">Draw.io</a><a href="editable/{n:02}-SAGE.svg">SVG</a><a href="previews/{n:02}-SAGE.png">高清 PNG</a></p></article>')
parts.append('</html>');(R/'index.html').write_text('\n'.join(parts),encoding='utf8')
with ZipFile(R/'SAGE-three-editable-sketches.zip','w',ZIP_DEFLATED) as z:
    for p in R.rglob('*'):
        if p.is_file() and p.suffix not in ['.zip','.pyc']:z.write(p,p.relative_to(R))
with ZipFile(R/'SAGE-three-editable-sketches.zip') as z:assert z.testzip() is None
print('Verified and packaged three editable SAGE overviews.')
