from pathlib import Path
import json,zipfile,hashlib,xml.etree.ElementTree as ET
from PIL import Image,ImageOps,ImageDraw
B=Path(__file__).resolve().parent
skills=[
 ('PaperBanana','paperbanana/runtime/skill/SKILL.md','01-paperbanana/YZ-PaperBanana-editable.svg','Skill planning/style/critique adapted to built-in image generation; official API runtime not configured. Final vector reconstructed with editable shapes and text.'),
 ('paper-framework-figure-studio-pro','paper-framework-figure-studio-pro/SKILL.md','02-figure-studio/YZ-Figure-Studio-editable.svg','Single-candidate direct workflow authorized by user; source-faithful layout, generated reference, editable vector reconstruction, and visual revision. Multi-candidate human checkpoints waived.'),
 ('drawio-diagram-builder','drawio-diagram-builder/SKILL.md','03-drawio/YZ-Drawio.svg','Native mxGraph XML, static preflight, local mxGraph export, and rendered inspection.'),
 ('excalidraw-diagram','excalidraw-diagram/SKILL.md','04-excalidraw/YZ-Excalidraw.svg','Manually authored element coordinates; official Excalidraw normalization and SVG export; local browser rendering.'),
 ('diagram-design','diagram-design/SKILL.md','05-diagram-design/YZ-Diagram-Design.svg','User-approved default style; editable HTML/inline SVG source; bundled exporter and geometry/self checks.')]
records=[]
for name,skill,path,flow in skills:
 f=B/path;root=ET.parse(f).getroot();tags=[el.tag.rsplit('}',1)[-1] for el in root.iter()]
 assert 'image' not in tags and tags.count('text')>5,(path,'not an editable vector')
 records.append({'skill':name,'skill_path':'C:/Users/54177/.codex/skills/'+skill,'svg':path,'workflow':flow,'text_elements':tags.count('text'),'embedded_raster':False,'sha256':hashlib.sha256(f.read_bytes()).hexdigest()})
(B/'SKILL-INVOCATIONS.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
qa={'status':'complete','visual_inspection':'All five SVG exports rendered in local Chrome and reviewed.','drawio_cycles':[{'cycle':1,'finding':'Empty native SVG export; codec constructors were not registered on window.','fix':'Register mxGraph factory exports before native mxCodec decoding.'},{'cycle':2,'finding':'Task-local schema line exceeded its box and one-action label crowded revise label.','fix':'Wrap schema across four lines and move action label; clarify configurable role graph.'},{'cycle':3,'finding':'Final native render reviewed after fixes.','result':'Legible modules and native text; no raster embedding.'}],'drawio_static':'strict XML validation passed; visual preflight 0 FAIL, 2 WARN. Warnings are large unlabelled region boundaries; separate heading text labels those regions.','other_fixes':['Shortened state/role annotations to fit inside PaperBanana panel.','Moved feedback and trace routes away from Figure Studio headings.','Expanded Figure Studio verification panel to contain both detail lines.'],'diagram_design':'self_check OK; verify_geometry 0 findings','scope':'No cross-task memory store/retrieval; retain task-local lessons and trace-driven graph evolution.','honesty':'PaperBanana runtime backend substitution is documented; this does not claim its official end-to-end runtime ran.'}
(B/'QA.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf-8')
readme='''YZ 五版可编辑框架图

五份 SVG 均由独立文字、路径与形状组成，没有嵌入 PNG。可用 Inkscape、Illustrator 等矢量编辑器修改；支持 SVG 转形状的 PowerPoint 版本也可操作。
Draw.io 版请打开 YZ-Drawio.drawio，编辑模块和连线最方便。
Excalidraw 版请把 YZ-Excalidraw.excalidraw 拖入 Excalidraw。
Diagram Design 版另附 HTML（内联 SVG）源码。
PNG 仅供预览。所有版本去掉跨任务经验库，保留任务内经验和工作流进化。

Skill 名称及执行方式见 SKILL-INVOCATIONS.json。PaperBanana 官方运行器缺少模型 API 配置，本轮采用其规划、风格与检查方法配合内置图像生成，随后重建为可编辑矢量；未声称运行官方全链路。Figure Studio 按用户授权压缩为一个候选，自动完成中间选择。
'''
(B/'使用说明.txt').write_text(readme,encoding='utf-8')
# Compact overview only; editable originals remain the deliverables.
sheet=Image.new('RGB',(1600,1820),'#e8ebef');d=ImageDraw.Draw(sheet)
for i,(name,_,p,_) in enumerate(skills):
 im=Image.open((B/p).with_suffix('.png')).convert('RGB');im.thumbnail((760,530))
 x=20+(i%2)*800;y=30+(i//2)*600
 d.text((x,y),name,fill='#243746');sheet.paste(im,(x,y+30))
sheet.save(B/'五版预览.png')
selected=[]
for folder in ['01-paperbanana','02-figure-studio','03-drawio','04-excalidraw','05-diagram-design']:
 for f in (B/folder).iterdir():
  if f.suffix in ['.svg','.drawio','.excalidraw','.html','.png'] and f.name!='generated-reference.png':selected.append(f)
selected += [B/'使用说明.txt',B/'SKILL-INVOCATIONS.json',B/'QA.json',B/'五版预览.png']
out=B/'YZ-五版可编辑框架图.zip'
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
 for f in selected:z.write(f,f.relative_to(B))
with zipfile.ZipFile(out) as z:assert z.testzip() is None
# Cumulative single-candidate checkpoint, retaining reference, prompt and state.
checkpoint=B/'02-figure-studio/checkpoint'
checkpoint.mkdir(exist_ok=True)
state={'candidate':'F01','adaptation':'user-authorized single-candidate direct execution','inputs':['inputs/METHOD.txt','inputs/FIGURE-CONTRACT.json'],'prompt':'02-figure-studio/prompt.txt','reference':'02-figure-studio/generated-reference.png','vector':'02-figure-studio/YZ-Figure-Studio-editable.svg','qa':'QA.json','status':'editable-delivery-complete'}
(checkpoint/'state.json').write_text(json.dumps(state,indent=2),encoding='utf-8')
assets=[B/'inputs/METHOD.txt',B/'inputs/FIGURE-CONTRACT.json',B/'02-figure-studio/prompt.txt',B/'02-figure-studio/generated-reference.png',B/'02-figure-studio/YZ-Figure-Studio-editable.svg',B/'02-figure-studio/YZ-Figure-Studio-editable.png',B/'QA.json',checkpoint/'state.json']
manifest={str(f.relative_to(B)).replace('\\','/'):hashlib.sha256(f.read_bytes()).hexdigest() for f in assets}
(checkpoint/'integrity.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
with zipfile.ZipFile(checkpoint/'F01-cumulative.zip','w',zipfile.ZIP_DEFLATED) as z:
 for f in assets+[checkpoint/'integrity.json']:z.write(f,f.relative_to(B))
with zipfile.ZipFile(checkpoint/'F01-cumulative.zip') as z:
 assert z.testzip() is None
 for name,digest in manifest.items():assert hashlib.sha256(z.read(name)).hexdigest()==digest
print(json.dumps({'zip':str(out),'size':out.stat().st_size,'svg_count':len(records),'all_vector':True,'checkpoint_hashes_verified':True},ensure_ascii=False))
