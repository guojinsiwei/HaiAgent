from pathlib import Path
from lxml import etree as ET
from PIL import Image
from pypdf import PdfReader
import pypdfium2 as pdfium

work = Path(__file__).resolve().parent
out = work.parent / "case"
base = Path.home() / "Desktop" / "图三-06桉叶绿"
stem = "图三-06桉叶绿"
def all_labels(folder):
    svg = ET.parse(str(folder / f"{stem}.svg"))
    native = ET.parse(str(folder / f"{stem}.drawio"))
    labels = {node.get("id"): "\n".join(span.text for span in node) for node in svg.xpath('//*[local-name()="text"]')}
    for ident, text in labels.items():
        cell, = native.xpath('//mxCell[@id=$key]', key=ident)
        assert text == cell.get("value"), (ident,text,cell.get("value"))
    return labels, svg, native

old_labels, old_svg, old_native = all_labels(base)
labels, svg, native = all_labels(out)
assert sum(old_labels[k] != labels[k] for k in labels) == 9
for original, revised, search in [
    (old_svg,svg,'//*[local-name()="image"]'),
    (old_native,native,'//mxCell[contains(@style,"image=data:")]'),
]:
    old = original.xpath(search)
    new = revised.xpath(search)
    assert old and len(old) == len(new)
    assert [dict(n.attrib) for n in old] == [dict(n.attrib) for n in new]
oldpdf = PdfReader(base / f"{stem}.pdf")
pdf = PdfReader(out / f"{stem}.pdf")
assert len(pdf.pages) == len(oldpdf.pages) == 1
assert pdf.pages[0].mediabox == oldpdf.pages[0].mediabox
assert Image.open(base/f"{stem}.png").size == Image.open(out/f"{stem}.png").size == (1200,1515)
extracted = pdf.pages[0].extract_text()
for k in ["Marketing","All Reviews","Edit #351","Author unresolved","E16","E17","E18","Original screenshot crop","1 star","emma.lopez@gmail.com","Official score: 1"]:
    assert k in extracted, k
doc = pdfium.PdfDocument(out / f"{stem}.pdf")
doc[0].render(scale=1.45).to_pil().save(work / "pdf-page.png")
assert {x.suffix for x in out.iterdir()} == {".drawio",".svg",".png",".pdf"}
print('Verified editable labels, image payloads, one-page PDF and original page boxes, PNG resolution and PDF text.')
