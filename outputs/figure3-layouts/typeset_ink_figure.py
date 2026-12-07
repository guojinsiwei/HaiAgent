"""Typeset the labels on the existing pen-drawn, editable Figure 3."""
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import ImageFont

root = Path(__file__).resolve().parent
source = root / "P1-hand-ink"
output = root / "P1-ink-typeset"
output.mkdir(exist_ok=True)
ns = "http://www.w3.org/2000/svg"
ET.register_namespace("", ns)
svg = ET.parse(source / "Figure3.svg")
drawing = ET.parse(source / "Figure3.drawio")
cells = {c.get("id"): c for c in drawing.iter("mxCell")}
headings = {"n5", "n8", "n9", "n15", "n52", "n91", "n132", "n157", "n191"}
changed = 0

for label in svg.iter(f"{{{ns}}}text"):
    if label.get("font-family") != "Segoe Print":
        continue
    cell = cells[label.get("id")]
    box = cell.find("mxGeometry")
    is_heading = label.get("id") in headings
    size = int(label.get("font-size"))
    font_file = "arialbd.ttf" if is_heading else "arial.ttf"
    font = ImageFont.truetype(str(Path("C:/Windows/Fonts") / font_file), size)
    span, = label
    assert span.text == cell.get("value")
    assert font.getlength(span.text) < float(box.get("width"))
    # The same baseline across each line of type keeps the capitals aligned.
    cap_top, cap_bottom = font.getbbox("H", anchor="ls")[1::2]
    center = float(box.get("y")) + float(box.get("height")) / 2
    span.set("y", f"{center - (cap_top + cap_bottom) / 2:g}")
    label.set("font-family", "Arial")
    label.set("font-weight", "700" if is_heading else "400")
    style = cell.get("style").replace("fontFamily=Segoe Print;", "fontFamily=Arial;")
    if not is_heading:
        style = style.replace("fontStyle=1;", "fontStyle=0;")
    cell.set("style", style)
    changed += 1

assert changed == 17
svg.write(output / "Figure3.svg", encoding="utf-8")
drawing.write(output / "Figure3.drawio", encoding="utf-8", xml_declaration=True)

title = "P1 手绘线条·常规字体"
for name, updates in [
    ("layout", {"slug": output.name, "label": title}),
    ("style", {"title": title, "heading": "Arial Bold", "annotation": "Arial"}),
]:
    path = name + ".json"
    data = json.loads((source / path).read_text(encoding="utf-8"))
    data.update(updates)
    (output / path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
