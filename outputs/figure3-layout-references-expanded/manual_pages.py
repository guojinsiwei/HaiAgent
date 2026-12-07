from pathlib import Path
import pypdfium2 as p
from PIL import Image,ImageDraw
r=Path(__file__).resolve().parent
sh=Image.new('RGB',(1800,1500),'#ddd');dr=ImageDraw.Draw(sh)
for j,(n,k) in enumerate([('uitars',4),('uitars',7),('uitars',9),('mobileagentv2',4)]):
 d=p.PdfDocument(r/(n+'.pdf'));im=d[k-1].render(scale=1.5).to_pil().convert('RGB');im.save(r/(n+'-page'+str(k)+'.png'));im.thumbnail((440,1420));sh.paste(im,(j*450,30));dr.text((j*450+5,5),n+' p'+str(k),fill='black');d.close()
sh.save(r/'manual-pages.jpg')
