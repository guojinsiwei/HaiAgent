from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from zipfile import ZipFile,ZIP_DEFLATED
import json,shutil,xml.etree.ElementTree as ET
R=Path(__file__).resolve().parent
data=json.loads((R/'manifest.json').read_text(encoding='utf8'));variants=data['variants']
assert len(ET.parse(R/'editable/SAGE-12-styles.drawio').findall('diagram'))==12
assert all(not v['line_text_collisions'] for v in variants)
(R/'review').mkdir(exist_ok=True)
(R/'original').mkdir(exist_ok=True)
for ext in ['drawio','svg']:
    shutil.copy2(R.parent/f'sage-handdrawn-three/editable/01-SAGE.{ext}',R/f'original/SAGE-original.{ext}')
shutil.copy2(R.parent/'sage-handdrawn-three/previews/01-SAGE.png',R/'original/SAGE-original.png')
shutil.copy2(Path(r'C:/Users/54177/AppData/Local/Temp/codex-clipboard-3d82a58a-577f-421c-91aa-82a3f005cd9e.png'),R/'selected-reference.png')
for v in variants:
    n=v['number'];p=R/f'editable/{n:02}-SAGE.drawio'
    ids=[c.get('id') for c in ET.parse(p).findall('.//mxCell')];assert len(ids)==len(set(ids))
    svg=ET.parse(R/f'editable/{n:02}-SAGE.svg')
    assert not svg.findall('.//{http://www.w3.org/2000/svg}image')
    im=Image.open(R/f'previews/{n:02}-SAGE.png');assert im.size==(4400,2400)
    im.resize((1650,900)).save(R/f'review/{n:02}.png')

# Compact index for style comparison; full resolution remains one click away.
W=2460;cellw=800;cellh=515
sheet=Image.new('RGB',(W,4*cellh+110),'#E9EDF1');d=ImageDraw.Draw(sheet)
zh=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',27)
small=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',19)
big=ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc',34)
d.text((25,16),'SAGE 配色与字体探索 · 12 个版本',font=big,fill='#243448')
d.text((25,65),'Same content and layout / Editable Draw.io + SVG / Full-resolution PNG',font=small,fill='#526174')
for i,v in enumerate(variants):
    x=20+(i%3)*815;y=110+(i//3)*cellh
    d.rounded_rectangle((x,y,x+cellw,y+cellh-15),radius=10,fill='white')
    d.text((x+12,y+8),f"{v['number']:02}  {v['title']}",font=zh,fill='#243448')
    d.text((x+12,y+49),v['heading_font']+' / '+v['body_font'],font=small,fill='#657082')
    im=Image.open(R/f"previews/{v['number']:02}-SAGE.png").resize((780,425))
    sheet.paste(im,(x+10,y+77))
sheet.save(R/'SAGE-12-style-contact-sheet.png')

opts='<option value="0">原图 · Comic Sans MS / Times New Roman</option>'+''.join(f'<option value="{v["number"]}">{v["number"]:02} {v["title"]} — {v["heading_font"]} / {v["body_font"]}</option>' for v in variants)
page='''<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>SAGE · 12 种配色与字体</title>
<style>*{box-sizing:border-box}body{margin:0;background:#eff2f5;color:#243448;font:16px Arial,"Microsoft YaHei"}header{padding:24px 30px;background:white;border-bottom:1px solid #ccd5df}h1{font-size:25px;margin:0 0 12px}p{line-height:1.7}a{color:#3267a0;margin-right:18px}.compare{padding:20px;display:grid;grid-template-columns:1fr 1fr;gap:15px}.pane{background:white;padding:12px;border:1px solid #cdd6df}select{font-size:16px;padding:8px;max-width:100%;margin-bottom:10px}img{max-width:100%;display:block}.pane img{width:100%}.tip{color:#5e6c7b;font-size:14px}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:18px;padding:20px}article{background:white;padding:14px;border:1px solid #d3dce3}h2{font-size:18px;margin:0 0 8px}.links{margin-top:12px}.links a{font-size:14px;margin-right:12px}button{padding:8px 14px;cursor:pointer;background:white;border:1px solid #c3cdd7;border-radius:5px}.full .compare{grid-template-columns:1fr}.full .pane img{width:100%}@media(max-width:900px){.compare,.grid{grid-template-columns:1fr}}</style>
<header><h1>SAGE · 12 种配色与字体</h1><p>布局与文字内容保持一致。01–03 对比字体；04–05 对比同配色的衬线／无衬线；06–12 探索配色、线宽与圆角。</p><a href="editable/SAGE-12-styles.drawio">下载合并 Draw.io（12 页）</a><a href="SAGE-12-style-contact-sheet.png">总览图</a><a href="使用说明.txt">使用说明</a><button onclick="document.body.classList.toggle('full')">切换并排／大图</button></header>
<div class="compare"><div class="pane"><select id="left">OPTIONS</select><a id="leftlink" target="_blank"><img id="leftimg"></a></div><div class="pane"><select id="right">OPTIONS</select><a id="rightlink" target="_blank"><img id="rightimg"></a></div></div>
<div class="grid">CARDS</div>
<script>function update(side){let n=Number(document.getElementById(side).value);let src=n?'previews/'+String(n).padStart(2,'0')+'-SAGE.png':'original/SAGE-original.png';document.getElementById(side+'img').src=src;document.getElementById(side+'link').href=src;}for(let side of ['left','right'])document.getElementById(side).onchange=()=>update(side);document.getElementById('left').value='0';document.getElementById('right').value='4';update('left');update('right');function choose(n){document.getElementById('right').value=n;update('right');window.scrollTo({top:0,behavior:'smooth'});}</script></html>'''
cards=[]
for v in variants:
    n=v['number'];cards.append(f'''<article><h2>{n:02} {v['title']}</h2><p class="tip">{v['heading_font']} / {v['body_font']}</p><img src="review/{n:02}.png" loading="lazy"><div class="links"><a href="editable/{n:02}-SAGE.drawio">Draw.io</a><a href="editable/{n:02}-SAGE.svg">SVG</a><a href="previews/{n:02}-SAGE.png" target="_blank">高清 PNG</a><button onclick="choose({n})">加入对比</button></div></article>''')
(R/'index.html').write_text(page.replace('OPTIONS',opts).replace('CARDS','\n'.join(cards)),encoding='utf8')
readme='''SAGE 配色与字体探索 · 12 个版本

本组以用户选定的手绘风格第一幅总览图为基础。所有文字、模块坐标、尺寸和连线折点保持一致；修改颜色、字体、字重、线宽与圆角。新字体过宽时，在原文本框内小幅缩小字号，最小字号见 manifest.json。SVG 文字保持可编辑，Draw.io 中文字、框、图标与箭头为独立原生对象。

浏览：打开 index.html，可在原图与 12 个变体间切换、并排对比、切换大图；点击图片打开高清 PNG。SAGE-12-style-contact-sheet.png 用于整体风格对照，细节请看单幅高清图。
编辑：editable/SAGE-12-styles.drawio 包含 12 页；另有独立 Draw.io 与 SVG。PNG 为 4400×2400。部分连接线采用固定折点，移动模块后检查端点。字体均来自本机已安装的 Windows 字体，换机器编辑需安装相应字体。未打包字体文件。

配色与字体：
'''+ '\n'.join(f"{v['number']:02} {v['title']}：标题 {v['heading_font']}；正文 {v['body_font']}。" for v in variants)+'''

优先比较：04 雾蓝青绿现代论文、05 雾蓝青绿衬线论文、07 海军蓝金、12 留白淡彩；03 保留手写观感，11 用于灰度风格比较。这些属于设计建议。

核验：全部变体与源图的文字、形状几何和连线坐标自动对照一致；按实际字体检查文字宽高及正交连线穿字；验证 Draw.io 三类对象和唯一 ID、合并文件 12 页、SVG 无位图嵌入、PNG 尺寸、ZIP 完整性。由助手查看渲染输出，未做图形编辑器保存往返验证。原图文件保留在 original/，用户截图为 selected-reference.png。

source-geometry.json 为本次变体的唯一结构源；build.py 定义语义配色表与字体方案；engine.py 导出矢量文件；render.cjs 渲染；package.py 检查和打包。复现命令：python build.py → node render.cjs → python package.py。依赖 Pillow、sharp；render.cjs 的 sharp 路径按机器调整。
'''
(R/'使用说明.txt').write_text(readme,encoding='utf8')
with ZipFile(R/'SAGE-12-editable-style-variants.zip','w',ZIP_DEFLATED) as z:
    for p in R.rglob('*'):
        if p.is_file() and p.suffix not in ['.zip','.pyc']:z.write(p,p.relative_to(R))
with ZipFile(R/'SAGE-12-editable-style-variants.zip') as z:assert z.testzip() is None
print('Packaged 12 editable styles, comparison gallery and contact sheet.')
