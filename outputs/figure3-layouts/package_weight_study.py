from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).resolve().parent / 'weight-study'
scale_width = round(7.2 * 96)
height = round(1515 * scale_width / 1200)
margin = 25
width = 2 * scale_width + 3 * margin
sheet = Image.new('RGB', (width, height + 92), '#F4F4F2')
draw = ImageDraw.Draw(sheet)
chinese = ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc', 29)
latin = ImageFont.truetype('C:/Windows/Fonts/arial.ttf', 19)
for col, (folder, label, note) in enumerate([
    ('bold', '加粗', 'Segoe UI Black   /   8.4 px'),
    ('heavy', '特粗', 'Arial Black   /   10.8 px'),
]):
    x = margin + (scale_width + margin) * col
    draw.text((x, 11), label, font=chinese, fill='#172831')
    draw.text((x+78, 21), note, font=latin, fill='#404E54')
    with Image.open(root / folder / 'preview.png') as full:
        assert full.size == (1200,1515)
        sheet.paste(full.convert('RGB').resize((scale_width,height), Image.Resampling.LANCZOS), (x, 66))
sheet.save(root/'对照.png')
with ZipFile(root/'图三-两档加粗-可编辑.zip', 'w', ZIP_DEFLATED) as archive:
    archive.write(root/'对照.png', '对照.png')
    for folder in ('bold','heavy'):
        for name in ('Figure3.drawio','Figure3.svg','Figure3.pdf','preview.png'):
            archive.write(root/folder/name, folder+'/'+name)
with ZipFile(root/'图三-两档加粗-可编辑.zip') as archive:
    assert archive.testzip() is None
