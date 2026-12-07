"""Route comparison and a two-factor display of the audited OSWorld pilot."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

OUT = Path(__file__).resolve().parent
OUTPUTS = OUT.parents[1]
sys.path.insert(0, str(OUTPUTS / "figure3-layouts"))
from common import Drawing, ns

data_path = OUTPUTS.parent / "projects/os150-final-four-20261109/CORRECTED-SCORES.json"
cohort = json.loads(data_path.read_text(encoding="utf-8"))["common6"]
total, scores = cohort["n"], cohort["success"]

fig = Drawing()
W, H = 1680, 745
night, ink = "#1B303B", "#192C36"
white, frost, faded = "#FFFFFF", "#E2EEED", "#BECDCF"
amber, mint, sea = "#F1BB71", "#83DEB6", "#17654F"
line, paper = "#CEDAD6", "#FBFCF8"

def text(x, y, width, height, value, size, color, bold=False, align="left"):
    fig.text(x,y,width,height,value,size,color,bold,align)

def rect(x,y,w,h,fill,stroke="none",sw=0):
    fig.rect(x,y,w,h,fill,stroke,0,sw)

def track(points,color,width=4,arrow=False,dash=False):
    fig.line(points,color,width,arrow,dash)

def station(x,y,color,terminal=False):
    radius=12
    fig.ellipse(x-radius,y-radius,24,24,night,color,4)
    if terminal:
        fig.ellipse(x-5,y-5,10,10,color,"none",0)

def value(key):
    return f"{100*scores[key]/total:.1f}%"

rect(0,0,876,H,night)
rect(876,0,W-876,H,paper)
text(38,24,799,72,"What changes after a sort?",46,white,True)
text(40,105,798,35,"Sort by amount and keep each customer’s record intact.",23,frost)
track([(40,156),(834,156)],"#526671",1.5)

text(40,180,640,47,"Search over GUI actions",32,amber,True)
text(595,185,237,35,"Koh et al., 2025",22,faded,False,"right")
text(48,289,170,34,"GUI state",23,frost,True)
track([(77,341),(190,341),(236,282),(330,282)],amber)
track([(190,341),(236,390),(330,390)],amber)
track([(350,282),(497,282),(548,330),(652,330)],amber,4,True)
track([(350,390),(497,390),(548,342),(652,342)],amber,3,True,True)
station(77,341,amber)
station(340,282,amber,True)
station(340,390,amber)
text(242,232,220,39,"Menu command",23,frost)
text(235,402,252,38,"Keyboard shortcut",23,frost)
text(673,286,174,91,"Rank the\nresulting\nGUI states",23,white,True)

track([(40,457),(834,457)],"#526671",1.5)
text(40,472,789,51,"SAGE tests the route’s premise",32,mint,True)
text(42,532,772,33,"Does Ava still have her original amount, 80?",23,frost)
positions = [89, 403, 714]
track([(positions[0],614),(positions[2],614)],mint,5)
for idx, x in enumerate(positions):
    station(x,614,mint,idx==2)
text(46,567,208,39,"Ava  ·  25",25,amber,True)
text(306,567,263,39,"Select whole rows",24,white,True)
text(640,567,195,39,"Ava  ·  80",25,mint,True)
text(45,639,244,69,"Detect a broken\ncustomer–amount pair",22,frost)
text(315,639,258,69,"Restore the data and\nexpand the sort range",22,frost)
text(619,639,220,69,"Verify sorted rows\nand original pairings",22,frost)

text(920,24,729,66,"Exploration × local memory",42,ink,True)
text(923,101,699,38,"OSWorld pilot   /   150 matched tasks",26,sea,True)

text(1157,155,453,39,"Task-local memory",26,ink,True,"center")
for x,label in [(1155,"Off"),(1402,"On")]:
    text(x,206,226,32,label,23,ink,True,"center")
text(922,269,120,40,"Semantic",22,ink,True)
text(922,300,140,40,"exploration",22,ink,True)
text(1061,288,70,37,"Off",23,ink,True,"right")
text(1061,419,70,37,"On",23,ink,True,"right")

cells = [
    (1155,248,"baseline","#E8ECE8",ink),
    (1402,248,"local_memory","#E6ECE5",ink),
    (1155,379,"exploration","#D3E6D9",ink),
    (1402,379,"exploration_local",sea,white),
]
for x,y,key,fill,foreground in cells:
    rect(x,y,226,122,fill)
    text(x+12,y+9,202,59,value(key),43,foreground,True,"center")
    text(x+9,y+68,208,40,f"{scores[key]} / {total} tasks",23,foreground,False,"center")
track([(922,532),(1628,532)],line,2)
text(922,543,699,35,"Extended configurations",23,ink,True)
for key,label,y in [
    ("task_memory","Exploration + local + cross-task memory",583),
    ("ZH","Full pilot system (ALL)",627),
]:
    text(923,y,547,40,label,24,ink)
    text(1490,y,135,40,value(key),26,sea,True,"right")
text(923,687,727,39,"112 online training  /  32 early holdout  /  6 final holdout",22,"#4A5F5B")

with TemporaryDirectory() as tmp:
    tmp=Path(tmp)
    ns.update(ROOT=tmp,W=W,H=H)
    fig.export()
    issues=json.loads((tmp/"text-fit.json").read_text(encoding="utf-8"))
    if issues:
        raise ValueError(issues)
    svg=(tmp/"Figure3.svg").read_text(encoding="utf-8").replace(
        "Figure 3. Semantic exploration and workflow self-evolution",
        "Figure 1. Exploring actions and testing a route's premise")
    (OUT/"Figure1.svg").write_text(svg, encoding="utf-8")
    doc=ET.parse(tmp/"Figure3.drawio")
    doc.find("diagram").set("name","Figure 1 — Route map")
    doc.find("diagram").set("id","figure1-routes")
    doc.write(OUT/"Figure1.drawio",encoding="utf-8",xml_declaration=True)
