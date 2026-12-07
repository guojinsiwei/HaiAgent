"""Update only the labels shared by the selected native and vector originals."""
from pathlib import Path
import re

from lxml import etree as ET
from PIL import ImageFont

work = Path(__file__).resolve().parent
out = work.parent / "case"
source = Path.home() / "Desktop" / "图三-06桉叶绿"
stem = "图三-06桉叶绿"
vector = ET.parse(str(source / f"{stem}.svg"))
drawing = ET.parse(str(source / f"{stem}.drawio"))
out.mkdir(parents=True, exist_ok=True)

# svgId, approved original label, revised label, optional native font size/box.
replacements = [
    ("n52", "Name clicks repeat", "Name click reopens the editor", None, None),
    ("n126", "E13–E15 · still unresolved", "E13–E15 · Cancel, click, cancel + hover", 20, None),
    ("n184", "No new evidence", "Author unresolved", None, None),
    ("n188", "Repeated action → revise the route", "Stalled identity check → revisit #351", None, None),
    ("n115", "Review #351", "Marketing\nE16", 17, (38, 112)),
    ("n116", "Review detail", "All Reviews\nE17", 17, (173, 126)),
    ("n117", "Author", "Edit #351\nE18", 17, (340, 104)),
    ("n127", "E16 → E17 → E18", "F18 confirms the author and email", None, None),
    ("n129", "F18 · original", "Original screenshot crop", 17, (300, 247)),
]
for node_id, old, new, size, box in replacements:
    label, = vector.xpath('//*[@id=$key]', key=node_id)
    cell, = drawing.xpath('//mxCell[@id=$key]', key=node_id)
    span, = list(label)
    geom = cell.find("mxGeometry")
    assert span.text == cell.get("value") == old
    style = cell.get("style")
    orig_size = int(label.get("font-size"))
    size = size or orig_size
    if size != orig_size:
        style, count = re.subn(fr"fontSize={orig_size};", f"fontSize={size};", style)
        assert count == 1
        label.set("font-size", str(size))
        # Original conventions: Arial Black optical centering at 0.34 em;
        # note text uses the Arial capital-height midpoint.
        y_center = float(geom.get("y")) + float(geom.get("height")) / 2
        if label.get("font-family") == "Arial Black":
            baseline = y_center + .34 * size
        else:
            font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", size)
            _, top, _, bottom = font.getbbox("H", anchor="ls")
            baseline = y_center - (top + bottom) / 2
        span.set("y", f"{baseline:g}")
    if box:
        x, width = box
        geom.set("x", str(x))
        geom.set("width", str(width))
        anchor = label.get("text-anchor")
        span.set("x", f"{x + width * {'start': 0, 'middle': .5, 'end': 1}[anchor]:g}")
    font_file = ("ariblk.ttf" if label.get("font-family") == "Arial Black" else
                 "arialbd.ttf" if label.get("font-weight") == "700" else "arial.ttf")
    font = ImageFont.truetype(f"C:/Windows/Fonts/{font_file}", size)
    width = float(geom.get("width"))
    assert max(map(font.getlength, new.splitlines())) <= width, (node_id, new, width)
    cell.set("value", new)
    cell.set("style", style)
    if "\n" in new:
        # Each of the three decision nodes has one two-line label below the arrows.
        # Keep event IDs with their controls in the native mxGraph object, too.
        geom.set("y", "1205")
        geom.set("height", "49")
        action, evidence = new.splitlines()
        span.text = action
        span.set("y", "1225")
        extra = ET.SubElement(label, span.tag, x=span.get("x"), y="1245")
        extra.text = evidence
    else:
        span.text = new

vector.write(str(out / f"{stem}.svg"), encoding="utf-8", xml_declaration=False)
drawing.write(str(out / f"{stem}.drawio"), encoding="utf-8", xml_declaration=True)
