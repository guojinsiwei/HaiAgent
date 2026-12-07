from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import json,xml.etree.ElementTree as ET,zipfile
r=Path(__file__).parent;names=['11-map-wheel','12-three-scenes','13-nested-islands'];titles=['01   Route map + evolution wheel','02   Three scenes + evolution track','03   Central task + outer evolution loop']
sheet=Image.new('RGB',(1500,3060),'#E7E9EA');dr=ImageDraw.Draw(sheet);font=ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf',32)
mx=ET.Element('mxfile',host='app.diagrams.net',type='device')
for i,name in enumerate(names):
    d=r/'variants'/name;im=Image.open(d/'native-preview.png').convert('RGB');im.thumbnail((1460,950));sheet.paste(im,(20,i*1020+66));dr.text((30,i*1020+18),titles[i],font=font,fill='#263849')
    root=ET.parse(d/'Figure3.drawio').getroot();pg=root.find('diagram');pg.set('id','graphic'+str(i));pg.set('name',titles[i]);mx.append(pg)
    cells=pg.findall('.//mxCell');assert len({c.get('id') for c in cells})==len(cells)
    v=json.loads((d/'verification.json').read_text(encoding='utf-8'));assert not v['outside'];assert json.loads((d/'text-fit.json').read_text(encoding='utf-8'))==[]
    v['visual_review']='Agent inspected rendered previews, corrected return paths and label placement; no external human sign-off.'
    (d/'verification.json').write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
sheet.save(r/'图三图形化三种排版对照.png')
target=r/'图三图形化三种排版.drawio';ET.ElementTree(mx).write(target,encoding='utf-8',xml_declaration=True)
with zipfile.ZipFile(r/'图三图形化三版可编辑包.zip','w',zipfile.ZIP_DEFLATED) as z:
    z.write(target,target.name)
    for name in names:
        for file in ['Figure3.svg','Figure3.drawio','Figure3.pdf','preview.png','design-notes.txt']:
            p=r/'variants'/name/file;z.write(p,name+'/'+file)
    for p in (r/'icon-assets').iterdir():z.write(p,'icon-assets/'+p.name)
    for file in ['build_graphic_layouts.py','common.py','engine_base.py']:z.write(r/file,'source/'+file)
print('3 editable pages; unique object IDs; no text overflow; SVG, PDF and PNG exports packaged.')
