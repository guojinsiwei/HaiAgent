from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "tmp_render_recent"
OUTPUT = ROOT / "03_总览联系表"
OUTPUT.mkdir(exist_ok=True)

font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 20)
small = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 16)

for page_no in (1, 2, 3):
    paths = sorted(SOURCE.glob(f"*-{page_no:02d}.png"))
    thumb_w, thumb_h = 420, 594
    label_h = 58
    cols = 3
    rows = (len(paths) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * thumb_w, rows * (thumb_h + label_h)), "white")
    draw = ImageDraw.Draw(sheet)

    for index, path in enumerate(paths):
        image = Image.open(path).convert("RGB")
        image.thumbnail((thumb_w - 16, thumb_h - 16))
        col, row = index % cols, index // cols
        x = col * thumb_w + (thumb_w - image.width) // 2
        y = row * (thumb_h + label_h) + (thumb_h - image.height) // 2
        sheet.paste(image, (x, y))
        label = path.stem.rsplit("-", 1)[0]
        draw.text((col * thumb_w + 8, row * (thumb_h + label_h) + thumb_h + 4), label, fill="black", font=small)
        draw.rectangle(
            (col * thumb_w, row * (thumb_h + label_h), (col + 1) * thumb_w - 1, (row + 1) * (thumb_h + label_h) - 1),
            outline="#bbbbbb",
            width=1,
        )

    draw.text((8, 8), f"2025-2026 papers - page {page_no}", fill="#aa0000", font=font)
    sheet.save(OUTPUT / f"2025-2026论文第{page_no}页总览.png", optimize=True)
