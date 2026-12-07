from collect import ROOT
import pypdfium2 as pdfium
from PIL import Image,ImageOps,ImageDraw
targets=[('transformer',4),('cbam',3),('swin',2),('swin',5),('senet',2),('senet',3),('lora',2),('gat',4)]
sheet=Image.new('RGB',(1600,2400),'#cccccc')
for i,(name,p) in enumerate(targets):
 d=pdfium.PdfDocument(ROOT/(name+'.pdf'));im=d[p-1].render(scale=1.5).to_pil().convert('RGB');im.save(ROOT/f'{name}-page{p}.png')
 im.thumbnail((790,570));x=(i%2)*800;y=(i//2)*600
 sheet.paste(im,(x,y+25));ImageDraw.Draw(sheet).text((x+5,y+5),f'{name} page {p}',fill='black')
sheet.save(ROOT/'contact.png')
