from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from zipfile import ZipFile,ZIP_DEFLATED
import xml.etree.ElementTree as E
import json
P=Path(__file__).resolve().parent
assert all(not x['warnings'] for x in json.loads((P/'qa.json').read_text()))
assert len(E.parse(P/'editable/SAGE-core-mechanisms.drawio').findall('diagram'))==4
names=['界面证据与路线修订','条件经验与适用性检查','工作流结构与门控演化','配对验证的过程与边界']
sheet=Image.new('RGB',(2220,1340),'#edf3f6');d=ImageDraw.Draw(sheet);font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',30)
parts=['<html><meta charset="utf-8"><title>SAGE 核心机制解释图</title><body style="font-family:Arial;background:#edf3f6"><h1>SAGE 核心机制解释图 · 4 个角度</h1><p>教学示意图。界面、案例值和候选图变化均标明为 illustrative；没有冒充真实实验轨迹。</p><a href="editable/SAGE-core-mechanisms.drawio">下载四页合并 Draw.io</a>']
for n in range(1,5):
 im=Image.open(P/f'previews/{n:02}-SAGE.png');im.resize((1650,900)).save(P/f'{n:02}-preview.png')
 x=10+((n-1)%2)*1110;y=10+((n-1)//2)*670;d.text((x+10,y+10),f'{n:02} {names[n-1]}',font=font,fill='#183342');sheet.paste(im.resize((1090,595)),(x,y+60))
 ids=[c.get('id') for c in E.parse(P/f'editable/{n:02}-SAGE.drawio').findall('.//mxCell')];assert len(ids)==len(set(ids))
 assert not E.parse(P/f'editable/{n:02}-SAGE.svg').findall('.//{http://www.w3.org/2000/svg}image')
 parts.append(f'<h2>{n:02} {names[n-1]}</h2><a href="editable/{n:02}-SAGE.drawio">Draw.io</a> | <a href="editable/{n:02}-SAGE.svg">SVG</a> | <a href="previews/{n:02}-SAGE.png">高清 PNG</a><p><img width="98%" src="{n:02}-preview.png"></p>')
sheet.save(P/'mechanism-comparison.png');(P/'index.html').write_text('\n'.join(parts),encoding='utf8')
(P/'说明与图注.txt').write_text('''SAGE 核心机制解释图（概念示意草案）

依据：../sage-method/SAGE中文方法论初稿.docx 与 build_method.py 的 3.2–3.4 节。配色沿用选定的04蓝绿体系，本次Arial用于机制说明，原手写总览不变。

01 图注：以明确允许等价替换的购物任务为教学情境，区分可见事实与未知项v、前后观测变化Δ及按界面连续性组织的交互片段Σ。库存错误证伪直接结算路线，替代路线仍需新证据验证。界面为矢量示意，不是真实实验截图。
02 图注：任务内条件经验保存condition、lesson、avoid_when、source_steps。经验使用前核对当前应用、页面、对象与状态，并根据匹配、变化或不确定性选择采用、复核或补证。字段值为教学示例；新任务清空本任务经验。
03 图注：完成训练轨迹支持对角色配置、控制连接、门控和信息流的提案。示意片段展示Monitor检查及不确定时返回规划的分支。具体变化属于解释性伪代码，没有声称某个已学习版本实际如此修改。进入正式论文案例时需要替换为可追溯的真实图版本差异。
04 图注：父版本和候选从同一冻结上下文出发，真实调用模型并在首个GUI动作请求处截停。结果用于检查协议与局部可执行性；不执行GUI，不产生候选成功率提升的直接证据。模型调用费用仍存在，候选通过后登记为后续任务试用版本。

使用：editable含单幅SVG/Draw.io及四页合并Draw.io。PNG为4400×2400，SVG文字与所有形状可编辑。原生节点、边和对象ID已检查，字体适配通过，助手已查看渲染预览；未进行图形编辑器保存往返测试。复现build.py→render.cjs→package.py。字体Arial，依赖Pillow和sharp。

字体核查来源：
CVPR官方author-kit： https://raw.githubusercontent.com/cvpr-org/author-kit/main/sec/2_formatting.tex
ACL官方格式： https://github.com/acl-org/acl-style-files/blob/master/formatting.md
ICLR2026官方模板： https://raw.githubusercontent.com/ICLR/Master-Template/master/iclr2026/iclr2026_conference.tex
NeurIPS2025官方CFP： https://nips.cc/Conferences/2025/CallForPapers

需纠正的表述：Σ表示交互片段，未知项属于v；零GUI验证不能推出候选更好；零GUI执行不等于零总费用；仅失败片段并非唯一学习来源；任务间训练更新不必称为独立离线训练。
''',encoding='utf8')
with ZipFile(P/'SAGE-core-mechanisms-editable.zip','w',ZIP_DEFLATED) as z:
 for f in P.rglob('*'):
  if f.is_file() and f.suffix not in ('.zip','.pyc'):z.write(f,f.relative_to(P))
with ZipFile(P/'SAGE-core-mechanisms-editable.zip') as z:assert z.testzip() is None
print('Validated four editable diagrams and packaged.')
