from zipfile import ZipFile
from lxml import etree as E
from PIL import Image,ImageDraw
from pathlib import Path
import io,json
p=Path(__file__).resolve().parent
z=ZipFile(r'C:/Users/54177/xwechat_files/wxid_5t3x1tx79fan11_b93f/msg/file/2026-11/论文绘图(2).docx')
links={x.get('Id'):x.get('Target') for x in E.fromstring(z.read('word/_rels/document.xml.rels'))}
root=E.fromstring(z.read('word/document.xml'))
ids=root.xpath('//*[local-name()="blip"]/@*[local-name()="embed"]')
(p/'references').mkdir(exist_ok=True)
records=[]
for i,rid in enumerate(ids,1):
 name=links[rid]; raw=z.read('word/'+name); im=Image.open(io.BytesIO(raw)).convert('RGB'); im.save(p/'references'/f'{i:02}.png'); records.append({'index':i,'media':name,'size':im.size})
for start in range(0,len(records),12):
 sheet=Image.new('RGB',(1600,1080),'#eeeeee'); draw=ImageDraw.Draw(sheet)
 for j,rec in enumerate(records[start:start+12]):
  im=Image.open(p/'references'/f'{rec["index"]:02}.png'); im.thumbnail((510,235)); x=(j%3)*530+10; y=(j//3)*270+25; sheet.paste(im,(x,y)); draw.text((x,y-20),f'Template {rec["index"]:02} | {rec["size"]}',fill='black')
 sheet.save(p/f'references-{start//12+1}.png')
(p/'references.json').write_text(json.dumps(records,indent=2),encoding='utf8')
print(len(records))
