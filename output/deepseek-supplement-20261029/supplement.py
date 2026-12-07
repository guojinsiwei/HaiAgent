from pathlib import Path
from io import BytesIO
import hashlib, json, shutil
from PIL import Image
from docx import Document
from docx.shared import Cm, Pt
from docx.enum.section import WD_SECTION_START, WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH

work = Path(__file__).resolve().parent
source = Path(r'C:\Users\54177\Desktop\1_报销\01报销文档\DeepSeek官方支付截图及发票.docx')
pricing = Path(r'C:\Users\54177\Desktop\1_报销\04官网收费标准\DeepSeek-现行收费标准.png')
source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
shutil.copy2(source, work / '修改前备份.docx')
doc = Document(source)
old_images = [hashlib.sha256(doc.part.related_parts[s._inline.graphic.graphicData.pic.blipFill.blip.embed].blob).hexdigest() for s in doc.inline_shapes]
im = Image.open(pricing)
assert im.size == (699, 2335)
images = []
for name, box in [('官网模型价格.png', (0, 0, 699, 1065)), ('官网计费及扣费规则.png', (0, 1060, 699, 1750))]:
    path = work / name
    im.crop(box).save(path)
    images.append(path)

section = doc.add_section(WD_SECTION_START.NEW_PAGE)
section.orientation = WD_ORIENT.PORTRAIT
section.page_width, section.page_height = Cm(21), Cm(29.7)
section.top_margin = section.bottom_margin = Cm(1.2)
section.left_margin = section.right_margin = Cm(1.3)
for i, path in enumerate(images):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fmt = p.paragraph_format
    fmt.page_break_before = bool(i)
    fmt.space_before = fmt.space_after = Pt(0)
    fmt.line_spacing = 1.0
    fmt.keep_with_next = False
    run = p.add_run()
    run.font.size = Pt(1)
    w, h = Image.open(path).size
    scale = min(18.4/w, 27.0/h)
    run.add_picture(str(path), width=Cm(w*scale), height=Cm(h*scale))

out = work / source.name
doc.save(out)
check = Document(out)
new_images = [hashlib.sha256(check.part.related_parts[s._inline.graphic.graphicData.pic.blipFill.blip.embed].blob).hexdigest() for s in check.inline_shapes]
assert new_images[:len(old_images)] == old_images
assert len(new_images) == len(old_images)+2
assert not any(p.text.strip() for p in check.paragraphs)
audit = {'source':str(source), 'source_sha256':source_hash, 'output_sha256':hashlib.sha256(out.read_bytes()).hexdigest(), 'original_images':len(old_images), 'new_images':len(new_images), 'original_image_payloads_preserved':True, 'added':['官网模型价格', '官网计费及扣费规则'], 'source_screenshot':str(pricing), 'pure_images':True}
(work/'核验.json').write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(audit, ensure_ascii=False, indent=2))
