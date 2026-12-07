from pathlib import Path
from io import BytesIO
from shutil import copy2
from hashlib import sha256
import json
from PIL import Image
from docx import Document
from docx.shared import Cm, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT = Path(__file__).resolve().parent
DESKTOP = Path(r'C:\Users\54177\Desktop\大创报销付款详情-20261026')
audit = {}

def extract(doc, kind):
    out = []
    folder = ROOT / kind
    folder.mkdir(exist_ok=True)
    for i, shape in enumerate(doc.inline_shapes):
        rid = shape._inline.graphic.graphicData.pic.blipFill.blip.embed
        part = doc.part.related_parts[rid]
        blob = part.blob
        suffix = '.png' if part.content_type == 'image/png' else '.jpg'
        path = folder / f'original-{i:02}{suffix}'
        path.write_bytes(blob)
        out.append(path)
    return out

def rotate_invoice(path):
    im = Image.open(path)
    if im.width <= im.height:
        return path
    out = path.with_name(path.stem + '-rotated.png')
    im.transpose(Image.Transpose.ROTATE_270).save(out)
    # Exact quarter-turn only; no interpolation, cropping or content changes.
    assert Image.open(out).transpose(Image.Transpose.ROTATE_90).tobytes() == im.tobytes()
    return out

def clean(doc):
    for e in list(doc._element.body):
        if e.tag.rsplit('}', 1)[-1] != 'sectPr':
            doc._element.body.remove(e)
    s = doc.sections[0]
    s.page_width = Cm(21)
    s.page_height = Cm(29.7)
    s.top_margin = Cm(1.35)
    s.bottom_margin = Cm(1.35)
    s.left_margin = Cm(1.4)
    s.right_margin = Cm(1.4)
    align = OxmlElement('w:vAlign')
    align.set(qn('w:val'), 'center')
    s._sectPr.append(align)
    for area in (s.header, s.footer, s.first_page_header, s.first_page_footer, s.even_page_header, s.even_page_footer):
        for e in list(area._element):
            area._element.remove(e)
    return doc

def add_page(doc, paths, first=False):
    for i, path in enumerate(paths):
        p = doc.add_paragraph()
        fmt = p.paragraph_format
        fmt.page_break_before = not first and i == 0
        fmt.space_before = Pt(0)
        fmt.space_after = Pt(8 if len(paths) > 1 and i == 0 else 0)
        fmt.line_spacing = 1
        fmt.keep_together = True
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        im = Image.open(path)
        max_width, max_height = 18.0, (12.8 if len(paths) > 1 else 26.4)
        width = min(max_width, max_height * im.width / im.height)
        run = p.add_run()
        run.font.size = Pt(1)
        run.add_picture(str(path), width=Cm(width))

def payment_pages(paths):
    pages, pending = [], []
    for path in paths:
        im = Image.open(path)
        if im.height / im.width > 1.3:
            if pending:
                pages.append(pending); pending = []
            pages.append([path])
        else:
            pending.append(path)
            if len(pending) == 2:
                pages.append(pending); pending = []
    if pending:
        pages.append(pending)
    return pages

for kind, filename in [('deepseek', 'DeepSeek官方支付截图及发票.docx'), ('taotoken', 'TaoToken两个账号支付截图.docx')]:
    source = DESKTOP / filename
    copy2(source, ROOT / ('整理前备份-' + filename))
    doc = Document(source)
    pics = extract(doc, kind)
    if kind == 'deepseek':
        assert len(pics) == 17
        payment = pics[1:16]
        pages = [[rotate_invoice(pics[0])]] + payment_pages(payment) + [[pics[16]]]
        price = Image.open(ROOT.parent / 'reimbursement/evidence/DeepSeek-现行收费标准.png')
        for index, (top, bottom) in enumerate([(0, 1050), (1000, 1750)]):
            part = ROOT / kind / f'收费标准-{index+1}.png'
            price.crop((0, top, price.width, bottom)).save(part)
            pages.append([part])
        assert len(payment) == 15
        amount = '5810.00'
        invoices = ['5466.05']
    else:
        assert len(pics) == 23
        payment = pics[2:21]
        pages = [[rotate_invoice(pics[0])], [rotate_invoice(pics[1])]] + payment_pages(payment)
        pages.extend([[pics[21]], [ROOT.parent / 'taotoken-8991-completion-20261028/账号8991-累计用量.jpg'],
                      [pics[22]], [ROOT.parent / 'taotoken-second-20261027/用户8601-累计用量.jpg'],
                      [ROOT.parent / 'reimbursement/evidence/TaoToken-收费标准.png']])
        assert len(payment) == 19
        amount = '3085.00'
        invoices = ['644.00', '2441.00']
    assert len({sha256(p.read_bytes()).hexdigest() for p in payment}) == len(payment)
    doc = clean(doc)
    for i, paths in enumerate(pages):
        add_page(doc, paths, first=i == 0)
    out = ROOT / filename
    doc.save(out)
    check = Document(out)
    assert not any(p.text for p in check.paragraphs)
    assert not check.tables
    assert len(check.inline_shapes) == sum(map(len, pages))
    # Every source payment image is retained as its exact original byte stream.
    output_hashes = {sha256(check.part.related_parts[s._inline.graphic.graphicData.pic.blipFill.blip.embed].blob).hexdigest() for s in check.inline_shapes}
    assert all(sha256(p.read_bytes()).hexdigest() in output_hashes for p in payment)
    audit[kind] = dict(payment_count=len(payment), payment_total=amount, invoice_amounts=invoices,
                       expected_pages=len(pages), pictures=len(check.inline_shapes),
                       pages=[[str(p) for p in page] for page in pages],
                       checks='No explanatory text or tables; all payment images preserved byte for byte; landscape invoices rotated exactly 90 degrees.')
    print(filename, 'pages', len(pages), 'images', len(check.inline_shapes))

(ROOT / '核对记录.json').write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding='utf-8')
