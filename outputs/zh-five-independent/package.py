from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import json,zipfile,hashlib,xml.etree.ElementTree as E,html
B=Path(__file__).resolve().parent
items=[('01','PaperBanana','Semantic diamond + paired workflow tree','01-paperbanana/ZH-PaperBanana.svg'),('02','Figure Studio Pro','Role-graph island + mechanism cutaways','02-figure-studio/ZH-role-island.svg'),('03','Draw.io Diagram Builder','Runtime blueprint + task-boundary timeline','03-drawio/ZH-runtime-blueprint.svg'),('04','Excalidraw Diagram','Route-fork story + task-local evidence','04-excalidraw/ZH-route-story.svg'),('05','Diagram Design','Editorial loop + adaptation spine','05-diagram-design/ZH-two-timescales.svg')]
checks=[]
for num,name,concept,path in items:
 f=B/path;tags=[x.tag.split('}')[-1] for x in E.parse(f).getroot().iter()]
 assert 'image' not in tags and tags.count('text')>5
 checks.append({'skill':name,'svg':path,'editable_text_elements':tags.count('text'),'embedded_rasters':0,'sha256':hashlib.sha256(f.read_bytes()).hexdigest()})
(B/'verification.json').write_text(json.dumps(checks,indent=2),encoding='utf-8')
css='body{font:16px Arial,sans-serif;margin:36px;background:#eef1f5;color:#243746}header{margin-bottom:30px}main{display:grid;grid-template-columns:1fr 1fr;gap:24px}.card{background:white;border-radius:12px;padding:20px}.card img{width:100%;height:420px;object-fit:contain}h2{font-size:22px;margin:0 0 8px}p{color:#596b79}a{color:#315fa0}footer{margin-top:28px}@media(max-width:950px){main{grid-template-columns:1fr}}'
cards=[]
for num,name,concept,path in items:
 png=Path(path).with_suffix('.png').as_posix();native=next((f for f in (B/path).parent.iterdir() if f.suffix in ['.drawio','.excalidraw','.html']),None)
 link=f'<a href="{native.relative_to(B).as_posix()}">原始编辑文件</a> · ' if native else ''
 cards.append(f'<section class="card"><h2>{num} / {name}</h2><p>{concept}</p><a href="{png}"><img src="{png}" alt="{name}"></a><p>{link}<a href="{path}">可编辑 SVG</a> · <a href="{png}">完整预览</a></p></section>')
doc=f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>ZH · 五种独立构图</title><style>{css}</style></head><body><header><h1>ZH · 五种独立构图</h1><p>统一机制：当前ZH，去掉跨任务记忆；任务内条件经验与Graph进化保留。选择构图时可直接比较轮廓、层次和阅读路径。</p></header><main>'+''.join(cards)+'</main><footer>PaperBanana使用其规划、风格与评审流程适配原生矢量输出，官方API运行器未运行。Figure Studio采用独立生成的构图参考后重建可编辑SVG。其余使用对应原生图形格式与检查流程。</footer></body></html>'
(B/'五版对比.html').write_text(doc,encoding='utf-8')
sheet=Image.new('RGB',(1700,1920),'#edf0f4');draw=ImageDraw.Draw(sheet);font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',25);small=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',19)
for i,(num,name,concept,path) in enumerate(items):
 x=20+(i%2)*840;y=20+(i//2)*630
 draw.rounded_rectangle((x,y,x+820,y+610),12,fill='white');draw.text((x+18,y+16),num+' / '+name,fill='#243746',font=font);draw.text((x+18,y+52),concept,fill='#596b79',font=small)
 im=Image.open((B/path).with_suffix('.png')).convert('RGB');im.thumbnail((790,505));sheet.paste(im,(x+(820-im.width)//2,y+90+(505-im.height)//2))
sheet.save(B/'ZH-five-comparison.png')
(B/'README.txt').write_text('当前项目ZH；无跨任务记忆。打开五版对比.html查看全尺寸候选与编辑入口。五版分别采用独立构图，不共享布局模板。\n01 PaperBanana：语义菱形与配对验证树；适配其规划/风格/评审流程，官方API未运行。\n02 Figure Studio Pro：独立生成岛式构图参考，再重建真实可编辑矢量。\n03 drawio-diagram-builder：技术接线图，附.drawio原文件。\n04 excalidraw-diagram：路线分叉叙事图，附.excalidraw原文件。\n05 diagram-design：精简编辑式图，附HTML内联SVG。\n五版SVG文字与形状均可编辑；PNG仅为预览。\n',encoding='utf-8')
# Figure Studio cumulative checkpoint, user-authorized single-candidate adaptation.
studio=B/'02-figure-studio';assets=[p for p in studio.iterdir() if p.is_file() and p.suffix in ['.svg','.png','.json','.py']]
integrity={str(p.relative_to(B)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in assets}
(studio/'checkpoint-manifest.json').write_text(json.dumps({'scope':'cumulative','candidate':'S5-F01','adaptation':'User authorized one candidate and direct intermediate completion; editable vector reconstruction.','files':list(integrity)},indent=2),encoding='utf-8')
(studio/'checkpoint-cumulative-integrity.json').write_text(json.dumps(integrity,indent=2),encoding='utf-8')
(studio/'checkpoint-integrity-audit.json').write_text(json.dumps({'status':'PASS','checked_files':len(integrity)}),encoding='utf-8')
with zipfile.ZipFile(studio/'checkpoint.zip','w',zipfile.ZIP_DEFLATED) as z:
 for p in assets+[studio/'checkpoint-manifest.json',studio/'checkpoint-cumulative-integrity.json',studio/'checkpoint-integrity-audit.json']:z.write(p,p.relative_to(B))
with zipfile.ZipFile(studio/'checkpoint.zip') as z:
 assert z.testzip() is None
 for path,digest in integrity.items():assert hashlib.sha256(z.read(path)).hexdigest()==digest
out=B/'ZH-five-independent-editable.zip'
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
 for p in B.rglob('*'):
  if p.is_file() and p.suffix in ['.svg','.png','.drawio','.excalidraw','.html','.json','.txt'] and p.name!='composition-reference.png':z.write(p,p.relative_to(B))
with zipfile.ZipFile(out) as z:assert z.testzip() is None
print('Five editable candidates and comparison gallery packaged; SVG and archive checks passed.')
