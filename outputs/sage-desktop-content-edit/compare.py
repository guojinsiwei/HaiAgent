from pathlib import Path
from collections import Counter
from xml.etree import ElementTree as ET
import hashlib
import json
from PIL import Image, ImageChops
from pypdf import PdfReader


root = Path(__file__).resolve().parent
audit = root / "checks"
audit.mkdir(exist_ok=True)
for label in ("case", "overview"):
    before = root / "originals" / label
    after = root / label
    if not after.is_dir():
        continue
    output = {}
    for source in before.iterdir():
        target = after / source.name
        if not target.exists():
            continue
        if source.suffix in {".svg", ".drawio"}:
            trees = [ET.parse(p).getroot() for p in (source, target)]
            tag_name = "text" if source.suffix == ".svg" else "mxCell"
            out = []
            for tree in trees:
                nodes = tree.findall(".//{*}" + tag_name)
                content = [" ".join(("".join(n.itertext()) if tag_name == "text" else n.get("value", "")).split()) for n in nodes]
                out.append(Counter(c for c in content if c))
            output[source.suffix] = {"removed":list((out[0]-out[1]).elements()),"added":list((out[1]-out[0]).elements())}
            if source.suffix == ".svg":
                imgs = [sorted(hashlib.sha256(str(next((v for k,v in n.attrib.items() if k.endswith("href")), "")).encode()).hexdigest() for n in tree.findall(".//{*}image")) for tree in trees]
                output["same_raster_inserts"] = imgs[0] == imgs[1]
        if source.suffix == ".png":
            orig, new = [Image.open(p).convert("RGB") for p in (source, target)]
            assert orig.size == new.size, (orig.size,new.size)
            mask = ImageChops.difference(orig,new).convert("L").point(lambda x: 255 if x > 16 else 0)
            output["changed_frac"] = round(sum(mask.histogram()[1:])/(new.width*new.height),4)
            output["changed_bbox"] = mask.getbbox()
            boxes = ([(.697,.1,.995,.263),(.193,.582,.695,.939)] if label == "overview" else [(0,.325,1,.924)])
            for index, box in enumerate(boxes):
                crop = new.crop(tuple(int(v * (new.width if i%2==0 else new.height)) for i,v in enumerate(box)))
                crop.thumbnail((1150,875),Image.Resampling.LANCZOS)
                crop.save(audit / f"{label}-{index}.png")
        if source.suffix == ".pdf":
            pdfs = [PdfReader(str(p)) for p in (source,target)]
            assert len(pdfs[0].pages) == len(pdfs[1].pages) == 1
            output["pdf_boxes"] = [list(str(p) for p in x.pages[0].mediabox) for x in pdfs]
            output["pdf_text"] = " ".join(pdfs[1].pages[0].extract_text().split())[:2000]
    print(label, json.dumps(output,ensure_ascii=False,indent=1))
