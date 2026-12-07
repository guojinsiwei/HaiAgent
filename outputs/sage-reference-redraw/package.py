from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from zipfile import ZipFile,ZIP_DEFLATED
import xml.etree.ElementTree as E
import json,hashlib,shutil
from redraw import NAMES

R=Path(__file__).resolve().parent
assert all(not x['warnings'] for x in json.loads((R/'text-qa.json').read_text(encoding='utf8')))
assert all(not x['collisions'] for x in json.loads((R/'collision-review.json').read_text(encoding='utf8')))
assert len(E.parse(R/'editable/SAGE-ten-overviews.drawio').findall('diagram'))==10
manifest=[]
for n in range(1,11):
    dr=E.parse(R/f'editable/{n:02}-SAGE.drawio');ids=[c.get('id') for c in dr.findall('.//mxCell')];assert len(ids)==len(set(ids))
    sv=E.parse(R/f'editable/{n:02}-SAGE.svg');assert not sv.findall('.//{http://www.w3.org/2000/svg}image')
    assert len(sv.findall('.//{http://www.w3.org/2000/svg}text'))>=30
    objects=json.loads((R/f'geometry/{n:02}-SAGE.json').read_text(encoding='utf8'))
    assert all(a['w']>0 and a['h']>0 for a in objects if a['kind']!='line')
    manifest.append({'figure':n,'layout':NAMES[n-1],'native_objects':len(ids)-2,'sha256':hashlib.sha256((R/f'editable/{n:02}-SAGE.drawio').read_bytes()).hexdigest()})
    Image.open(R/f'previews/{n:02}-SAGE.png').resize((1800,1050)).save(R/f'review/{n:02}.png')
ref=Path(r'C:/Users/54177/AppData/Local/Temp/codex-clipboard-15e19093-b642-425f-b119-1a7490bf06b9.png')
shutil.copy2(ref,R/'design-reference.png')
readme='''SAGE 总览图 按用户参考标准重绘

本版替代上一版的简化构图。01 按用户最新提供的三联总览标准重绘；其余九幅沿用完整的方法内容，分别组织为双泳道、中心工作流、四象限、闭环时间轴、三层架构、主线透视、证据汇聚、嵌套系统和训练测试布局。

editable/SAGE-ten-overviews.drawio 含十个页面，使用 Draw.io / diagrams.net 打开。各图另有独立 .drawio 和 .svg，文字、矢量图形及连线均可修改。部分连线有固定折点，移动模块后需检查端点。预览为 4800×2800 PNG，review 为便于屏幕浏览的缩图。index.html 可浏览全部图并打开编辑文件。

内容依据 outputs/sage-method/SAGE中文方法论初稿.docx：视觉语义转换、路线假设及进展条件、任务内条件经验、Critic 补证与恢复、完成训练轨迹、父图候选图配对零 GUI 检查、后续任务版本绑定与冻结测试。没有引入跨任务任务经验检索库，没有宣称局部可执行检查已证明成功率收益。图中的角色连接为概念示意，实际调用取决于图版本和条件。

视觉标准以此次用户提供的 design-reference.png 为准；原文档选择的 1、3、4、8、10、11、13、17、21、28 号模板作为布局参考，最新参考图优先。标题使用 SAGE，保留当前论文方法名称。

本轮完成：十张实际渲染图检查、文字宽高检查、正交连线穿字检查、Draw.io XML 与对象 ID 检查、SVG 无位图嵌入检查及压缩包完整性检查。以上为助手检查。未声称已在图形编辑器中完成保存往返测试。当前是十种可编辑设计方案，论文排版时还需根据最终栏宽调整字号与裁剪。

源文件 redraw.py、engine.py、design.py；redraw.py 为本版生成入口。Python 依赖 Pillow；render.cjs 用 sharp 渲染 SVG，其依赖路径按本机配置。不要运行 design.py 覆盖本版输出。
'''
(R/'使用说明.txt').write_text(readme,encoding='utf8')
(R/'manifest.json').write_text(json.dumps({'reference_sha256':hashlib.sha256(ref.read_bytes()).hexdigest(),'figures':manifest,'inspection':'Agent inspected all ten rendered previews; no claim of human signoff or editor roundtrip.'},ensure_ascii=False,indent=2),encoding='utf8')
(R/'caption.txt').write_text('Overview of SAGE. A fixed base language model supports conditional roles under an active workflow. Visual evidence is converted into semantic states, which support hypothesis-driven route exploration, progress checks, completion verification, and task-local conditional experience. Completed training trajectories support workflow proposals; parent and candidate workflows are checked on the same recorded screenshot and decision prefix, stopping at the first action request without executing it. An adopted workflow is bound at a subsequent task boundary, and the final workflow is frozen for testing.',encoding='utf8')
parts=['<!doctype html><html lang="zh"><meta charset="utf-8"><title>SAGE 参考标准重绘</title><style>body{max-width:1700px;margin:30px auto;background:#eef1f3;color:#19313f;font:18px Arial,"Microsoft YaHei"}article{background:white;border-radius:12px;padding:25px;margin:30px 0}img{width:100%}a{margin-right:24px;color:#41657d}p{line-height:1.7}</style><h1>SAGE 总览图 · 参考标准重绘</h1><p><a href="editable/SAGE-ten-overviews.drawio">十页 Draw.io</a><a href="使用说明.txt">使用说明</a></p>']
for n,name in enumerate(NAMES,1):parts.append(f'<article><h2>{n:02} {name}</h2><img src="previews/{n:02}-SAGE.png"><p><a href="editable/{n:02}-SAGE.drawio">Draw.io</a><a href="editable/{n:02}-SAGE.svg">SVG</a><a href="previews/{n:02}-SAGE.png">高清 PNG</a></p></article>')
parts.append('</html>');(R/'index.html').write_text('\n'.join(parts),encoding='utf8')
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',24)
for start in [0,5]:
    out=Image.new('RGB',(1840,1790),'#e9edef');draw=ImageDraw.Draw(out)
    for j,n in enumerate(range(start+1,start+6)):
        x=20+j%2*920;y=15+j//2*590
        draw.text((x,y),f'{n:02} {NAMES[n-1]}',font=font,fill='#19313f')
        out.paste(Image.open(R/f'previews/{n:02}-SAGE.png').resize((900,525)),(x,y+42))
    out.save(R/f'Compare-{start//5+1}.png')
with ZipFile(R/'SAGE-reference-redraw-10.zip','w',ZIP_DEFLATED) as z:
    for p in R.rglob('*'):
        if p.is_file() and p.suffix not in ['.zip','.pyc'] and p.name!='contact.png':z.write(p,p.relative_to(R))
with ZipFile(R/'SAGE-reference-redraw-10.zip') as z:assert z.testzip() is None
print('Packaged ten editable diagrams and verified archive.')
