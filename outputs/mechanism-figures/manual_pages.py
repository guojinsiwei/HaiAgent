from expand_collect import ROOT
from PIL import Image,ImageDraw
import pypdfium2 as p
targets=[('resnet',2),('mobilenetv2',3),('fca',4),('deformconv',3),('fpn',3),('panet',3),('cswin',4),('nat',2),('mamba',8),('bam',5),('sknet',3),('coordatt',3),('nafnet',3),('inceptionv3',4),('inceptionv4',4),('mobilenet',3)]
for b in range(4):
 s=Image.new('RGB',(1800,2400),'#ddd');draw=ImageDraw.Draw(s)
 for j,(n,k) in enumerate(targets[b*4:b*4+4]):
  im=p.PdfDocument(ROOT/(n+'.pdf'))[k-1].render(scale=1.5).to_pil().convert('RGB');im.thumbnail((880,1150));x=j%2*900;y=j//2*1200
  s.paste(im,(x,y+25));draw.text((x,y),n+' '+str(k),fill='black')
 s.save(ROOT/f'manual-{b}.jpg',quality=90)
