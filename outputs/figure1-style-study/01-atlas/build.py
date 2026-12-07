"""Editorial plate comparing branch units, with a matched-cohort dot plot."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

OUT = Path(__file__).resolve().parent
PROJECT = OUT.parents[2]
sys.path.insert(0, str(PROJECT / 'outputs/figure3-layouts'))
from common import Drawing, ns

data = json.loads((PROJECT / 'projects/os150-final-four-20261109/CORRECTED-SCORES.json').read_text(encoding='utf-8'))['common6']
fig = Drawing()
W, H = 1740, 739
ink, gray, light = '#232523', '#5B605E', '#D7D6CE'
rust, faint, white = '#9F4326', '#F6E9E0', '#FFFFFF'
blue = '#526677'

def text(x, y, w, h, s, size=22, color=ink, bold=False, align='left', serif=False):
    fig.text(x,y,w,h,s,size,color,bold,align,serif)

def rect(x,y,w,h,fill,stroke='none',r=0,sw=1.5):
    fig.rect(x,y,w,h,fill,stroke,r,sw)

def line(pts,c=ink,sw=2,arrow=False,dash=False):
    fig.line(pts,c,sw,arrow,dash)

def dot(x,y,r,fill,stroke='none',sw=1.5):
    fig.ellipse(x-r,y-r,2*r,2*r,fill,stroke,sw)

def glyph(x,y,c,selected=False):
    rect(x-20,y-15,40,30,white,c,2,2.5)
    rect(x-18,y-13,36,6,c)
    line([(x-12,y-2),(x+11,y-2)],c,1.4)
    line([(x-12,y+5),(x+3,y+5)],c,1.4)
    if selected:
        rect(x+11,y+3,13,13,c,white,1,1.4)

def record(x,y,w,name,amount,accent,sw=1.5):
    rect(x,y,w,41,'white',accent,0,sw)
    line([(x+w*.57,y),(x+w*.57,y+41)],accent,sw)
    text(x+6,y,w*.57-8,41,name,24,accent,True,'center',True)
    text(x+w*.57,y,w*.43,41,str(amount),24,accent,True,'center',True)

text(35,20,815,65,"Exploring a spreadsheet sort",42,ink,True,'left',True)
text(895,20,809,65,"OSWorld pilot results",42,ink,True,'left',True)
line([(36,94),(839,94)],ink,2.3)
line([(896,94),(1704,94)],ink,2.3)
line([(866,106),(866,701)],light,1.4)

# One common task and source row tie the two side-by-side diagrams together.
text(37,116,385,34,"Sort records by amount.",26,ink,True,'left',True)
text(38,154,430,34,"Keep each name with its amount.",22,gray)
text(511,118,299,32,"Original records",22,gray,False,'left',True)
record(510,157,151,'Ava',80,ink)
record(675,157,151,'Bo',25,ink)
line([(36,220),(838,220)],light,1.6)
line([(417,246),(417,667)],light,1.3)

text(36,244,370,42,"Action tree search",30,ink,True,'left',True)
text(36,293,365,38,"Koh et al. (2025)",22,gray)
text(441,244,399,42,"Semantic route exploration",28,rust,True,'left',True)
text(441,293,380,38,"SAGE",22,rust,True)

# One frontier is expanded after value-guided choice. No outcome is ascribed to the comparator.
glyph(191,376,blue)
text(219,355,172,40,"Current state",20,blue)
line([(191,392),(191,402),(100,436),(100,459)],blue,2.7,True)
line([(191,402),(293,436),(293,459)],blue,2.7,True)
text(47,410,108,29,"Menu",20,ink,False,'left',True)
text(267,410,131,29,"Shortcut",20,ink,False,'left',True)
glyph(100,483,blue,True)
glyph(293,483,blue)
line([(100,499),(100,511),(68,533),(68,551)],blue,2.5,True)
line([(100,511),(139,533),(139,551)],blue,2.5,True)
glyph(68,574,blue)
glyph(139,574,blue)
text(195,526,201,72,"Expand a highly\nvalued state",21,blue,True)
text(38,616,367,54,"Branch on candidate actions.",22,ink,True,'left',True)

# Two alternative selection scopes, with a concrete failed invariant and a recovery action.
text(443,350,163,33,"Selection",23,gray,False,'left',True)
text(646,350,190,33,"Ava’s record",23,gray,False,'center',True)
line([(441,391),(837,391)],light,1.5)
text(441,406,184,36,"Amount only",23,ink,True)
record(650,403,164,'Ava',25,rust,2.2)
text(650,451,170,32,"Expected 80",20,rust,True,'center')
line([(457,451),(457,516)],rust,2.5,True)
text(476,463,153,43,"Undo sort",20,gray)
text(441,532,195,36,"Whole rows",23,ink,True)
record(650,529,164,'Ava',80,ink,2.2)
text(646,573,175,32,"Pair restored",20,ink,False,'center')
text(441,616,395,54,"Change scope and verify the pair.",22,rust,True,'left',True)

text(897,116,791,42,"Six configurations on the same 150 tasks",28,ink,True,'left',True)
text(898,164,803,34,"112 online training  ·  32 early holdout  ·  6 final holdout",21,gray)
text(897,222,337,35,"Solver configuration",22,ink,True,'left',True)
text(1271,215,335,35,"Task success (%)",22,ink,True,'center',True)
text(1626,222,77,35,"Score",22,ink,True,'right',True)
left, right = 1261, 1598
def px(pct):
    return left+(pct-35)/25*(right-left)
for tick in [35,40,45,50,55,60]:
    x=px(tick)
    text(x-20,258,40,29,str(tick),20,gray,False,'center')
    line([(x,290),(x,578)],light,1.2)

arms = [
    ('baseline', 'Single solver'), ('exploration', 'Exploration'),
    ('local_memory', 'Local memory'), ('exploration_local', 'Exploration + local memory'),
    ('task_memory', 'Above + cross-task experience'), ('ZH', 'Full pilot system (ALL)'),
]
base = 100*data['success']['baseline']/data['n']
refx = px(base)
line([(refx,290),(refx,579)],blue,1.7,False,True)
for i,(arm,name) in enumerate(arms):
    y=311+51*i
    pct=100*data['success'][arm]/data['n']
    chosen=arm=='exploration_local'
    c=rust if chosen else ink
    text(897,y-19,351,38,name,22,c,chosen,serif=True)
    if arm!='baseline':
        line([(refx,y),(px(pct),y)],rust if chosen else '#878A87',6 if chosen else 3)
        dot(refx,y,4.5,white,blue,1.7)
    dot(px(pct),y,8 if chosen else 6.6,rust if chosen else ink)
    text(1622,y-19,81,38,f"{pct:.1f}",24,c,True,'right',True)

gain=100*(data['success']['exploration_local']-data['success']['baseline'])/data['n']
rect(896,606,808,75,faint)
text(913,610,220,65,f"+{gain:.1f} pp",41,rust,True,'left',True)
text(1155,612,536,64,"Exploration with local memory\nversus the single solver",21,ink)
text(37,684,802,33,"Illustrative sorting example",19,gray,False,'left',True)
text(896,684,808,33,"Points show observed success. Lines start at the single-solver score.",19,gray,False,'left',True)

with TemporaryDirectory() as scratch:
    dest=Path(scratch)
    ns.update(ROOT=dest,W=W,H=H)
    fig.export()
    fit=json.loads((dest/'text-fit.json').read_text(encoding='utf-8'))
    if fit: raise ValueError(fit)
    svg=(dest/'Figure3.svg').read_text(encoding='utf-8').replace('Figure 3. Semantic exploration and workflow self-evolution','Figure 1. Exploring a spreadsheet sort and OSWorld pilot results')
    (OUT/'Figure1.svg').write_text(svg,encoding='utf-8')
    xml=ET.parse(dest/'Figure3.drawio')
    xml.find('diagram').set('name','Figure 1 — Editorial plate')
    xml.find('diagram').set('id','figure1-atlas')
    xml.write(OUT/'Figure1.drawio',encoding='utf-8',xml_declaration=True)
