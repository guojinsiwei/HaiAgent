from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from pypdf import PdfReader,PdfWriter
import json,zipfile,xml.etree.ElementTree as ET,html

ROOT=Path(__file__).resolve().parent
manifest=json.loads((ROOT/'manifest.json').read_text(encoding='utf-8'))
font=ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc',26)
small=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',20)
def contact(entries,name,cols,cw,ch):
    rows=(len(entries)+cols-1)//cols
    out=Image.new('RGB',(cols*cw+40,rows*ch+100),'#E9EDF2');d=ImageDraw.Draw(out)
    d.text((25,18),'图三 02 · 配色比较（字体与排版保持一致）',font=font,fill='#243747')
    for i,m in enumerate(entries):
        x=20+(i%cols)*cw;y=80+(i//cols)*ch
        d.rounded_rectangle((x,y,x+cw-18,y+ch-20),radius=14,fill='white')
        d.text((x+16,y+9),m['label'],font=font,fill='#243747')
        for j,k in enumerate(['taskAccent','evolutionAccent','revisedAccent','experienceAccent']):
            d.rounded_rectangle((x+16+j*49,y+48,x+56+j*49,y+61),radius=4,fill=m['palette'][k])
        im=Image.open(ROOT/'variants'/m['slug']/'preview.png').convert('RGB');im.thumbnail((cw-42,ch-98))
        out.paste(im,(x+12+(cw-42-im.width)//2,y+72+(ch-98-im.height)//2))
    out.save(ROOT/name)

contact(manifest,'24组配色总览.png',4,560,498)
for j in range(4):contact(manifest[j*6:(j+1)*6],f'配色对照-{j+1:02d}.png',2,1110,905)
mx=ET.Element('mxfile',host='app.diagrams.net',type='device');pdf=PdfWriter()
summary=[]
for i,m in enumerate(manifest):
    p=ROOT/'variants'/m['slug']
    page=ET.parse(p/'Figure3.drawio').getroot().find('diagram');mx.append(page)
    reader=PdfReader(p/'Figure3.pdf');assert len(reader.pages)==1
    pdf.add_page(reader.pages[0]);pdf.add_outline_item(m['label'],i)
    v=json.loads((p/'verification.json').read_text(encoding='utf-8'))
    assert not v['overflow'] and v['image_cells']==0 and v['font_unchanged']
    assert m['layout_unchanged'] and m['content_unchanged'] and not m['font_adjustments']
    summary.append({'label':m['label'],'text_count':v['text_count'],'layout_unchanged':True,'font_unchanged':True,'overflow':0})
ET.indent(mx);ET.ElementTree(mx).write(ROOT/'图三02-24组配色.drawio',encoding='utf-8',xml_declaration=True)
with (ROOT/'图三02-24组配色.pdf').open('wb') as f:pdf.write(f)
(ROOT/'核验记录.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
items=[{'id':m['slug'],'label':m['label'],'colors':[m['palette'][k] for k in ['taskAccent','evolutionAccent','revisedAccent','experienceAccent']]} for m in manifest]
page='''<!DOCTYPE html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>图三02配色选择</title><style>
*{box-sizing:border-box}body{margin:0;background:#edf0f4;color:#263746;font:16px system-ui}header{padding:18px 26px;background:white;border-bottom:1px solid #d8dfe5}h1{font-size:24px;margin:0 0 7px}header p{margin:0;color:#647382}.layout{display:grid;grid-template-columns:270px 1fr;height:calc(100vh - 100px)}nav{padding:14px;overflow:auto}button{display:block;text-align:left;width:100%;border:1px solid #d7dfe7;background:white;border-radius:9px;padding:10px 12px;margin-bottom:8px;cursor:pointer;color:#253a49;font-size:16px}button.active{border:2px solid #355f80;background:#f6fafc}button .swatches{display:flex;gap:7px;margin-top:8px}i{display:block;width:40px;height:10px;border-radius:4px}main{padding:18px;overflow:auto}.toolbar{display:flex;align-items:center;justify-content:space-between;gap:15px;margin-bottom:14px}.toolbar h2{margin:0;font-size:21px}.toolbar a{color:#3a627e;margin-left:16px}#preview{display:block;width:100%;height:auto;background:white;border-radius:10px}.help{color:#677887;margin:12px 0}@media(max-width:800px){.layout{grid-template-columns:1fr;height:auto}nav{display:grid;grid-template-columns:1fr 1fr;gap:8px;max-height:270px}.toolbar{display:block}.toolbar a{margin:0 16px 0 0}}
</style><header><h1>图三 02 · 24 组配色</h1><p>本轮只比较颜色。字体、内容、节点位置与连接结构沿用已选的 02。</p></header><div class="layout"><nav id="list"></nav><main><div class="toolbar"><h2 id="label"></h2><div><a id="drawio">Draw.io</a><a id="svg">SVG</a><a id="pdf">PDF</a></div></div><img id="preview" alt="所选配色"><p class="help">点击左侧方案切换预览；可用键盘左右方向键浏览。</p></main></div><script>
const items=__DATA__;let index=0;const list=document.querySelector('#list');
items.forEach((m,i)=>{const b=document.createElement('button');b.textContent=m.label;const sw=document.createElement('span');sw.className='swatches';m.colors.forEach(c=>{const dot=document.createElement('i');dot.style.background=c;sw.append(dot)});b.append(sw);b.onclick=()=>select(i);list.append(b)});
function select(i){index=(i+items.length)%items.length;const m=items[index];document.querySelector('#label').textContent=m.label;document.querySelector('#preview').src='variants/'+m.id+'/preview.png';['drawio','svg','pdf'].forEach(k=>document.querySelector('#'+k).href='variants/'+m.id+'/Figure3.'+k);[...list.children].forEach((b,n)=>b.classList.toggle('active',n===index))}document.onkeydown=e=>{if(e.key==='ArrowRight')select(index+1);if(e.key==='ArrowLeft')select(index-1)};select(0);
</script></html>'''.replace('__DATA__',json.dumps(items,ensure_ascii=False))
(ROOT/'配色选择器.html').write_text(page,encoding='utf-8')
(ROOT/'使用说明.txt').write_text('图三02配色选择\n\n本轮提供24组配色，全部沿用已选02的中心任务环+右侧进化栏。字体保持原版Georgia主标题、Arial正文与其他标签；字号、节点坐标、形状大小、连接结构和文字内容保持一致。字体版本留待配色选定后制作。\n\n打开24组配色总览.png快速比较；配色对照-01至04各放大展示6组；打开配色选择器.html可逐个点击浏览。\n图三02-24组配色.drawio含24页，每页对应一种颜色；文字、形状和线条都是可编辑原生对象。PDF有24页和方案名称书签。variants内各编号提供独立Draw.io、SVG、PDF和PNG。\n\n可编辑文件保留原组合；大幅移动时可调整外圈折线的固定转折点。\n所有主题已实际渲染，42个文本对象均无宽度溢出，节点和连线几何与底稿一致。强调色与对应浅底对比度均大于4.8:1。原图二的文件保留，来源hash见source-lock.json。\n',encoding='utf-8')
files=['图三02-24组配色.drawio','图三02-24组配色.pdf','24组配色总览.png','配色选择器.html','使用说明.txt','manifest.json','source-lock.json','核验记录.json','build_styles.py','render_styles.cjs','package_styles.py','extra-palettes.json']+[f'配色对照-{i:02d}.png' for i in range(1,5)]
with zipfile.ZipFile(ROOT/'图三02-24组可编辑配色.zip','w',zipfile.ZIP_DEFLATED) as z:
    for n in files:z.write(ROOT/n,n)
    for m in manifest:
        p=ROOT/'variants'/m['slug']
        for n in ['Figure3.svg','Figure3.drawio','Figure3.pdf','preview.png','style.json','verification.json']:
            z.write(p/n,(p/n).relative_to(ROOT))
print(json.dumps({'palettes':len(manifest),'pdf_pages':len(pdf.pages),'zip_bytes':(ROOT/'图三02-24组可编辑配色.zip').stat().st_size}))
