"""Lay out six rendered colorways and link each proof to its editable vector."""
from pathlib import Path
import html
import json
from PIL import Image, ImageDraw, ImageFont

STUDY = Path(__file__).resolve().parent / 'heavy-palette-study'
FONT_DIR = Path('C:/Windows/Fonts')
INK = '#18252B'


def load_variants():
    variants = []
    for index in range(1, 7):
        folder = STUDY / f'P{index}'
        style = json.loads((folder / 'style.json').read_text(encoding='utf8'))
        assert len(style['colors']) >= 3 and (folder / 'Figure3.svg').is_file()
        with Image.open(folder / 'preview.png') as fig:
            assert fig.size == (1200, 1515)
        variants.append((folder, style['title'], style['colors'][:3]))
    return variants


def write_sheet(variants):
    margin, gutter, img_w = 28, 27, 661
    img_h = round(img_w * 1515 / 1200)
    body_y, label_h, row_gap = 98, 53, 26
    width = 2*margin + 2*gutter + 3*img_w
    height = body_y + 2*(label_h + img_h) + row_gap + margin
    sheet = Image.new('RGB', (width, height), 'white')
    draw = ImageDraw.Draw(sheet)
    heading = ImageFont.truetype(str(FONT_DIR/'msyhbd.ttc'), 43)
    label = ImageFont.truetype(str(FONT_DIR/'msyhbd.ttc'), 32)
    code = ImageFont.truetype(str(FONT_DIR/'ariblk.ttf'), 26)
    detail = ImageFont.truetype(str(FONT_DIR/'arialbd.ttf'), 22)
    draw.text((margin, 15), '图三 · 特粗配色对照', font=heading, fill=INK)
    draw.text((width-margin, 49), 'Arial Black  /  10.8 px', font=detail, fill='#59646B', anchor='rs')
    draw.line((margin, 79, width-margin, 79), fill=INK, width=2)
    for i, (folder, title, colors) in enumerate(variants):
        x = margin + (i % 3)*(img_w+gutter)
        y = body_y + (i // 3)*(label_h+img_h+row_gap)
        draw.text((x+4, y+4), folder.name, font=code, fill=INK)
        draw.text((x+65, y-2), title, font=label, fill=INK)
        for j, color in enumerate(colors):
            sx = x+img_w-110+j*34
            draw.rounded_rectangle((sx,y+11,sx+30,y+27),radius=2,fill=color)
        with Image.open(folder / 'preview.png') as fig:
            proof = fig.convert('RGB').resize((img_w,img_h), Image.Resampling.LANCZOS)
            sheet.paste(proof,(x,y+label_h))
        draw.rectangle((x-1,y+label_h-1,x+img_w,y+label_h+img_h),outline='#D4DADD')
    sheet.save(STUDY/'contact.png', optimize=True)


def write_page(variants):
    cards = []
    for folder, title, colors in variants:
        label = html.escape(title)
        swatches = ''.join(f'<i style="background:{html.escape(color, quote=True)}"></i>' for color in colors)
        cards.append(f'<article><h2><b>{folder.name}</b>{label}<span>{swatches}</span></h2>'
            f'<a href="{folder.name}/Figure3.svg" aria-label="查看{label}矢量大图">'
            f'<img width="1200" height="1515" alt="{label}" src="{folder.name}/preview.png"></a></article>')
    doc = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>图三 · 特粗配色对照</title>
<style>*{box-sizing:border-box}body{margin:0;padding:24px 2.4vw;background:white;color:#18252b;font-family:"Microsoft YaHei",Arial,sans-serif}
header{display:flex;align-items:baseline;justify-content:space-between;border-bottom:2px solid #18252b;gap:10px}
h1{font-size:clamp(24px,2.2vw,40px);margin:0 0 12px}header p{margin:0 0 12px;color:#59646b}
main{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:22px 1.6vw;margin-top:15px}
h2{display:flex;align-items:center;gap:10px;margin:0 0 8px;font-size:clamp(17px,1.65vw,29px)}h2 b{font-family:"Arial Black",Arial,sans-serif;font-size:.82em}
h2 span{display:flex;gap:3px;margin-left:auto}i{display:inline-block;width:clamp(13px,1.4vw,28px);height:11px;border-radius:1px}
a{display:block;cursor:zoom-in;border:1px solid #d4dadd}img{display:block;width:100%;height:auto}a:focus-visible{outline:3px solid #3f667c}
@media(max-width:900px){main{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:550px){header{display:block}main{grid-template-columns:minmax(0,1fr)}}
</style></head><body><header><h1>图三 · 特粗配色对照</h1><p>点开任一图稿查看矢量大图</p></header><main>'''
    (STUDY/'index.html').write_text(doc + ''.join(cards) + '</main></body></html>', encoding='utf8')


if __name__ == '__main__':
    variants = load_variants()
    write_sheet(variants)
    write_page(variants)
