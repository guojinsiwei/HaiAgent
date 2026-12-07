from pathlib import Path
import json, hashlib, zipfile, xml.etree.ElementTree as ET
from design import TITLES, CN

R=Path(__file__).resolve().parent
rows=[]
for i in range(1,11):
    p=R/f'editable/{i:02d}-SAGE.drawio'
    doc=ET.parse(p)
    ids=[c.get('id') for c in doc.findall('.//mxCell')]
    assert len(ids)==len(set(ids))
    svg=ET.parse(R/f'editable/{i:02d}-SAGE.svg')
    assert not svg.findall('.//{http://www.w3.org/2000/svg}image')
    rows.append({'figure':i,'layout':CN[i-1],'native_objects':len(ids)-2,
                 'embedded_raster':False,'drawio_sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
assert len(ET.parse(R/'editable/SAGE-10-Illustrated-Overviews.drawio').getroot().findall('diagram'))==10
assert all(not q['warnings'] for q in json.loads((R/'qa.json').read_text()))
assert all(not q['collisions'] for q in json.loads((R/'collision-review.json').read_text()))
(R/'manifest.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')

readme='''SAGE 完整框架总览 · 图解重绘版

打开 editable/SAGE-10-Illustrated-Overviews.drawio 可以在底部切换 10 个页面，也可以打开各编号的独立文件。文字、图标、模块及线条都是原生矢量对象；SVG 含真实文本，可用 Inkscape 或 Illustrator 继续编辑。PNG 为 3200×1800 预览。部分线条使用显式坐标，移动相关模块时应检查端点，不能保证每一条线自动跟随。

index.html 是完整浏览页，Compare-1.png 与 Compare-2.png 用于比较十幅构图。

本轮增加界面示意、转换器、路线分支、机器人、审核盾牌、监测眼睛、交互记录和候选 Graph 等图形。十幅均表现完整 SAGE 框架；差异在三分区、双回路、中心角色网络、嵌套回路、故事板、架构带、环形布局、训练至测试、开放式主线及连通图谱等构图上。共享一套语义图标，方便比较。

项目内容：保留任务内经验支持语义探索，不画跨任务任务经验检索库。Converter 整理视觉状态；Planner 调整路线；Solver/Critic 仍可使用原始截图进行动作定位和检查；Monitor 与局部证据支持恢复、继续或路线调整。训练轨迹用于生成角色图候选，候选在同一记录输入上进行零 GUI 的局部可执行检查，之后采用候选或保留父图。底层 LLM 权重固定，测试冻结最终 Graph。

示意说明：界面、Route A/B 勾叉和候选 Graph 均为概念示意，不代表真实任务截图、测量结果或特定版本的精确拓扑。配对局部可执行检查不等于已证明成功率提升。

参考：用户《论文绘图(2).docx》中的多分区、反馈回路、中心网络和训练测试布局；未复制其方法机制。参考索引 1、3、4、8、10、11、13、17、21、28 保留自上一轮选图记录。

制作与核验：paper-figures-tables 工作流，原生 Draw.io/SVG 绘制，离线渲染检查。已核验对象 ID、10 页结构、无位图嵌入、文字宽度，以及正交连线和文字的交叠；人工查看预览并修正。Draw.io 结构校验通过，存在部分显式坐标连线未绑定端点的提醒。未完成 diagrams.net 在线界面预览。源脚本一并保留。

构图目录：
'''
readme+='\n'.join(f'{i:02d} {c} / {TITLES[i-1]}' for i,c in enumerate(CN,1))
(R/'使用说明.txt').write_text(readme,encoding='utf8')
caption='Overview of SAGE. Visual observations are converted into task-relevant semantic states to support route planning and revision. A conditional role workflow coordinates action generation, critique, and progress monitoring, with task-local evidence informing subsequent decisions. Between training tasks, completed trajectories support candidate workflow updates and paired local executability checks on matched recorded inputs. The language model remains fixed; the final workflow is frozen for testing.'
(R/'Figure-caption.txt').write_text(caption,encoding='utf8')
html=['''<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SAGE · 图解总览候选</title>
<style>body{font:18px Arial,"Microsoft YaHei",sans-serif;background:#edf1f5;color:#21364b;margin:0}header{padding:38px 5vw;background:#21364b;color:white}main{max-width:1500px;margin:auto;padding:20px}article{background:white;padding:25px;margin:28px 0;border-radius:16px;box-shadow:0 8px 28px #20304012}img{display:block;width:100%;height:auto}a{display:inline-block;margin:6px 18px 0 0;color:#17657c}nav a{color:#d4eff6}h2{font-size:22px}p{line-height:1.7}</style>
<header><h1>SAGE：10 幅完整框架总览</h1><p>图解重绘版 · 任务内语义探索 + 训练期工作流进化</p><nav>''']
html.extend(f'<a href="#f{i}">{i:02d} {c}</a>' for i,c in enumerate(CN,1))
html.append('</nav></header><main><p>每幅均提供独立 Draw.io 和 SVG；全部页面也可在 <a href="editable/SAGE-10-Illustrated-Overviews.drawio">合并 Draw.io 文件</a>中编辑。点击预览可打开原尺寸 PNG。</p>')
for i,c in enumerate(CN,1):
    html.append(f'<article id="f{i}"><h2>{i:02d} · {c}</h2><a href="previews/{i:02d}-SAGE.png"><img src="previews/{i:02d}-SAGE.png" alt="{c}"></a><p><a href="editable/{i:02d}-SAGE.drawio">编辑 Draw.io</a><a href="editable/{i:02d}-SAGE.svg">编辑 SVG</a><a href="previews/{i:02d}-SAGE.png">高清 PNG</a></p></article>')
html.append('</main></html>')
(R/'index.html').write_text('\n'.join(html),encoding='utf8')
with zipfile.ZipFile(R/'SAGE-10-Editable-Illustrated-Overviews.zip','w',zipfile.ZIP_DEFLATED) as z:
    for p in R.rglob('*'):
        if p.is_file() and p.suffix not in ['.zip','.pyc'] and '__pycache__' not in str(p):
            z.write(p,p.relative_to(R))
with zipfile.ZipFile(R/'SAGE-10-Editable-Illustrated-Overviews.zip') as z:assert z.testzip() is None
print('Verified and packaged 10 native editable figures.')
