from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E
import hashlib,json,copy
R=Path(__file__).parent
src=R/'待修订.docx'
ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
W='{'+ns['w']+'}'
with ZipFile(src) as z:
 root=E.fromstring(z.read('word/document.xml'))
 tables=root.findall('w:body/w:tbl',ns)
 def put(p,text):
  ts=p.findall('.//w:t',ns)
  if ts:
   ts[0].text=text
   for t in ts[1:]:t.text=''
  else:
   run=p.find('w:r',ns)
   if run is None:run=E.SubElement(p,W+'r')
   E.SubElement(run,W+'t').text=text
 def slot(t,r,c):return tables[t].findall('w:tr',ns)[r].findall('w:tc',ns)[c].find('w:p',ns)
 put(slot(0,8,1),'2025年12月16日')
 put(slot(1,2,1),'2025年12月—2026年12月（计划）')
 ps=tables[2].findall('w:tr/w:tc/w:p',ns)
 edits={
2:'项目组共2人，均为中山大学软件工程学院软件工程专业2024级本科生。粟瑞峰担任项目负责人，李泽昊为项目成员。',
3:'两名成员具备Python编程和数据结构基础，学习过深度学习课程，并阅读了语音合成相关论文。项目以公开模型的复现和小样本实验为起点，逐步熟悉语音生成过程及韵律参数的调节方法。',
5:'指导教师吴炜滨为中山大学软件工程学院副教授，研究方向包括可信人工智能、多模态大模型与智能体、计算机视觉和智能软件工程，主要为项目选题、研究设计和实验方案提供指导。',
8:'在配音和人机交互中，同一句话的停顿、重音和语速会影响表达效果。例如，强调句中的某个词，往往只需要调整该词附近的读法。整句统一改变语速或音高，难以满足这种局部修改的需要。',
9:'本项目围绕词级和音素级的韵律控制展开研究，关注如何把“强调这个词”“这里读慢一些”等要求落实为具体的时长、基频和能量参数，并检查生成语音是否出现相应变化。',
10:'立项时，我们计划由大语言模型分析文本和表达要求，生成韵律标记，再由语音合成模型执行。当前实验集中在后端的基础验证，通过同一句话的默认、局部调节和全句调节结果，观察不同参数的作用，为后续接入自然语言指令提供依据。',
12:'项目方案采用带有韵律标记的中间脚本，把文本中的目标位置与声学参数对应起来。脚本拟记录目标词、控制类型和调节幅度，使指令解析和语音生成过程能够分别检查。这部分仍属于后续系统实现的设计。',
13:'已完成的实验将目标词定位到固定的音素范围，分别调节时长、基频和能量条件，并设置全句调节作为对照。每组只改变一项输入，同时记录目标词及左右相邻词的测量值，用于观察局部修改的影响范围。',
14:'这次复现的主要价值在于把控制设想落实为可运行的实验，并发现不同参数的实际效果存在差异。时长和能量调节已经表现出可测变化，音高调节及参数间的相互影响仍需继续研究。',
16:'按照立项分工，粟瑞峰负责语音合成模型、实验环境和客观评估，包括基线运行、控制参数接入及实验记录整理。',
17:'李泽昊负责大语言模型提示词、数据处理和结构化韵律脚本，并承担可视化原型与主观听感测试的设计。前端脚本生成、交互界面和听感测试仍是后续需要完成的工作。',
18:'两人的工作以同一套测试文本、目标词位置和参数设置衔接。现阶段整理的音频与测量记录，可供后续检查脚本定位是否准确，以及前端指令能否转化为后端的实际变化。',
20:'项目已完成一轮基于FastSpeech 2公开预训练模型的推理复现，形成复现脚本、运行依赖说明、21段英语对照音频及测量记录。3个样例中，局部时长调节使目标词的模型分配时长增加约47%—55%，局部能量调节使目标词波形RMS提高1.84—2.11 dB；局部音高调节使中位基频上升0.2—1.8 Hz，效果较弱。目前成果主要为上述代码、音频和实验记录，尚未形成完整的语义驱动语音合成系统。',
23:'原计划包括数据准备、合成基线搭建、韵律脚本与参数映射、交互系统开发和效果评估。实际完成的工作主要是公开预训练模型的推理复现及词级参数调节实验。大语言模型前端、映射模块、模型训练、可视化原型和系统性听感评估尚未完成，项目进度与立项计划仍有差距。',
24:'复现使用SpeechBrain提供的LJSpeech预训练FastSpeech 2模型和HiFi-GAN声码器，在本机CPU上运行，输出采样率为22,050 Hz。脚本固定模型文件及其校验值，记录运行依赖，并使用预先确定的英语音素序列作为输入。实验沿用公开权重，未重新训练模型。',
25:'实验选取3句英语，目标词分别为report、moon和window。每句生成7段音频：默认结果，以及时长、基频、能量各自的局部调节和全句调节结果，共21段。时长和能量条件的倍率设为1.5，基频条件的倍率设为1.25。每组保留其余输入条件，比较目标词与相邻词的变化。',
26:'局部时长调节后，report的分配时长由371.5 ms增至557.3 ms，moon由197.4 ms增至290.2 ms，window由336.7 ms增至522.4 ms。时长按模型音素帧数计算。局部能量调节还使report和window的中位基频分别升高28.4 Hz和21.1 Hz，存在参数联动。',
28:'这次实验让我们认识到，输入参数的倍率不能直接当作输出语音的变化幅度。例如，把基频条件乘以1.25后，三个样例的中位基频仅有小幅上升；调整能量条件时，部分样例的基频反而变化更明显。后续需要检查模型对控制值的处理方式，并结合音频分析具体原因。',
29:'目前实验只有3句英语，输入音素和目标词位置均已预先给定，尚未覆盖中文、多说话人或复杂情感指令。词边界来自模型分配的音素时长，缺少独立对齐结果。后续应增加不同句型和目标位置，并使用独立的音频对齐方法复核边界。',
30:'现有测量能够说明部分声学变化，语音是否自然、重音是否符合文本含义，还需要听感测试。我们尚未开展正式的平均意见分（MOS）评价，也未完成MCD或F0 RMSE评估。后续可将默认音频与调节音频成对呈现，分别考察自然度和目标词变化是否可辨。',
31:'继续推进时，应优先查清音高调节效果较弱和能量、基频相互影响的原因，形成稳定的局部控制结果，再接入韵律脚本与交互界面。自然语言指令的解析、目标词定位和参数执行可分阶段验证，避免多个环节同时变化后难以判断问题来源。'
 }
 for i,s in edits.items():put(ps[i],s)
 ps[3].getparent().remove(ps[3])
 for i in []:
  pr=ps[i].find('w:pPr',ns)
  E.SubElement(pr,W+'pageBreakBefore')
 # Divide the long narrative table at section boundaries; retain its cell style and borders.
 original=tables[2];parent=original.getparent();pos=parent.index(original)
 for part,indices in enumerate([range(0,6),range(6,19),range(19,27),range(27,32)]):
  if part:
   brp=E.Element(W+'p');run=E.SubElement(brp,W+'r');br=E.SubElement(run,W+'br');br.set(W+'type','page');parent.insert(pos,brp);pos+=1
  tab=copy.deepcopy(original);cell=tab.find('w:tr/w:tc',ns)
  for p in list(cell.findall('w:p',ns)):cell.remove(p)
  for idx in indices:
   if idx not in [3,14,18]:cell.append(copy.deepcopy(ps[idx]))
  parent.insert(pos,tab);pos+=1
 parent.remove(original)
 ps=tables[3].findall('w:tr/w:tc/w:p',ns)
 exp=[
 '项目申请预算为6,000元，其中业务费4,700元、仪器设备购置费1,000元、材料费300元。两份报销目录各列报销额度3,000元。',
 '第一份目录列示总额2,986.20元，其中办公用品2,608.80元、图书及资料274.60元、Gemini会员充值102.80元。办公用品包括鼠标、键盘和硬盘；该类明细相加为2,617.80元，与目录小计相差9元，需按原始票据核对。',
 '10月30日提交的目录列示总额10,201.52元，其中固态硬盘768.90元、图书128.00元，充值及服务9,304.62元。充值及服务包括DeepSeek API 5,839.68元、TaoToken 3,070.00元、AutoDL 258.69元和ChatGPT 136.25元。',
 '按两份目录列示总额汇总，票据金额合计13,187.72元。目录合计金额超过项目预算，上述9元差额还需核对。实际报销和核销金额以学校财务审核及入账记录为准。'
 ]
 for p,s in zip(ps[1:],exp):put(p,s)
 out=R/'细粒度可控语音合成技术研究_结题验收书_修订版.docx'
 with ZipFile(out,'w') as dst:
  for item in z.infolist():dst.writestr(copy.copy(item),E.tostring(root,xml_declaration=True,encoding='UTF-8',standalone=True) if item.filename=='word/document.xml' else z.read(item.filename))
 with ZipFile(out) as dest:
  assert all(z.read(n)==dest.read(n) for n in z.namelist() if n!='word/document.xml')
(R/'artifact.md').write_text(f'''# 结题验收书修订依据
Reference: {src.resolve()}
SHA256: {hashlib.sha256(src.read_bytes()).hexdigest()}
原件7页，单节，Letter 12240×15840 twips，上下边距1440，左右1800。保留模板全部六张表、标题、黑色边框、宋体正文及原段落格式。正文18pt固定行距，首行480twips，段后80twips。封面和签字页按原件保留。
修改定位：word/document.xml中body/tbl[1]申请日期、tbl[2]计划起止时间、tbl[3]研究正文各段、tbl[4]经费正文。其余包部件逐字节保持。正文适量缩短，允许随文字自然分页。
核对依据：项目申请书、压缩包内结题稿、run_inference.py、metrics.json、两份报销PDF。用户纠正年级优先。指导教师及学院签字留空。
Windows无捆绑LibreOffice，render_docx.py报缺少soffice.exe，改用Word原生PDF导出及pypdfium2页面渲染完成视觉核验。
''',encoding='utf-8')
print(out.resolve())






