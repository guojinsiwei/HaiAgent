from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E
import copy,shutil,hashlib
R=Path(__file__).parent
src=R/'细粒度可控语音合成技术研究_结题验收书_修订版.docx'
backup=R/'用户修改版_扩写前备份.docx'
if not backup.exists():shutil.copy2(src,backup)
ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'};W='{'+ns['w']+'}'
with ZipFile(src) as z:
 root=E.fromstring(z.read('word/document.xml'));body=root.find('w:body',ns);tables=body.findall('w:tbl',ns)
 before={i:E.tostring(tables[i]) for i in [0,1,2,6,7,8]}
 p3=tables[3].findall('w:tr/w:tc/w:p',ns);p4=tables[4].findall('w:tr/w:tc/w:p',ns)
 def para(text,prototype):
  p=copy.deepcopy(prototype)
  ts=p.findall('.//w:t',ns)
  ts[0].text=text
  for t in ts[1:]:t.text=''
  return p
 def replace_content(table,paras):
  cell=table.find('w:tr/w:tc',ns)
  for p in list(cell.findall('w:p',ns)):cell.remove(p)
  for p in paras:cell.append(p)
 background=[
 '在配音和人机交互中，同一句话的停顿、重音和语速会影响听者对语义的理解。例如，提醒对方关注某个事项时，需要突出句中的关键词；表达安慰时，则需要考虑语速和停顿是否合适。整句统一改变语速或音高，容易使原本无需调整的部分也发生变化。因此，能够指定词语及其调整方式的局部控制，是本项目关注的问题。',
 '本项目围绕词级和音素级的韵律控制展开研究，希望把“强调这个词”“这里读慢一些”等表达要求落实为可执行的声学参数。具体需要解决三个问题：找到指令对应的文本位置，将该位置映射到模型的音素序列，以及确定时长、基频和能量的调节方式。生成后还需要检查目标片段和相邻片段，判断变化是否符合预期。',
 '立项方案由大语言模型负责分析文本和表达要求，生成韵律标记，再交给语音合成模型执行。当前工作集中在后端的基础验证：使用公开预训练模型，在固定文本和说话人的条件下比较默认合成、局部调节与全句调节。这样可以了解各项参数的实际作用，也为后续设计指令到参数的对应关系提供实验依据。'
 ]
 innovation=[
 '项目方案采用带有韵律标记的中间脚本，记录目标词的位置、控制类型和调节幅度。例如，“将某个词读慢一些”可以对应目标音素的时长调整。保留这一中间表示，便于分别检查文本理解、位置映射和参数执行。前端脚本生成及其与后端的自动连接，仍需在后续实现。',
 '已完成的实验把目标词定位到固定的音素范围，分别改变时长、基频和能量条件。每句保留一段默认音频，并增加三种局部调节和三种全句调节，共形成七种条件。各组只改变一项输入，使用相同的模型和音素序列，便于比较调节位置与调节类型对结果的影响。',
 '实验记录目标词及左右相邻词的时长、基频和波形RMS，并保存对应音频，用于检查变化的位置及声学特征间的相互影响。现阶段的特色主要体现在局部控制的实验设计和结果分析，其稳定性还需通过更多样例验证。'
 ]
 first=[copy.deepcopy(p3[0]),copy.deepcopy(p3[1])]+[para(t,p3[2]) for t in background]+[copy.deepcopy(p3[5])]+[para(t,p3[2]) for t in innovation]
 replace_content(tables[3],first)
 cooperation=[
 '按照立项分工，粟瑞峰负责语音合成模型、实验环境和客观评估，工作范围包括配置依赖、运行合成基线、接入时长与基频等控制条件，以及整理音频和测量结果。当前复现脚本固定了模型文件及其校验值，并将输入、参数和输出对应保存，便于检查实验条件。',
 '李泽昊负责大语言模型提示词、数据处理和结构化韵律脚本，并承担可视化原型与主观听感测试的设计。相关工作需要明确文本中的目标位置、控制类型及幅度，使前端输出能够与后端的音素范围对应。前端脚本生成、交互界面及正式听感测试仍是后续需要完成的任务。',
 '两部分工作的衔接以测试文本和控制参数为基础。现有复现样例已经明确目标词及其音素范围，可作为后续联调的检查用例：核对脚本标记的位置，再比较后端接收的参数和生成结果。若效果与指令不符，可以结合输入记录和测量结果查找原因。'
 ]
 results=[
 '项目已完成一轮基于FastSpeech 2公开预训练模型的推理复现，形成复现脚本、运行依赖说明、21段英语对照音频及测量记录。三个样例分别以report、moon和window为目标词，覆盖默认合成和六种参数调节条件。代码与记录保留了模型来源、输入音素、目标范围、调节倍率及输出文件，可用于复查和后续扩展。',
 '局部时长调节使目标词的模型分配时长增加约47%—55%，局部能量调节使目标词波形RMS提高1.84—2.11 dB。局部音高调节仅使中位基频上升0.2—1.8 Hz，效果较弱；部分能量调节样例还出现基频明显上升。这些结果说明，输入参数与输出声学变化之间需要通过实验核对。目前成果主要为上述代码、音频和实验记录，完整的语义驱动语音合成系统尚未完成。'
 ]
 second=copy.deepcopy(tables[3])
 replace_content(second,[copy.deepcopy(p3[8])]+[para(t,p3[2]) for t in cooperation]+[copy.deepcopy(p4[0])]+[para(t,p3[2]) for t in results])
 pos=body.index(tables[3])+1
 breakp=E.Element(W+'p');rr=E.SubElement(breakp,W+'r');E.SubElement(rr,W+'br').set(W+'type','page')
 body.insert(pos,breakp);body.insert(pos+1,second)
 replace_content(tables[4],[copy.deepcopy(p) for p in p4[2:]])
 # Expand implementation details in the research summary without changing user-edited sections.
 cell=tables[4].find('w:tr/w:tc',ns)
 cell.append(para('在实现过程中，脚本将目标词的位置换算为音素索引，并依据模型预测的音素帧数确定测量区间。输出音频保存后，还检查采样率、样本数和波形是否有效。测量采用相同的方法处理默认及调节结果，使数值能够与具体音频一一对应；其中词边界仍由模型自身推定，需要在后续用独立对齐结果复核。',p3[2]))
 for i,raw in before.items():assert E.tostring(tables[i])==raw
 out=R/'细粒度可控语音合成技术研究_结题验收书_扩充版.docx'
 with ZipFile(out,'w') as dst:
  for item in z.infolist():dst.writestr(copy.copy(item),E.tostring(root,xml_declaration=True,encoding='UTF-8',standalone=True) if item.filename=='word/document.xml' else z.read(item.filename))
 with ZipFile(out) as zz:
  assert all(z.read(n)==zz.read(n) for n in z.namelist() if n!='word/document.xml')
print(out)
(R/'扩写核对.txt').write_text('基于用户修改后的修订版。封面、基本信息、成员信息、用户修改的经费全文、意见签字栏保持XML一致。仅扩充执行情况及研究过程，成果随执行情况排版。\n原版SHA256 '+hashlib.sha256(src.read_bytes()).hexdigest(),encoding='utf-8')

