import build
from pathlib import Path
import json

build.VARIANTS=[(4,'雾蓝青绿 · 手写标题','blue-teal','Segoe Print','Arial','thin')]
build.build()
root=Path(__file__).resolve().parent
(root/'editable/SAGE-12-styles.drawio').replace(root/'editable/SAGE-04-handwritten.drawio')
manifest=json.loads((root/'manifest.json').read_text(encoding='utf8'))
assert all(not v['line_text_collisions'] for v in manifest['variants'])
(root/'使用说明.txt').write_text('04 蓝绿配色手写版。标题与原图的手写标注使用 Segoe Print，正文保留 Arial。布局、文字内容、配色和细线样式沿用 04。Draw.io 和 SVG 可编辑；PNG 为高清预览。修改字体后已检查文本框适配和正交连线穿字。原 04 文件保留不变。复现：python generate.py；node render.cjs。',encoding='utf8')
