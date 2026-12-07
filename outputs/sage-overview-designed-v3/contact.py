from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
from design import TITLES
R=Path(__file__).resolve().parent
for part in range(2):
    im=Image.new('RGB',(1640,1580),'#e9edf1');d=ImageDraw.Draw(im)
    font=ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf',26)
    for j,i in enumerate(range(part*5+1,part*5+6)):
        x=20+(j%2)*810;y=20+(j//2)*520
        p=Image.open(R/f'previews/{i:02d}-SAGE.png').convert('RGB');p.thumbnail((790,445))
        d.rounded_rectangle((x,y,x+790,y+500),10,fill='white')
        d.text((x+15,y+7),f'{i:02d}  {TITLES[i-1]}',fill='#233444',font=font)
        im.paste(p,(x,y+49))
    im.save(R/f'Compare-{part+1}.png')
