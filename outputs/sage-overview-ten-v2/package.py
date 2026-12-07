from pathlib import Path
import json,hashlib,zipfile,xml.etree.ElementTree as ET,shutil
from PIL import Image,ImageDraw,ImageFont
from build import META
R=Path(__file__).resolve().parent
font=ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf',26)
small=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',21)
for part in range(2):
    im=Image.new('RGB',(1640,1580),'#e9edf1');d=ImageDraw.Draw(im)
    for j,i in enumerate(range(part*5+1,part*5+6)):
        x=20+(j%2)*810;y=20+(j//2)*520
        p=Image.open(R/f'previews/{i:02d}-SAGE.png').convert('RGB');p.thumbnail((790,445))
        d.rounded_rectangle((x,y,x+790,y+500),10,fill='white')
        d.text((x+15,y+7),f'{i:02d}  {META[i-1][0]}',fill='#233444',font=font)
        im.paste(p,(x,y+49))
    im.save(R/f'Overview-options-{part+1}.png')

rows=[]
for i, (title,ref,cn) in enumerate(META,1):
    doc=ET.parse(R/f'editable/{i:02d}-SAGE.drawio')
    ids=[c.get('id') for c in doc.findall('.//mxCell')]
    assert len(ids)==len(set(ids))
    svg=ET.parse(R/f'editable/{i:02d}-SAGE.svg')
    assert not svg.findall('.//{http://www.w3.org/2000/svg}image')
    rows.append({'figure':i,'composition':cn,'reference_document_image':ref,'native_editable_objects':len(ids)-2,'embedded_raster_images':0})
(R/'manifest.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
readme='''SAGE 完整框架 Overview · 第二版

本版 10 幅都是完整框架候选图，每幅都覆盖视觉输入、语义转换、探索与角色协作、GUI 执行反馈，以及训练期工作流进化。没有把某个机制单独画成一张候选总览。

推荐编辑方式：使用 diagrams.net 打开 editable/SAGE-overview-all-10.drawio，底部有 10 页；也可打开各编号 .drawio。所有文字、模块、图标、连线都是原生对象。SVG 可在 Inkscape、Illustrator 等工具中编辑，内含真实文本和矢量图形。PNG 仅供预览。

内容约束：当前 SAGE/ZH 不包含跨任务任务经验检索库；任务内经验仍支持语义探索。训练轨迹可用于更新角色工作流。配对局部检查使用相同真实上下文，运行到首个动作请求即停止，不执行 GUI；可执行性不代表已证明成功率收益。底层 LLM 权重固定，测试阶段冻结最终图。连线表示概念信息流，不声称这些示意布局逐条复刻某一版 Graph 的拓扑。

参考图来源：用户文档《论文绘图(2).docx》中第 1、3、4、8、10、11、13、17、21、28 张嵌入图。参考其分区、层次与反馈组织，重新绘制 SAGE 内容。原参考图不作为最终框架的模块素材。

验证：检查十幅都含完整模块、原生 drawio XML 唯一对象 ID、SVG 无位图嵌入；由同一几何数据渲染 PNG 并人工查看。当前交付为可选的框架总览草图，尚未声称已通过 diagrams.net 在线界面预览。

构图选项：
'''
readme+='\n'.join(f'{i:02d}  {m[2]}' for i,m in enumerate(META,1))
(R/'使用说明.txt').write_text(readme,encoding='utf8')
caption='Overview of SAGE. Task goals and visual observations are converted into task-relevant semantic states. A conditional role graph coordinates route planning, action generation, monitoring, and critique. Task-local interaction evidence informs recovery and route revision. Between training tasks, completed trajectories support candidate workflow updates, checked on matched recorded contexts before adoption or retention of the parent graph. The language model remains fixed, and the final workflow is frozen for testing.'
(R/'Figure-caption.txt').write_text(caption,encoding='utf8')
html=['<!doctype html><meta charset="utf-8"><title>SAGE · 10 complete overviews</title><style>body{font:18px Arial;background:#edf0f4;color:#233444;margin:35px}article{background:white;padding:24px;margin:28px 0;border-radius:16px}img{width:100%}a{margin-right:20px}</style><h1>SAGE：10 种完整框架 Overview</h1><p>每一幅都是整套框架。点击 Draw.io 或 SVG 编辑文字、图形和连线。</p>']
for i,m in enumerate(META,1):
    html.append(f'<article><h2>{i:02d} · {m[2]}</h2><img src="previews/{i:02d}-SAGE.png"><p><a href="editable/{i:02d}-SAGE.drawio">Draw.io</a><a href="editable/{i:02d}-SAGE.svg">SVG</a><a href="previews/{i:02d}-SAGE.png">PNG</a></p></article>')
(R/'index.html').write_text('\n'.join(html),encoding='utf8')
with zipfile.ZipFile(R/'SAGE-10-Complete-Overviews.zip','w',zipfile.ZIP_DEFLATED) as z:
    for p in R.rglob('*'):
        if p.is_file() and p.suffix not in ['.zip','.pyc'] and '__pycache__' not in str(p):z.write(p,p.relative_to(R))
with zipfile.ZipFile(R/'SAGE-10-Complete-Overviews.zip') as z:assert z.testzip() is None
print('Packaged 10 complete editable overviews; XML IDs and vector-only source verified.')
