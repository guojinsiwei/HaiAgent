from pathlib import Path
import io
import pymupdf as fitz
from PIL import Image, ImageOps, ImageFilter
root=Path(r'C:/Users/54177/Documents/ChatGPT/mcts')
src=fitz.open(r'C:/Users/54177/Desktop/扫描全能王 2026-12-03 20.08.pdf')
out=fitz.open()
for i,p in enumerate(src):
    pix=p.get_pixmap(matrix=fitz.Matrix(3.6,3.6))
    im=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
    if i in (3,4,6): im=im.rotate(90,expand=True)
    gray=im.convert('L')
    mask=gray.point(lambda v:255 if v<170 else 0)
    box=mask.getbbox()
    if box:
        l,t,r,b=box
        im=im.crop((max(0,l-28),max(0,t-28),min(im.width,r+28),min(im.height,b+28)))
    im=ImageOps.autocontrast(im,cutoff=0.15).filter(ImageFilter.UnsharpMask(radius=1,percent=65,threshold=4))
    buf=io.BytesIO(); im.save(buf,format='JPEG',quality=94,subsampling=0)
    dest=out.new_page(width=595.276,height=841.89)
    w=min(539,im.width*760/im.height); h=w*im.height/im.width
    dest.insert_image(fitz.Rect((595.276-w)/2,27,(595.276+w)/2,27+h),stream=buf.getvalue())
    dest.insert_text((270,823),f'{i+1} / 8',fontsize=9,color=(.4,.4,.4))
    out.set_toc([])
p=out.new_page(width=595.276,height=841.89)
def txt(x,y,s,size=11):p.insert_text((x,y),s,fontname='china-s',fontsize=size,color=(.12,.16,.2))
txt(35,45,'选择题答题表与错题记录',20)
txt(35,70,'单选题 1—16：每题 1 分；多选题 17—33：每题 2 分。',11)
txt(35,91,'用时：________    单选得分：________    多选得分：________',11)
for row in range(12):
    y=112+row*27
    for col in range(3):
        x=35+col*175
        n=col*11+row
        if row==0:
            p.draw_rect(fitz.Rect(x,y,x+175,y+27),color=(.65,.68,.7),fill=(.93,.95,.96))
            txt(x+10,y+18,'题号     作答',10)
        elif n<=33:
            p.draw_rect(fitz.Rect(x,y,x+175,y+27),color=(.7,.73,.76),width=.5)
            p.insert_text((x+10,y+18),f'{n:02d}',fontsize=10,color=(.12,.16,.2))
            p.draw_line((x+65,y+21),(x+155,y+21),color=(.65,.68,.7),width=.5)
txt(35,470,'错题记录',15)
for y in (495,550,605,660):
    txt(35,y,'题号：______    错因 / 知识点：')
    p.draw_line((35,y+30),(560,y+30),color=(.75,.78,.8),width=.5)
txt(35,739,'扫描缺页提示',12)
txt(35,760,'原扫描末页仅含第 34 题引导语，后续材料与设问缺失。',10)
txt(35,779,'选择题保留原扫描内容；疑似原稿错字未作改写。',10)
p.insert_text((270,823),'8 / 8',fontsize=9,color=(.4,.4,.4))
output=root/'output/pdf/考研政治冲刺卷4_清晰作答版.pdf'
out.set_metadata({'title':'考研政治冲刺卷（四）· 清晰作答版','subject':'扫描转正、统一A4、增强对比度，附选择题答题表'})
out.save(output,garbage=4,deflate=True)
out.close()
check=fitz.open(output)
thumbs=[]
for i,p in enumerate(check):
    pix=p.get_pixmap(matrix=fitz.Matrix(.75,.75))
    im=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
    thumbs.append(im)
    if i==7:p.get_pixmap(matrix=fitz.Matrix(1.5,1.5)).save(root/'tmp/pdfs/answer-check.png')
sheet=Image.new('RGB',(460*4,650*2),'#bbbbbb')
for i,im in enumerate(thumbs):sheet.paste(im,((i%4)*460,(i//4)*650))
sheet.save(root/'tmp/pdfs/final-check.png')
print(output,output.stat().st_size,'bytes;',len(check),'pages')
