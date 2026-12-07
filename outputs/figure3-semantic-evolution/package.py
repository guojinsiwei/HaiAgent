from pathlib import Path
import json,zipfile
from pypdf import PdfReader
import pypdfium2 as pdfium

root=Path(__file__).resolve().parent
pdf=PdfReader(root/'Figure3.pdf')
assert len(pdf.pages)==1
assert 'Semantic' in (pdf.pages[0].extract_text() or '') or 'semantic' in (pdf.pages[0].extract_text() or '')
doc=pdfium.PdfDocument(str(root/'Figure3.pdf'))
doc[0].render(scale=2).to_pil().save(root/'Figure3-paper-width.png')
record=json.loads((root/'verification.json').read_text())
record.update(pdf_pages=1,pdf_size_inches=[round(float(pdf.pages[0].mediabox.width)/72,2),round(float(pdf.pages[0].mediabox.height)/72,2)],
              visual_qa='Root agent viewed both SVG/Chrome and native mxGraph render; all expected panels visible, text fitted, groups transparent. Semantic review by a second agent; revised-route execution bridge and training-only feedback clarified.',
              source_font_adaptation='23–38 source px at width 1800; vector files remain scalable. Intended as a review draft at full paper width.',
              editable_objects=144,editable_groups=9)
(root/'verification.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
(root/'使用说明.txt').write_text('图三：语义探索与工作流自进化\n\nFigure3.drawio：推荐编辑文件。用 diagrams.net / Draw.io 打开。九组界面、路线、经验和工作流示意可整组移动；进入组合或取消组合后可单独编辑文字、节点与图形。关键箭头已绑定对象，部分外圈折线使用固定转折点，移动布局时可拖动折点。\nFigure3.svg：矢量可编辑文件，文字保留为真实文本，可用 Inkscape / Illustrator 编辑。\nFigure3.pdf：单页矢量导出版，7.2 × 5.6 英寸。\nFigure3.png：3600 × 2800 高清预览。\nFigure3-preview.png：1800 × 1400 便于查看的预览。\nFigure3-caption.txt：中英文图注。\n\n上方展开任务内语义探索，下方展开训练任务间的角色工作流自进化。界面和角色图为示意，未把局部可执行检查画成成功率收益。\n\n已用原生 mxGraph 解码并渲染 Draw.io，核验 144 个绘图对象、73 个文本对象、9 个组合，内嵌位图对象为 0。完成 SVG 和 Draw.io 两种渲染的目视检查，PDF 为单页。\n\n复现：先运行 build.py，再运行 render_verify.cjs，最后运行 package.py。所用运行时路径记录在脚本内。\n',encoding='utf-8')
files=['Figure3.drawio','Figure3.svg','Figure3.pdf','Figure3.png','Figure3-preview.png','Figure3-caption.txt','使用说明.txt','build.py','render_verify.cjs','package.py','design-notes.txt','verification.json']
with zipfile.ZipFile(root/'Figure3-Editable.zip','w',zipfile.ZIP_DEFLATED) as z:
    for name in files:z.write(root/name,name)
print(json.dumps({'pdf_pages':len(pdf.pages),'files':len(files),'zip_bytes':(root/'Figure3-Editable.zip').stat().st_size}))
