from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from PIL import Image,ImageDraw,ImageFont
import xml.etree.ElementTree as E
import hashlib,json,html,io
R=Path(__file__).resolve().parent
doc=Path(r'C:/Users/54177/xwechat_files/wxid_5t3x1tx79fan11_b93f/msg/file/2026-11/论文绘图(2).docx')
z=ZipFile(doc);rels={a.get('Id'):a.get('Target') for a in E.fromstring(z.read('word/_rels/document.xml.rels'))}
ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
emb=[a.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed') for a in E.fromstring(z.read('word/document.xml')).findall('.//a:blip',ns)]
assert len(emb)==30
rows=json.loads((R/'qa.json').read_text(encoding='utf8'))
reasons=['三分区层次明确，适合同时呈现输入、执行和进化。','前向执行与后向更新分离，适合表达两个时间尺度。','中心网络与细节区域结合，适合突出角色图的组织作用。','控制回路嵌套清楚，适合区分题内适应与训练期更新。','时间线阅读顺畅，改为折返故事板呈现完整交互循环。','横向分层表达职责，适合视觉、语义和工作流的系统剖面。','条件反馈路线简洁，改为环形任务过程及侧翼更新。','候选到结果的阶段结构明确，适合训练、验证和冻结测试。','多层信息汇集关系明确，适合证据汇聚至角色工作流。','执行与更新阶段边界清楚，改为两个互相传递信息的轮环。']
(R/'references').mkdir(exist_ok=True)
manifest=[]
for i,r in enumerate(rows):
    n=r['figure'];ref=r['reference'];data=z.read('word/'+rels[emb[ref-1]])
    (R/f'references/template-{ref:02}.png').write_bytes(data)
    assert data==(R.parent/f'sage-ten-figures/references/{ref:02}.png').read_bytes() or Image.open(io.BytesIO(data)).size==Image.open(R.parent/f'sage-ten-figures/references/{ref:02}.png').size
    d=E.parse(R/f'editable/{n:02}-SAGE.drawio');ids=[c.get('id') for c in d.findall('.//mxCell')];assert len(ids)==len(set(ids))
    s=E.parse(R/f'editable/{n:02}-SAGE.svg');assert not s.findall('.//{http://www.w3.org/2000/svg}image');assert len(s.findall('.//{http://www.w3.org/2000/svg}text'))>10
    assert not r['small_text_warnings']
    manifest.append(dict(r,selection_reason=reasons[i],svg_sha256=hashlib.sha256((R/f'editable/{n:02}-SAGE.svg').read_bytes()).hexdigest()))
assert len(E.parse(R/'editable/SAGE-all-10.drawio').findall('diagram'))==10
assert all(not a['collisions'] for a in json.loads((R/'collision-review.json').read_text()))
(R/'manifest.json').write_text(json.dumps({'source_docx':str(doc),'source_sha256':hashlib.sha256(doc.read_bytes()).hexdigest(),'total_templates':len(emb),'method_source':str(R.parent/'sage-method/SAGE中文方法论初稿.docx'),'figures':manifest,'inspection':'Agent visual inspection, plus XML/text-width/orthogonal line collision checks; no editor UI round-trip claim.'},ensure_ascii=False,indent=2),encoding='utf8')
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',24)
for start in [0,5]:
    sheet=Image.new('RGB',(1640,1530),'#e7edf2');dr=ImageDraw.Draw(sheet)
    for j,r in enumerate(rows[start:start+5]):
        x=20+(j%2)*810;y=15+(j//2)*505
        dr.text((x,y),f"{r['figure']:02}  {r['layout']}",font=font,fill='#233444')
        im=Image.open(R/f"previews/{r['figure']:02}-SAGE.png").resize((790,444))
        sheet.paste(im,(x,y+42))
    sheet.save(R/f'Compare-{start//5+1}.png')
caption='SAGE overview. Visual observations support semantic route exploration under a conditional role workflow. GUI feedback and task-local evidence guide subsequent decisions, including critique, recovery, and route revision. Completed training trajectories support workflow proposals and paired local executability checks on the same recorded inputs without GUI execution. The adopted workflow is used for subsequent tasks; the final graph is frozen for testing, while language-model weights remain fixed.'
(R/'Figure-caption.txt').write_text(caption,encoding='utf8')
readme='''SAGE 十种可编辑总览方案

用 diagrams.net / Draw.io 打开 editable/SAGE-all-10.drawio，底部有十个页面。每幅同时提供独立 .drawio 和 .svg。文字、图标、模块与线条均为独立矢量对象；SVG 保留文本，可在 Inkscape、Illustrator 编辑。部分连线使用显式控制点，移动模块后请检查其端点。

index.html 可浏览全部大图与对应参考模板。PNG 仅供预览。图内采用英文，选图与使用说明采用中文。

按信息层次、反馈清晰度、SAGE 适配性及十种方案的互补性，从原文档 30 图中选择 10 图。编号按文档嵌入图顺序，选中 1、3、4、8、10、11、13、17、21、28。参考其视觉组织方式，SAGE 模块以 outputs/sage-method/SAGE中文方法论初稿.docx 为依据；模板中的其他方法机制与文字指令不作为 SAGE 内容依据。

各方案都覆盖完整框架，共享核心方法内容，改变构图拓扑、阅读顺序和信息组织。界面、候选图和路线勾叉为概念示意。连线表达宏观信息流，具体角色调用由活动图条件决定。任务内经验支持探索；训练轨迹用于更新工作流；底层模型权重固定；最终图冻结用于测试。局部可执行检查不代表已证明任务成功率提高。

推荐：01 适合作为细节丰富的论文总览；02 适合突出双时间尺度；08 适合展示训练与测试边界；10 适合简明说明两层适应。

检查：十页 Draw.io XML、唯一对象 ID、SVG 真实文字且无位图嵌入、文字宽度、正交连线与文字遮挡均已核验，渲染预览经助手检查。复杂图的辅助注释字号小于简明图，排入论文时应按实际栏宽复查；当前为十种可编辑构图方案。图形编辑器中的保存往返未测试。

源文件：build_final.py 为本版入口，design.py 提供已有构图与矢量图标，engine.py 同时导出 Draw.io 和 SVG；render.cjs 渲染 PNG。依赖 Pillow 和 sharp，渲染脚本中的 sharp 路径需按机器调整。

模板与方案对应：
'''
for r,why in zip(rows,reasons):readme+=f"\n{r['figure']:02} {r['layout']} ← 原图 {r['reference']:02}：{why}\n"
(R/'使用说明.txt').write_text(readme,encoding='utf8')
parts=['<!doctype html><html lang="zh"><meta charset="utf-8"><title>SAGE 十种总览</title><style>body{font:18px Arial,"Microsoft YaHei";color:#233444;background:#eef2f6;margin:30px auto;max-width:1500px}article{background:white;padding:24px;margin:30px 0;border-radius:18px}img{max-width:100%}a{color:#176b85;margin-right:24px}p{line-height:1.7}summary{cursor:pointer}</style><h1>SAGE 十种可编辑总览</h1><p><a href="editable/SAGE-all-10.drawio">十页 Draw.io 源文件</a><a href="使用说明.txt">使用与选图说明</a></p>']
for r,why in zip(rows,reasons):
    n=r['figure'];ref=r['reference']
    parts.append(f'<article><h2>{n:02} {r["layout"]}</h2><img src="previews/{n:02}-SAGE.png"><p><a href="editable/{n:02}-SAGE.drawio">Draw.io</a><a href="editable/{n:02}-SAGE.svg">SVG</a><a href="previews/{n:02}-SAGE.png">PNG 预览</a></p><details><summary>参考原图 {ref:02} 与选择理由</summary><p>{why}</p><img src="references/template-{ref:02}.png"></details></article>')
parts.append('</html>');(R/'index.html').write_text('\n'.join(parts),encoding='utf8')
with ZipFile(R/'SAGE-10-Editable-Overviews.zip','w',ZIP_DEFLATED) as out:
    for p in R.rglob('*'):
        if p.is_file() and p.suffix not in ['.zip','.pyc'] and p.name!='contact.png':out.write(p,p.relative_to(R))
with ZipFile(R/'SAGE-10-Editable-Overviews.zip') as out:assert out.testzip() is None
print('Verified 10 vector diagrams; packaged editable sources, previews, references and selection notes.')
