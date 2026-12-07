from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from pypdf import PdfReader,PdfWriter
import json,zipfile,xml.etree.ElementTree as ET,html

ROOT=Path(__file__).resolve().parent
folders=sorted(p for p in (ROOT/'variants').iterdir() if p.is_dir() and (p/'layout.json').exists())
font=ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc',30)
small=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',22)
descs={
'01':'线性双泳道，阅读顺序最直接',
'02':'中心任务环，右侧展开工作流进化',
'03':'内外双循环，强调两个时间尺度',
'04':'具体案例三联图，直观看见语义换路',
'05':'从任务循环放大路线修订机制',
'06':'旧路线停滞后转向新信息路径'}
canvas=Image.new('RGB',(2240,2700),'#E9EDF2');d=ImageDraw.Draw(canvas)
d.text((40,22),'图三 B+C · 六种排版对照',fill='#203344',font=font)
combined=ET.Element('mxfile',host='app.diagrams.net',type='device')
pdf=PdfWriter();entries=[]
for i,p in enumerate(folders):
    meta=json.loads((p/'layout.json').read_text(encoding='utf-8'));slug=meta['slug'];n=slug[:2]
    if not meta['label'].startswith(n):meta['label']=n+' '+meta['label']
    x=30+(i%2)*1110;y=90+(i//2)*865
    d.rounded_rectangle((x,y,x+1080,y+835),radius=18,fill='white')
    d.text((x+22,y+15),meta['label'],fill='#203344',font=font)
    d.text((x+22,y+61),descs[n],fill='#60717C',font=small)
    im=Image.open(p/'preview.png').convert('RGB');im.thumbnail((1030,725))
    canvas.paste(im,(x+25+(1030-im.width)//2,y+102+(725-im.height)//2))
    page=ET.parse(p/'Figure3.drawio').getroot().find('diagram')
    page.set('id',slug);page.set('name',meta['label']);combined.append(page)
    src=PdfReader(p/'Figure3.pdf');assert len(src.pages)==1;pdf.add_page(src.pages[0])
    assert json.loads((p/'text-fit.json').read_text())==[]
    report=json.loads((p/'verification.json').read_text(encoding='utf-8'));assert report['image_cells']==0 and not report['outside']
    report['visual_review']='Agent inspected all six rendered layouts; text fit, arrow semantics, masks and the native mxGraph exports checked. Review drafts, not venue approval.'
    (p/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    entries.append(meta)
canvas.save(ROOT/'六版排版对照.png')
ET.indent(combined);ET.ElementTree(combined).write(ROOT/'图三-六种排版.drawio',encoding='utf-8',xml_declaration=True)
with (ROOT/'图三-六种排版.pdf').open('wb') as out:pdf.write(out)
cards=[]
for m in entries:
    slug=m['slug'];cards.append(f'<section id="v{slug[:2]}"><h2>{html.escape(m["label"])}</h2><p>{descs[slug[:2]]} · <a href="variants/{slug}/Figure3.drawio">Draw.io</a> · <a href="variants/{slug}/Figure3.svg">SVG</a> · <a href="variants/{slug}/Figure3.pdf">PDF</a></p><a href="variants/{slug}/preview.png"><img src="variants/{slug}/preview.png"></a></section>')
(ROOT/'查看六种排版.html').write_text('<!DOCTYPE html><meta charset="utf-8"><title>图三六种排版</title><style>body{font:18px system-ui;margin:0;background:#edf1f5;color:#243643}header{padding:28px 5vw;background:white;position:sticky;top:0;border-bottom:1px solid #ddd}nav a{margin-right:20px;color:#506d8b}section{margin:35px auto;padding:25px;max-width:1500px;background:white;border-radius:16px}img{width:100%;height:auto}h1,h2{margin:6px 0}p{color:#617583}</style><header><h1>图三 B+C · 六种排版</h1><nav>'+''.join(f'<a href="#v{m["slug"][:2]}">{m["label"]}</a>' for m in entries)+'</nav></header>'+''.join(cards),encoding='utf-8')
(ROOT/'使用说明.txt').write_text('图三六种排版\n\n先看“六版排版对照.png”快速比较构图，或打开“查看六种排版.html”逐版放大。\n“图三-六种排版.drawio”有六个页面；每一版的文字、节点、界面和线条可独立编辑。组合对象可进入组合或取消组合。各版SVG同样保留真实文本。\n\n01 横向双泳道：上下两条流程，阅读顺序直接。\n02 中心任务环：突出任务内的反复观察与路线修订。\n03 内外双循环：强调任务内探索和任务间进化的两个时间尺度。\n04 案例故事板：用同名顾客、行内编辑和评论详情三个场景讲清换路。\n05 机制放大：任务循环旁局部展开假设、证据与修订。\n06 路线分支：沿原路线观察到停滞，再转向新的取证路径。\n\n每版均包含B语义探索和C工作流自进化，无A对比。界面与角色拓扑为机制示意。当前任务内Graph版本固定，任务内经验随任务重置，模型权重固定；训练轨迹生成候选，父图/候选在同一冻结输入做零GUI局部检查，选择的工作流用于后续任务。\n来源口径沿用 ../figure3-semantic-evolution/design-notes.txt，原版本文件保留不变。\n\n已实际使用Chrome和mxGraph渲染，并完成逐版视觉核对。可编辑组合内的部分外圈连线使用固定转折点，调整大布局时需相应移动折点。\n',encoding='utf-8')
(ROOT/'manifest.json').write_text(json.dumps(entries,ensure_ascii=False,indent=2),encoding='utf-8')
with zipfile.ZipFile(ROOT/'图三-六种可编辑排版.zip','w',zipfile.ZIP_DEFLATED) as z:
    for n in ['图三-六种排版.drawio','图三-六种排版.pdf','六版排版对照.png','查看六种排版.html','使用说明.txt','manifest.json','common.py','engine_base.py','build_linear.py','build_orbit.py','build_story.py','render_all.cjs','package_all.py']:
        if (ROOT/n).exists():z.write(ROOT/n,n)
    for p in folders:
        for n in ['Figure3.drawio','Figure3.svg','Figure3.pdf','preview.png','layout.json','verification.json']:
            z.write(p/n,(p/n).relative_to(ROOT))
print(json.dumps({'variants':len(folders),'pages':len(pdf.pages),'zip_bytes':(ROOT/'图三-六种可编辑排版.zip').stat().st_size}))
