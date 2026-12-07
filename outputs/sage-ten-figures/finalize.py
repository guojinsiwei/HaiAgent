from pathlib import Path
import json,hashlib,html,zipfile
import xml.etree.ElementTree as ET
from PIL import Image,ImageDraw,ImageFont
R=Path(__file__).resolve().parent
rows=[
(1,1,'三栏总览','观察与语义转换、路线探索、工作流进化并列，适合作为论文主框架图。','借鉴三分区结构，保留浅色大背景；中间以并列路线假设表达探索。'),
(2,3,'执行与学习双向循环','上方展开任务内执行，下方反向展示工作流更新，用两种时间尺度组织全文。','借鉴前向执行与反向更新的相向布局，采用无标题色块的大留白画布。'),
(3,4,'角色图与四角展开','中央展示角色间的信息流，周围解释视觉依据、路线结构、局部经验和训练更新。','借鉴中心拓扑加四周解释面板，重点展示模块协作和恢复分支。'),
(4,8,'交互闭环与转换器放大','左侧保留任务闭环，右侧放大 Converter 的输入、观测描述和时序组织。','借鉴系统主体加右侧内部展开，采用白底细线结构，突出视觉到语义映射。'),
(5,10,'执行—证据—进化三层','把 GUI 动作、任务内证据和训练期图更新分层，明确局部经验与跨任务图更新的区别。','借鉴水平层带和跨层回路，以虚线边界区分抽象层。'),
(6,11,'四阶段方法图','按 Ground、Explore、Interact、Evolve 分解方法，适合对应方法论四部分。','借鉴四列阶段结构；每列内部使用不同的图形组织，解释输入输出和契约。'),
(7,13,'条件驱动的路线切换','用中心判定及三条分支解释继续当前路线、局部恢复和修正路线假设。','借鉴判断与回流结构，以决策菱形为视觉中心；右侧单列训练期更新。'),
(8,17,'候选工作流演化','重点展开父图、结构或激活规则修改、匹配上下文检查和后续任务试用。','借鉴候选树和验证面板，保留完整角色集，结构仅作示意；不引入 MCTS 或奖励优化。'),
(9,21,'任务交互时间线','沿一次示意交互展示观测、假设、阻碍和路线修正，底部区分训练任务之间的图更新。','借鉴时间主线和事件注释，不画未经测量的性能曲线；强调证据随交互形成。'),
(10,28,'视觉—语义—工作流层级','从原始交互、语义状态、路线假设到工作流结构逐层抽象，突出视觉表征与语义探索的联系。','借鉴层级抽象和右侧结构反馈，将不同层级的职责清楚分开。')]
captions=[
'Overview of SAGE. Visual observations are converted into task-relevant semantic records that support evidence-guided route exploration. Completed training trajectories inform candidate role-graph updates, which undergo matched-context executability checks before subsequent-task trials.',
'Two directions of adaptation in SAGE. Forward interaction connects semantic conversion, route planning and action inspection. A separate training-time loop proposes and checks workflow updates using completed interaction records, while the language model remains fixed.',
'Conditional role coordination in SAGE. The active workflow connects Converter, Planner, Solver, Critic and Monitor, with conditional evidence inspection and recovery. The surrounding panels summarize the representations and update mechanisms supporting these roles.',
'Visual-to-semantic conversion within the SAGE interaction loop. Converter describes observable states and transitions, preserves uncertainty and evidence references, and organizes interaction segments. Downstream roles assess progress and select routes, while Solver and Critic retain access to screenshots.',
'Three layers of SAGE. The execution layer interacts with the GUI; the evidence layer organizes current-task observations and assessments; the training-time evolution layer proposes and checks candidate role graphs. Conditional local experience informs subsequent route decisions.',
'Four stages of SAGE: grounded semantic description, evidence-guided route exploration, action generation and inspection, and training-time workflow evolution. The final workflow is frozen for testing.',
'Evidence-conditioned route revision in SAGE. Observed progress supports continuation, action errors or uncertainty motivate local recovery, and conflicting evidence can trigger revision of the route hypothesis. The branches summarize role behavior rather than an additional learned classifier.',
'Workflow evolution in SAGE. Completed training trajectories support candidate graph proposals. Candidates undergo static checks and paired local trials using identical recorded contexts, stopping before GUI execution. Passing candidates can enter subsequent-task trials; failed proposals retain the parent.',
'A schematic SAGE interaction sequence. Semantic observations support an initial route hypothesis, while newly observed blockers and task-local evidence inform revision. The sequence illustrates the mechanism and does not represent a measured success trajectory.',
'Representation hierarchy in SAGE. Visual transitions are mapped to semantic records, which support route hypotheses and evidence-guided revision. At a separate training timescale, completed trajectories inform changes to role-graph structure and activation conditions.'
]
lines=['SAGE 科研绘图：十个可编辑方案','日期：2026-11-13','',
'打开方式：优先用 draw.io / diagrams.net 打开 editable/SAGE-all-10.drawio，底部页签切换十个方案。也可以打开各图的独立 .drawio。',
'SVG 中保留文字与原生矢量形状，可用 Illustrator、Inkscape 等矢量编辑器修改。PNG 仅供预览；建议直接修改 drawio 源文件，不要把 PNG 放进编辑器当作源图。',
'每幅图均有独立的文字、形状和连接线；源文件没有嵌入整幅位图。若要整体移动带标题和正文的模块，可框选对应形状与文字后组合。',
'',
'推荐优先比较：01（完整总览）、03（角色与机制）、04（突出转换器）、08（突出自进化）。其余方案提供不同的信息组织方式。',
'',
'内容口径：SAGE 对齐当前 ZH 方法，不含跨任务任务经验库；任务内经验继续服务语义探索。Converter 描述观测，Planner/Monitor 解释路线与进展。工作流候选只做局部可执行检查；图中没有把检查通过写成收益证明。基础模型参数保持固定。',
'',
'模板来源：用户提供的《论文绘图(2).docx》内共有 30 幅图片。下列“原图编号”按文档 XML 中出现的图片顺序计数，不使用论文内部 Figure 编号。借鉴构图和视觉组织，重新绘制全部 SAGE 内容。',
'']
for i,ref,title,focus,design in rows:
    lines += [f'{i:02d} {title}  |  原图编号 {ref:02d}',focus,design,'']
lines += ['使用的 Skill：paper-figures-tables、drawio-diagram-builder。',
'制作方式：手工设计十套布局，通过同一原生几何对象表导出 SVG 与 drawio。两个格式的内容和坐标对应。',
'核验：十幅图及合集通过 drawio XML 结构校验；实际字体宽度检查未发现正文溢出；各图已渲染并逐幅检查。在线 draw.io 预览服务在当前环境不可达，采用本地 SVG 渲染核验。',
'自动视觉启发式报告把面板容器、独立文字层和图标组件识别为碰撞/空框，原报告保留在工作目录 qa 中；没有把该检查报告写成全部通过。',
'',
'建议选定一幅主图后，按最终论文栏宽精修字号和裁掉顶部选稿标题。源文件保留了标题层，删除方便。']
(R/'README-使用说明.txt').write_text('\n'.join(lines),encoding='utf-8')
(R/'Captions-English.txt').write_text('\n\n'.join(f'{i+1:02d}. {c}' for i,c in enumerate(captions)),encoding='utf-8')
manifest=[]
for i,ref,title,focus,design in rows:
    svg=R/'editable'/f'{i:02d}-SAGE.svg'; dr=svg.with_suffix('.drawio')
    a=ET.parse(svg).getroot(); b=ET.parse(dr).getroot()
    cells=b.findall('.//mxCell')
    assert len(a.findall('{http://www.w3.org/2000/svg}image'))==0
    assert not any('image=' in c.attrib.get('style','') for c in cells)
    manifest.append({'number':i,'reference_index':ref,'name_zh':title,'focus':focus,'composition':design,
        'editable_text_objects':len(a.findall('{http://www.w3.org/2000/svg}text')),
        'native_drawio_vertices':sum(c.get('vertex')=='1' for c in cells),
        'native_drawio_edges':sum(c.get('edge')=='1' for c in cells),
        'raster_images_in_source':0,'sha256_svg':hashlib.sha256(svg.read_bytes()).hexdigest(),'sha256_drawio':hashlib.sha256(dr.read_bytes()).hexdigest()})
checks=json.loads((R/'text-qa.json').read_text(encoding='utf-8'))
assert all(not a['text_warnings'] for a in checks)
assert len(ET.parse(R/'editable'/'SAGE-all-10.drawio').getroot().findall('diagram'))==10
(R/'DELIVERY-MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
# A compact local gallery is an index into the actual editable outputs, not a substitute for them.
parts=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>SAGE · 10 个框架图方案</title><style>body{margin:0;background:#edf1f4;color:#233444;font:16px Arial,"Microsoft YaHei",sans-serif}header{padding:36px 5vw;background:white}main{max-width:1500px;margin:auto;padding:28px}article{background:white;padding:24px;margin:0 0 30px;border-radius:16px}img{width:100%;height:auto}h2{margin-top:0}p{line-height:1.7}a{color:#35678e;margin-right:20px}small{color:#627481}nav{line-height:2.4}</style><header><h1>SAGE · 十个可编辑绘图方案</h1><p>不同的构图、信息重点与表达方式。无跨任务任务经验库。</p><nav><a href="editable/SAGE-all-10.drawio" download>下载十页 draw.io 合集</a><a href="README-使用说明.txt">使用说明</a><a href="SAGE-10-designs-contact.png">总览</a></nav></header><main>']
for i,ref,title,focus,design in rows:
    parts.append(f'<article id="f{i}"><h2>{i:02d} · {title}</h2><p>{focus}</p><small>参考原图 {ref:02d} · {design}</small><a href="previews/{i:02d}-SAGE.png"><img src="editable/{i:02d}-SAGE.svg" alt="{title}"></a><p><a href="editable/{i:02d}-SAGE.drawio" download>可编辑 draw.io</a><a href="editable/{i:02d}-SAGE.svg" download>可编辑 SVG</a><a href="previews/{i:02d}-SAGE.png" download>高清 PNG</a></p><details><summary>查看参考构图</summary><img src="references/{ref:02d}.png" alt="用户提供的参考图"></details><p>{html.escape(captions[i-1])}</p></article>')
parts.append('</main></html>');(R/'index.html').write_text('\n'.join(parts),encoding='utf-8')
qa_note={'passes':[{'round':1,'review':'Ten-image contact review; found narrow labels, floating feedback and text/connector collisions.'},
 {'round':2,'review':'Individually inspected all ten full-resolution SVG renders; corrected GUI caption crossing, timeline-label crossings, candidate role consistency and route branching.'},
 {'round':3,'review':'Final contact review and editability checks. Native shapes, text and connectors retained; no raster diagrams embedded.'}],
 'limitations':'Online draw.io app preview unavailable; SVG renders use shared geometry. Raw heuristic visual checks contain container/text-layer false positives and are not reported as passed.'}
(R/'qa'/'REVIEW-NOTES.json').write_text(json.dumps(qa_note,indent=2),encoding='utf-8')
selected={ref for _,ref,*_ in rows}
with zipfile.ZipFile(R/'SAGE-10-Editable-Figures.zip','w',zipfile.ZIP_DEFLATED) as z:
    for folder in ['editable','previews']:
        for f in sorted((R/folder).iterdir()): z.write(f,f.relative_to(R))
    for name in ['README-使用说明.txt','Captions-English.txt','index.html','SAGE-10-designs-contact.png','DELIVERY-MANIFEST.json','selection-and-style.json']:
        z.write(R/name,name)
    for ref in selected:z.write(R/'references'/f'{ref:02d}.png',f'references/{ref:02d}.png')
    for name in ['build_figures.py','render.cjs','finalize.py']: z.write(R/name,'source/'+name)
print(json.dumps({'figures':len(manifest),'native_vertices':sum(x['native_drawio_vertices'] for x in manifest),'native_edges':sum(x['native_drawio_edges'] for x in manifest),'zip_bytes':(R/'SAGE-10-Editable-Figures.zip').stat().st_size},indent=2))
