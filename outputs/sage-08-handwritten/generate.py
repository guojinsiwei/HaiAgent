import build
from pathlib import Path
import json

build.VARIANTS=[(8,'薰衣草灰 · 手写标题','lavender','Segoe Print','Arial','round')]
build.build()
root=Path(__file__).resolve().parent
(root/'editable/SAGE-12-styles.drawio').replace(root/'editable/SAGE-08-handwritten.drawio')
manifest=json.loads((root/'manifest.json').read_text(encoding='utf8'))
assert all(not v['line_text_collisions'] for v in manifest['variants'])
(root/'使用说明.txt').write_text('08 紫灰配色手写版。标题与手写标注使用 Segoe Print，正文使用 Arial，与 04 手写版一致。布局、文字内容、配色和圆角样式沿用 08。Draw.io 和 SVG 可编辑；PNG 为高清预览。修改字体后已检查文本框适配和正交连线穿字。原 08 文件保留不变。复现：python generate.py；node render.cjs。',encoding='utf8')
