"""Build the editable Figure 1 draft from the archived OSWorld score ledger."""
import csv
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

OUT = Path(__file__).resolve().parent
PROJECT = OUT.parents[1]
sys.path.insert(0, str(OUT.parent / "figure3-layouts"))
from common import Drawing, ns

ledger = PROJECT / "projects/os150-final-four-20261109/CORRECTED-SCORES.json"
cohort = json.loads(ledger.read_text(encoding="utf-8"))["common6"]
n = cohort["n"]
rows = [
    ("baseline", "Single solver"),
    ("exploration", "Semantic exploration"),
    ("local_memory", "Task-local memory"),
    ("exploration_local", "Exploration + local memory"),
    ("task_memory", "Above + cross-task experience"),
    ("ZH", "Full pilot system (ALL)"),
]

ink, muted, grid = "#192F34", "#506169", "#D3DDDC"
green, deep, pale = "#347562", "#265B4C", "#E0EEE8"
blue, blue_fill = "#52788A", "#EEF4F6"
rust, rose = "#9C4B37", "#F8EBE4"
white = "#FFFFFF"
W, H = 1740, 735
fig = Drawing()

def words(x, y, w, h, message, size=23, color=ink, bold=False, align="left", serif=False):
    fig.text(x, y, w, h, message, size, color, bold, align, serif)

def box(x, y, w, h, fill="none", stroke="none", radius=0, sw=1.5):
    fig.rect(x, y, w, h, fill, stroke, radius, sw)

def path(points, color, width=2, arrow=False, dash=False):
    fig.line(points, color, width, arrow, dash)

def dot(x, y, radius, fill, stroke="none", width=2):
    fig.ellipse(x-radius,y-radius,2*radius,2*radius,fill,stroke,width)

def label(x, y, word, width):
    words(x, y, width, 32, word, 23, ink, True)

def small_sheet(x, y, w, pairs, tint, focus=None):
    col = round(w*.59)
    rh = 30
    box(x,y,w,rh*3,white,grid,3,1.8)
    box(x+1,y+1,w-2,rh-1,tint)
    if focus=="mismatch":
        box(x+1,y+rh+1,w-2,rh-1,rose)
    for i in (1,2):
        path([(x,y+rh*i),(x+w,y+rh*i)],grid,1.4)
    path([(x+col,y),(x+col,y+rh*3)],grid,1.4)
    for i,(a,b) in enumerate([("Customer","Amount"),*pairs]):
        color = rust if focus=="mismatch" and i==1 else ink
        words(x+10,y+rh*i,col-10,rh,a,19,color,i==0)
        words(x+col,y+rh*i,w-col,rh,b,19,color,i==0,"center")
    if focus=="range":
        box(x-1,y+rh,w+2,2*rh,"none",green,0,3)
        box(x+w-4,y+3*rh-4,8,8,green)

def check(x,y,color):
    path([(x-6,y),(x-1,y+5),(x+8,y-6)],color,3.3)

# Header and common input. Shown as a schematic throughout.
words(34,12,56,61,"(a)",34,green,True,"left",True)
words(98,12,835,61,"What does the agent explore?",39,ink,True,"left",True)
words(967,12,54,61,"(b)",34,green,True,"left",True)
words(1031,12,682,61,"OSWorld task success",39,ink,True,"left",True)
path([(38,84),(914,84)],ink,2.5)
path([(968,84),(1704,84)],ink,2.5)
path([(939,93),(939,704)],grid,1.6)

box(38,105,876,116,"#F2F6F5","none",5)
words(58,118,500,34,"Sort customer records by amount",26,ink,True)
words(58,157,510,33,"Keep each customer with their original amount.",22,muted)
small_sheet(612,118,274,[("Ava","80"),("Bo","25")],"#DCE7E3")

words(40,239,548,42,"Action-level tree search",29,blue,True)
words(622,244,284,34,"Koh et al. (2025)",21,muted,False,"right")
# Fork in action space. Circles denote reached GUI states.
path([(113,362),(160,362),(199,318),(240,318)],blue,3,True)
path([(160,362),(199,400),(240,400)],blue,3,True)
box(59,334,54,48,blue_fill,blue,4,2.7)
path([(60,346),(111,346)],blue,2)
path([(69,355),(100,355)],blue,2)
path([(69,365),(89,365)],blue,2)
dot(160,362,4,blue)
words(42,389,100,30,"GUI state",20,muted,False,"center")
for cy,action in [(318,"Menu command"),(400,"Keyboard shortcut")]:
    words(248,cy-17,210,34,action,22,ink,True)
    path([(461,cy),(512,cy)],blue,2.5,True)
    dot(528,cy,10,blue if cy==318 else white,blue,2.5)
path([(539,318),(625,318)],blue,3,True)
words(643,295,245,66,"Expand a high-value\nGUI state.",23,ink,True)
words(556,372,345,50,"Score candidate states",21,muted)

path([(40,444),(914,444)],grid,1.6)
words(40,457,850,43,"SAGE · Semantic route exploration",29,deep,True)
label(42,515,"Inspect a pairing",246)
label(345,515,"Revise the selection",270)
label(671,515,"Verify the rows",229)
small_sheet(42,559,222,[("Ava","25"),("Bo","80")],blue_fill,"mismatch")
small_sheet(350,559,222,[("Ava","80"),("Bo","25")],pale,"range")
small_sheet(672,559,232,[("Bo","25"),("Ava","80")],pale)
path([(276,604),(331,604)],green,3.6,True)
path([(586,604),(652,604)],green,3.6,True)
words(42,663,291,35,"Ava had 80 before sorting.",20,rust)
words(345,663,309,35,"Restore, then sort both columns.",20,deep)
dot(683,680,11,green)
check(683,680,white)
words(703,663,209,35,"Pairings preserved",20,deep,True)

# Data side. Bar lengths use the raw counts, never rounded display values.
words(968,106,733,34,"Pilot study on 150 matched tasks",27,ink,True)
words(968,147,735,33,"112 online training · 32 early holdout · 6 final holdout",22,muted)
plot_x, plot_right = 1294,1634
max_pct=60
axis_y=234
words(968,195,312,36,"Configuration",22,muted,True)
words(plot_x,185,398,32,"Task success (%)",22,muted,True)
row_y=[289,343,397,451,524,578]
for tick in (0,20,40,60):
    x=plot_x+tick/max_pct*(plot_right-plot_x)
    path([(x,258),(x,598)],grid,1.35)
    words(x-23,222,46,29,str(tick),20,muted,False,"center")
path([(968,487),(1704,487)],grid,1.4)
for (key,name),cy in zip(rows,row_y):
    count=cohort["success"][key]
    pct=count*100/n
    end=plot_x+pct/max_pct*(plot_right-plot_x)
    highlight=(key in {"exploration_local","ZH"})
    hue=deep if key=="ZH" else green if highlight else "#A5B8B5"
    words(968,cy-18,318,36,name,22,deep if highlight else ink,highlight)
    box(plot_x,cy-8,end-plot_x,16,hue)
    words(end+10,cy-18,73,36,f"{pct:.1f}",23,deep if highlight else ink,True)

box(968,626,736,73,pale,"none",5)
extra=cohort["success"]["exploration_local"]-cohort["success"]["baseline"]
words(985,637,129,49,f"+{extra} tasks",25,deep,True)
words(1129,632,561,58,"with exploration and local memory\ncompared with the single solver.",22,ink)

# Reuse the project's common native draw.io / SVG renderer.
with TemporaryDirectory() as tmp:
    tmp=Path(tmp)
    ns.update(ROOT=tmp,W=W,H=H)
    fig.export()
    fit=json.loads((tmp/"text-fit.json").read_text(encoding="utf-8"))
    if fit:
        raise ValueError(f"Labels do not fit: {fit}")
    svg=(tmp/"Figure3.svg").read_text(encoding="utf-8").replace(
        "Figure 3. Semantic exploration and workflow self-evolution",
        "Figure 1. Action-level search, semantic route exploration and OSWorld pilot results")
    (OUT/"Figure1.svg").write_text(svg,encoding="utf-8")
    dia=ET.parse(tmp/"Figure3.drawio")
    dia.find("diagram").set("name","Figure 1")
    dia.find("diagram").set("id","figure1")
    dia.write(OUT/"Figure1.drawio",encoding="utf-8",xml_declaration=True)

with (OUT/"source-data.csv").open("w",newline="",encoding="utf-8") as f:
    writer=csv.writer(f)
    writer.writerow(("arm","label","successes","tasks","success_rate_pct"))
    for key,name in rows:
        count=cohort["success"][key]
        writer.writerow((key,name,count,n,round(100*count/n,4)))
