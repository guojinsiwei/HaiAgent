from pathlib import Path
from zipfile import ZipFile
from copy import deepcopy
from hashlib import sha256
from lxml import etree as E
import json

root=Path(__file__).parent
source=Path('C:/Users/54177/Desktop/1_惊变11天/Day1_包装_论文的Contribution.docx')
out=root/'Day1_包装_论文的Contribution_整理版.docx'
W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
ns={'w':W}
def q(t):return '{'+W+'}'+t
with ZipFile(source) as z:
    parts={i.filename:z.read(i.filename) for i in z.infolist()}
    infos=z.infolist()
x=E.fromstring(parts['word/document.xml'])
body=x.find('w:body',ns)
ps=body.findall('w:p',ns)
heading=deepcopy(ps[7]); normal=deepcopy(ps[8])
def make(text,kind='body'):
    p=deepcopy(heading if kind=='heading' else normal)
    for child in list(p):
        if child.tag!=q('pPr'):p.remove(child)
    pp=p.find('w:pPr',ns)
    for child in list(pp):
        if child.tag in [q('numPr'),q('rPr')]:pp.remove(child)
    if kind=='heading':
        E.SubElement(pp,q('keepNext'))
    r=E.SubElement(p,q('r')); rp=E.SubElement(r,q('rPr'))
    E.SubElement(rp,q('rFonts'),{q('hint'):'eastAsia'})
    E.SubElement(rp,q('sz'),{q('val'):'24' if kind=='heading' else '21'})
    E.SubElement(rp,q('b'),{q('val'):'0'})
    E.SubElement(rp,q('bCs'),{q('val'):'0'})
    E.SubElement(rp,q('color'),{q('val'):'000000'})
    E.SubElement(r,q('t')).text=text
    return p

overall='整个框架说明：我们提出一种面向长程 GUI 任务的语义探索驱动求解框架。通过视觉交互的语义化组织，结合任务上下文与历史交互经验，对探索路线进行语义层面的智能剪枝，并依据执行反馈与目标验证结果持续调整求解过程。框架采用统一控制的多角色工作流，连接状态理解、经验利用、路线探索、动作执行与目标验证。'
body.replace(ps[0],make(overall,'heading'))
body.insert(1,make('Q：状态空间映射到语义空间'))
body.replace(ps[8],make('将视觉交互组织为任务相关的语义信息，结合任务上下文与历史交互经验，对探索路线进行语义层面的智能剪枝，并利用新的交互反馈更新经验的适用条件与后续决策依据。'))
# Retain the author's contribution alternatives and discussion questions.
for p in ps[16:]:
    body.remove(p)
flow=[
('执行流程说明','heading'),
('整个求解过程围绕目标约束、交互语义、经验利用、路线探索、执行反馈和目标验证展开。各环节由统一控制器根据任务状态和执行事件调度，在交互过程中循环更新。','body'),
('一、任务目标解析与验收约束构建','heading'),
('框架将原始任务解析为与用户意图关联的目标要求及验收条件，明确求解过程需要满足的对象、效果与范围约束，为探索路线的生成、执行进展的评估和最终结果的验证提供共同参照。子目标及其依赖关系可在后续规划中逐步细化，始终与原始任务要求保持关联。','body'),
('二、视觉交互的语义抽象与状态更新','heading'),
('框架对当前界面及动作前后的视觉变化进行任务相关的语义抽象，提取对象属性、状态变化与待确认信息，并将连续交互组织为具有证据关联的语义轨迹，为后续探索提供可追溯的状态依据。语义表征随新观察持续更新，并保留与原始截图和真实操作的关联。','body'),
('三、上下文组织与条件性经验积累','heading'),
('框架将交互中的关键发现、失败条件与有效操作组织为具有来源和适用条件的任务内记忆，结合当前目标与语义状态检索相关经验，为持续探索提供历史依据。结构化上下文保留当前决策所需的信息；当对象状态变化或出现矛盾证据时，重新检查并更新相关经验的适用性。','body'),
('四、经验引导的探索路线生成与语义剪枝','heading'),
('框架结合任务上下文与历史交互经验生成候选探索路线，根据路线的适用条件、已有执行结果及其与任务目标的关联，对探索路线进行语义层面的智能剪枝，保留具有探索价值的方向，并在当前路线受阻时生成具有实质差异的替代路线。对于仍需确认的方向，提出具体假设及区分性检查，通过新的交互获得支持或反驳证据。','body'),
('此处的语义剪枝指依据当前条件和交互证据，降低不适用路线的优先级，或排除已被反驳、重复无效的路线。相关判断随新证据重新评估，避免历史经验在条件变化后持续限制探索。','body'),
('五、探索路线的动作落实与执行约束','heading'),
('框架将选定路线转化为具体交互步骤，并在路线切换时建立包含关键动作模式、预期观察与执行窗口的执行契约，通过对真实操作的匹配与复核，检查规划意图向环境行为的落实情况。动作执行前进行格式与允许范围检查，并结合明确的失败记录限制重复无效操作，在新证据支持下允许有限重试。','body'),
('六、反馈驱动的进展诊断与探索调整','heading'),
('框架根据真实交互反馈，分别评估路线落实情况、探索假设的支持程度与目标相关进展，识别重复尝试、执行停滞及状态矛盾，并据此选择继续执行、局部修复、环境恢复或路线切换。新的观察同时更新语义轨迹与任务内记忆，为后续路线剪枝提供依据；失败尝试中能够排除候选解释的信息也被保留。','body'),
('七、证据约束的目标验证与缺口反馈','heading'),
('框架依据原始任务及真实交互证据，对目标对象、预期效果、作用范围与关键条件进行验证。对于尚未获得充分支持的要求，生成针对性的补充检查或修复需求，并将其反馈至求解过程；在验收条件获得支持后结束任务。最终验收使用原始任务、截图和实际执行记录，其他角色的进展判断保留为过程信息。','body'),
('八、事件驱动的程序化协同控制','heading'),
('框架通过事件驱动的程序化控制流协调语义转换、探索规划、动作执行、过程监控与目标验证等功能角色，根据状态更新、执行停滞、路线复核和验证缺口动态调度相应过程，并通过共享状态与结构化协议维护环节间的信息一致性。外层控制规则预先定义，具体探索路线、交互动作和检查内容随任务状态生成与调整。','body'),
]
sect=body.find('w:sectPr',ns)
for text,kind in flow:
    body.insert(body.index(sect),make(text,kind))
# Plain typography requested by the user; preserve source fonts and page geometry.
for tag in ['b','bCs']:
    for el in x.findall('.//w:'+tag,ns):el.set(q('val'),'0')
for r in x.findall('.//w:r',ns):
    rp=r.find('w:rPr',ns)
    if rp is None:
        rp=E.Element(q('rPr'));r.insert(0,rp)
    for tag in ['b','bCs']:
        el=rp.find('w:'+tag,ns)
        if el is None:el=E.SubElement(rp,q(tag))
        el.set(q('val'),'0')
for el in x.findall('.//w:color',ns):
    el.attrib.clear();el.set(q('val'),'000000')
for p in body.findall('w:p',ns):
    text=''.join(p.itertext())
    pp=p.find('w:pPr',ns)
    if pp is not None:
        # Keep existing contribution headings and their following paragraph together.
        if len(''.join(p.xpath('.//w:t/text()',namespaces=ns)))<65 and ''.join(p.xpath('.//w:t/text()',namespaces=ns)).strip():
            if pp.find('w:keepNext',ns) is None:E.SubElement(pp,q('keepNext'))
parts['word/document.xml']=E.tostring(x,xml_declaration=True,encoding='UTF-8',standalone=True)
with ZipFile(out,'w') as z:
    for info in infos:z.writestr(info,parts[info.filename])
with ZipFile(source) as a,ZipFile(out) as b:
    changed=[n for n in a.namelist() if a.read(n)!=b.read(n)]
assert changed==['word/document.xml'],changed
assert E.tostring(E.fromstring(parts['word/document.xml']).find('.//w:sectPr',ns))==E.tostring(E.fromstring(ZipFile(source).read('word/document.xml')).find('.//w:sectPr',ns))
(root/'package-audit.json').write_text(json.dumps({'source_sha256':sha256(source.read_bytes()).hexdigest(),'changed_parts':changed,'output':str(out)},ensure_ascii=False,indent=2),encoding='utf-8')
print(out)
