"""Apply the Figure 1 content corrections to the selected desktop drawing."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parent
SOURCE = Path.home() / "Desktop" / "SAGE总览图-02手写版"
OUT = ROOT / "overview"
OUT.mkdir(exist_ok=True)
BASENAME = "SAGE总览图"
SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)
BLUE = "#365E78"
TEAL = "#24736D"
SIGNATURES = {
    ".svg": "68073040ad6697bcb67099ea6876a3c7c6fdba23674d57e04b9e5a4277831ee0",
    ".drawio": "18bdd7945d305579e843fad71ff9a4c8c6a62e7fc2837ffad4bca2c3a1189dab",
}


def read_original(suffix):
    source = SOURCE / (BASENAME + suffix)
    assert sha256(source.read_bytes()).hexdigest() == SIGNATURES[suffix]
    return ET.parse(source)


svg = read_original(".svg")
mx = read_original(".drawio")
svg_page = svg.getroot()
mx_page = mx.find(".//mxGraphModel/root")


def lookup(seq):
    ident = "f2-n" + str(seq)
    return tuple(page.find(f"*[@id='{ident}']") for page in (svg_page, mx_page))


def duplicate(source, ident):
    new = []
    for node, page in zip(lookup(source), (svg_page, mx_page)):
        clone = deepcopy(node)
        clone.set("id", "f2-n" + str(ident))
        page.insert(list(page).index(node) + 1, clone)
        new.append(clone)
    return new


def label(seq, lines, box=None, size=None, color=None):
    s, m = lookup(seq)
    g = m.find("mxGeometry")
    if box:
        for key, value in zip(("x", "y", "width", "height"), box):
            g.set(key, str(value))
    x, y, w, h = (float(g.get(k)) for k in ("x", "y", "width", "height"))
    size = size or int(s.get("font-size"))
    s.set("font-size", str(size))
    if color:
        s.set("fill", color)
    style = re.sub(r"fontSize=[^;]+;", f"fontSize={size};", m.get("style"))
    style = re.sub(r"fontColor=[^;]+;", f"fontColor={s.get('fill')};", style)
    m.set("style", style)
    m.set("value", "\n".join(lines))
    for child in list(s):
        s.remove(child)
    pitch = size * 1.24
    first = y + (h - len(lines) * pitch) / 2 + size
    for i, line in enumerate(lines):
        ET.SubElement(s, f"{{{SVG_NS}}}tspan",
                      x=f"{x + w/2:g}", y=f"{first + i*pitch:g}").text = line


def edge(seq, points, color):
    s, m = lookup(seq)
    s.set("points", " ".join(f"{x},{y}" for x,y in points))
    s.set("stroke", color)
    s.set("marker-end", f"url(#a{color[1:]})")
    m.set("style", re.sub(r"strokeColor=[^;]+", f"strokeColor={color}", m.get("style")))
    g = m.find("mxGeometry")
    for child in list(g):
        g.remove(child)
    for attr, (x,y) in [("sourcePoint",points[0]), ("targetPoint",points[-1])]:
        ET.SubElement(g, "mxPoint", {"as":attr, "x":str(x), "y":str(y)})
    if len(points) > 2:
        via = ET.SubElement(g, "Array", {"as":"points"})
        for x,y in points[1:-1]:
            ET.SubElement(via, "mxPoint", x=str(x), y=str(y))


# Allow room to label the forward edge. The other four roles remain in place.
critic_svg, critic_mx = lookup(160)
critic_svg.set("points", "2124,211 2144,231 2124,251 2104,231")
critic_mx.find("mxGeometry").set("x", "2104")
label(161, ["K"], box=(2104,211,40,40))
edge(159, [(1952,231),(2100,231)], BLUE)
duplicate(162, "claim-condition")
label("claim-condition", ["completion claim"], box=(1949,197,154,27), size=20, color=BLUE)
duplicate(159, "replan-edge")
edge("replan-edge", [(1929,254),(1929,287),(1713,287),(1713,254)], TEAL)
label(162, ["stalled → replan"], box=(1731,252,180,32), size=21, color=TEAL)

# The comparison uses a shared input and a proposed first action. Qualification
# here only enables training trials; task success is measured separately.
label(99, ["Propose and check", "Next training task", "Pass → try candidate",
           "Fail → retain parent"])
label(136, ["Parent Gₖ → request"])
label(137, ["Candidate G′ₖ → request"])
label(140, ["Check first GUI action requests · zero GUI rollout"])

svg.write(OUT/(BASENAME + ".svg"), encoding="utf-8")
mx.write(OUT/(BASENAME + ".drawio"), encoding="utf-8", xml_declaration=True)
