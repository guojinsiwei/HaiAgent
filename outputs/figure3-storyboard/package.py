from pathlib import Path
import json,zipfile
from pypdf import PdfReader
import pypdfium2 as pdfium

root=Path(__file__).resolve().parent
pdf=PdfReader(root/'Figure3.pdf')
assert len(pdf.pages)==1
assert len(pdf.pages[0].extract_text())>100
pdfium.PdfDocument(str(root/'Figure3.pdf'))[0].render(scale=2).to_pil().save(root/'Figure3-paper-width.png')
geom=json.loads((root/'geometry.json').read_text())
report=json.loads((root/'verification.json').read_text())
report.update(pdf_pages=1,editable_objects=len(geom),editable_groups=len({o['group'] for o in geom if o['group'] is not None}),
              concept='Chinese visual storyboard; same task shown across three GUI vignettes; workflow updates shown with helper roles, recorded inputs and next-action cards.',
              visual_qa='Root agent inspected Chrome/SVG and native mxGraph rendering; bubbles and loop routes revised to avoid text. Independent semantic review completed. Visual review is agent inspection, not human approval.')
(root/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
(root/'使用说明.txt').write_text('图三 · 直观故事板版\n\n打开 Figure3.drawio 可在 Draw.io / diagrams.net 编辑。界面、机器人、经验卡等已组合；双击进入组合或取消组合后可逐项编辑。文字保持真实文本，SVG 也可用 Illustrator / Inkscape 编辑。部分外圈回路线使用手动折点，移动整块布局后可拖动折点。\n\nFigure3-preview.png：中文故事板预览。\nFigure3.png：3600 × 2800 高清图。\nFigure3.pdf：单页矢量版。\nFigure3.svg / Figure3.drawio：可编辑源文件。\nFigure3-caption.txt：详细图注。\n\n上半部分说明“原路线卡住后，根据实际结果换信息入口”；下半部分说明“回看训练经历，提出新分工，用同一片段检查下一步动作，选定流程后用于后续训练任务”。\n\n界面和角色分工是示意，原版英文图保存在相邻 figure3-semantic-evolution 目录，没有覆盖。\n\n复现：build.py → render_verify.cjs → package.py。所有对象由原生图形生成，无内嵌位图。\n',encoding='utf-8')
names=['Figure3.drawio','Figure3.svg','Figure3.pdf','Figure3.png','Figure3-preview.png','Figure3-caption.txt','使用说明.txt','engine.py','build.py','render_verify.cjs','package.py','design-notes.txt','verification.json']
with zipfile.ZipFile(root/'Figure3-直观版-可编辑.zip','w',zipfile.ZIP_DEFLATED) as z:
    for name in names:z.write(root/name,name)
print(json.dumps({'pdf_pages':1,'objects':len(geom),'zip_bytes':(root/'Figure3-直观版-可编辑.zip').stat().st_size}))
