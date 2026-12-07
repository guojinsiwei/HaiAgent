"""Editable worksheet illustration and unit charts for the mixed-phase OSWorld pilot."""
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
import json
import sys

OUT = Path(__file__).resolve().parent
OUTPUTS = OUT.parents[1]
sys.path.insert(0, str(OUTPUTS / "figure3-layouts"))
from common import Drawing, ns

source = OUTPUTS.parent / "projects/os150-final-four-20261109/CORRECTED-SCORES.json"
cohort = json.loads(source.read_text(encoding="utf-8"))["common6"]
n = cohort["n"]
assert n == 150
d = Drawing()
W, H = 1800, 820
ink, soft, grid = "#192D2B", "#4B615D", "#BDD0C9"
leaf, red, lime = "#146B50", "#A7432B", "#C9E9AA"
redbg, greenbg, header = "#FCEDE5", "#E6F3E5", "#205746"
dark, bright, unfilled = "#242D35", "#F3F5EF", "#414A50"
white = "#FFFFFF"


def rect(x,y,w,h,fill,stroke="none",radius=0,weight=1):
    d.rect(x,y,w,h,fill,stroke,radius,weight)


def line(points, color, weight=2, arrow=False, dashed=False):
    d.line(points,color,weight,arrow,dashed)


def txt(x,y,w,h,s,sz=24,c=ink,b=False,align="left"):
    d.text(x,y,w,h,s,sz,c,b,align)


def dot(x,y,r,fill,stroke="none",weight=1):
    d.ellipse(x-r,y-r,2*r,2*r,fill,stroke,weight)


# A native spreadsheet split into three successive snapshots of the same two records.
txt(36,15,965,75,"Sorting the right rows",53,ink,True)
txt(39,87,965,43,"Sort by amount and preserve the customer–amount pairs.",27)
rect(38,155,979,316,white,grid,5,2)
rect(39,156,977,51,header)
rect(58,170,27,23,"none",white,1,2)
line([(59,178),(84,178)],white,1.4)
line([(68,171),(68,193)],white,1.4)
txt(99,159,470,44,"Customer records",24,white,True)
txt(686,159,309,44,"Illustrative worksheet",22,"#E2EEE8",False,"right")


def snapshot(x, caption, pairs, mark):
    widths = (38,161,110)
    num, mid, end = x+widths[0], x+sum(widths[:2]), x+sum(widths)
    txt(x,215,309,39,caption,23,red if mark=="partial" else leaf if mark=="whole" else ink,True,"center")
    y = 260
    rect(x,y,309,157,white,grid)
    rect(x+1,y+1,307,24,"#E7EDE9")
    rect(x+1,y+25,36,131,"#F5F8F5")
    txt(num,y,161,25,"A",18,soft,True,"center")
    txt(mid,y,110,25,"B",18,soft,True,"center")
    rows = [("Customer","Amount"),*pairs]
    rh=44
    for ri,(name,amt) in enumerate(rows):
        sy=y+25+ri*rh
        if mark=="partial" and ri>0:
            rect(mid,sy,110,rh,redbg)
        elif mark=="whole" and ri>0:
            rect(num,sy,271,rh,greenbg)
        line([(x,sy),(end,sy)],grid,1.2)
        txt(x,sy,38,rh,str(ri+1),17,soft,False,"center")
        txt(num+10,sy,150,rh,name,21 if ri==0 else 25,ink,ri==0)
        txt(mid,sy,110,rh,amt,21 if ri==0 else 25,
            red if mark=="partial" and ri>0 else ink,ri==0 or (mark=="partial" and ri>0),"center")
    for sx in (num,mid):
        line([(sx,y),(sx,y+157)],grid,1.3)
    if mark in {"partial","whole"}:
        start = mid if mark=="partial" else num
        hue = red if mark=="partial" else leaf
        rect(start,y+69,end-start,88,"none",hue,0,3)
        rect(end-3,y+154,7,7,hue)
    label={"input":"Original row pairs","partial":"Selected  B2:B3","whole":"Selected  A2:B3"}[mark]
    txt(x,425,309,35,label,20,red if mark=="partial" else leaf if mark=="whole" else soft,True,"center")


snapshot(51,"Original records",[("Ava","80"),("Bo","25")],"input")
snapshot(372,"Sort amounts only",[("Ava","25"),("Bo","80")],"partial")
snapshot(693,"Sort whole records",[("Bo","25"),("Ava","80")],"whole")
for sx in (365,686):
    line([(sx,220),(sx,459)],grid,1)

# An action fork is separated from the semantic evidence to avoid attributing a failed run to another method.
txt(39,494,225,37,"ACTION SEARCH",20,soft,True)
txt(39,531,242,34,"Koh et al. (2025)",21,soft)
line([(290,544),(320,544),(345,516),(372,516)],soft,2.7)
line([(320,544),(345,571),(372,571)],soft,2.7)
dot(288,544,8,soft)
dot(377,516,6,white,soft,2.2)
dot(377,571,6,white,soft,2.2)
txt(394,497,195,37,"Menu command",24,ink,True)
txt(394,552,230,37,"Keyboard shortcut",24,ink,True)
line([(630,517),(653,517),(674,544),(710,544)],soft,2.5,True)
line([(630,570),(653,570),(674,544)],soft,2.5)
txt(724,507,282,73,"Score the resulting\nGUI states.",24,ink)
line([(39,611),(1015,611)],grid,1.4)

txt(39,630,228,45,"SAGE",32,leaf,True)
txt(39,676,228,72,"Semantic route\nexploration",23,leaf)
for i,(cx,hue,title,detail) in enumerate([
    (289,red,"Inspect","Ava’s amount\nchanged from 80 to 25."),
    (538,leaf,"Revise","Restore the data.\nSelect both columns."),
    (794,leaf,"Verify","Bo keeps 25.\nAva keeps 80.")]):
    dot(cx,662,11,hue)
    if i<2:
        nx=(538,794)[i]
        line([(cx+18,662),(nx-20,662)],grid,2.7,True)
    txt(cx-14,683,243,38,title,25,hue,True)
    txt(cx-14,723,245,61,detail,21,ink)

# Each small multiple has one square per evaluated task.
rect(1052,0,748,820,dark)
txt(1086,19,672,65,"OSWorld pilot",48,bright,True)
txt(1088,92,677,35,"150 matched tasks per configuration",26,bright)
txt(1088,131,680,35,"112 training · 32 early holdout · 6 final holdout",22,"#BCC9C9")
line([(1088,184),(1764,184)],"#526265",1.4)
rect(1090,205,13,13,lime)
txt(1115,193,632,36,"One filled square represents one success.",20,"#E1E6DD")

candidates=[
    ("baseline","Single solver"),
    ("exploration","Semantic exploration"),
    ("local_memory","Task-local memory"),
    ("exploration_local","Exploration + local memory"),
    ("task_memory","Exploration + both memories"),
    ("ZH","Full pilot system (ALL)"),
]

for idx,(key,label) in enumerate(candidates):
    xx=1089+(idx%2)*352
    yy=255+(idx//2)*176
    count=cohort["success"][key]
    txt(xx,yy,329,34,label,21,bright,True)
    cell, step, rows, cols = 6.4, 9.8, 10, 15
    for ri in range(rows):
        for ci in range(cols):
            i=ri*cols+ci
            rect(xx+ci*step,yy+51+ri*step,cell,cell,lime if i<count else unfilled)
    txt(xx+160,yy+45,168,60,f"{100*count/n:.1f}%",38,lime,True)
    txt(xx+160,yy+105,155,32,f"{count} of {n}",21,"#D1DBD9")
    if idx<4:
        line([(xx,yy+160),(xx+316,yy+160)],"#435057",1)
line([(1088,779),(1764,779)],"#526265",1.4)

with TemporaryDirectory() as temp:
    temp = Path(temp)
    ns.update(ROOT=temp,W=W,H=H)
    d.export()
    issues=json.loads((temp/"text-fit.json").read_text(encoding="utf-8"))
    if issues:
        raise ValueError(issues)
    data=(temp/"Figure3.svg").read_text(encoding="utf-8").replace(
        "Figure 3. Semantic exploration and workflow self-evolution",
        "Figure 1. Annotated worksheet and OSWorld pilot")
    (OUT/"Figure1.svg").write_text(data,encoding="utf-8")
    diagram=ET.parse(temp/"Figure3.drawio")
    diagram.find("diagram").set("name","Figure 1 · Worksheet")
    diagram.find("diagram").set("id","worksheet")
    diagram.write(OUT/"Figure1.drawio",encoding="utf-8",xml_declaration=True)
