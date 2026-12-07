from pathlib import Path
import pypdfium2 as p
from PIL import Image, ImageDraw, ImageChops
import json, zipfile, xml.etree.ElementTree as ET
root=Path(__file__).resolve().parent
out=root/'render';pdf=p.PdfDocument(out/'review.pdf');assert len(pdf)==14,len(pdf)
stats=[]
for batch in range(4):
    sheet=Image.new('RGB',(1800,1340),'#ddd');dr=ImageDraw.Draw(sheet)
    for j,i in enumerate(range(batch*4,min(14,batch*4+4))):
        im=pdf[i].render(scale=2).to_pil().convert('RGB');im.save(out/f'page-{i+1:02d}.png')
        bb=ImageChops.difference(im,Image.new('RGB',im.size,'white')).getbbox()
        assert bb and bb[0]>30 and bb[1]>30 and bb[2]<im.width-30 and bb[3]<im.height-30
        stats.append(dict(page=i+1,ink_bbox=bb))
        im.thumbnail((880,630));x=j%2*900;y=j//2*670
        sheet.paste(im,(x+10,y+30));dr.text((x+10,y+8),str(i+1),fill='black')
    sheet.save(out/f'review-{batch}.jpg',quality=92)
with zipfile.ZipFile(next(root.glob('*.docx'))) as z:
    xml=ET.fromstring(z.read('word/document.xml'))
    assert not xml.findall('.//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t')
    assert len(xml.findall('.//{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}inline'))==14
(out/'verification.json').write_text(json.dumps(dict(pages=14,images=14,added_text=0,page_checks=stats),indent=2))
print('Verified 14 pages, 14 images, zero added text, all content within page margins.')
