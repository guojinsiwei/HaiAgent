from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from zipfile import ZipFile,ZIP_DEFLATED
import json
p=Path(__file__).resolve().parent
v=json.loads((p/'manifest.json').read_text(encoding='utf8'))['variants']
assert all(not x['line_text_collisions'] for x in v)
sheet=Image.new('RGB',(2220,1980),'#eaf0f4');d=ImageDraw.Draw(sheet);font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',28)
parts=['<html><meta charset="utf-8"><title>SAGE 04 Font comparison</title><body style="font-family:Arial;background:#eef3f6"><h1>SAGE 04 — Six font combinations</h1>']
for i,x in enumerate(v):
 n=x['number'];im=Image.open(p/f'previews/{n:02}-SAGE.png');im.resize((1650,900)).save(p/f'{n:02}-preview.png')
 xx=10+(i%2)*1110;yy=10+(i//2)*660;d.text((xx+10,yy+10),f"{n:02}  {x['title']}",font=font,fill='#20394b');sheet.paste(im.resize((1090,595)),(xx,yy+53))
 parts.append(f'<h2>{n:02} {x["title"]}</h2><a href="editable/{n:02}-SAGE.drawio">Draw.io</a> | <a href="editable/{n:02}-SAGE.svg">SVG</a><p><img style="width:98%" src="previews/{n:02}-SAGE.png"></p>')
sheet.save(p/'font-comparison.png');(p/'index.html').write_text('\n'.join(parts),encoding='utf8')
(p/'使用说明.txt').write_text('04 蓝绿配色六组字体对照。所有版本沿用同一布局、内容和配色。编号01 Segoe Print/Arial；02 Comic Sans MS/Arial；03 Segoe Script/Arial；04 Segoe Print/Cambria；05 Candara；06 Georgia/Cambria。editable 中为独立及合并可编辑文件，previews 为高清PNG。字体需在编辑机器安装。generate.py生成，render.cjs渲染，package.py打包。',encoding='utf8')
with ZipFile(p/'SAGE-04-six-fonts.zip','w',ZIP_DEFLATED) as z:
 for f in p.rglob('*'):
  if f.is_file() and f.suffix not in ('.zip','.pyc'):z.write(f,f.relative_to(p))
