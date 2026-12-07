from pathlib import Path
import json, hashlib, re
from docx import Document
from docx.shared import Inches, Pt, RGBColor, Cm
from docx.enum.section import WD_SECTION_START
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

BASE=Path(__file__).resolve().parent
TITLE='SAGE: Experience-Guided Semantic Exploration for GUI Agents'
entries=[('kdense','K-Dense Scientific Agent Skills','scientific-writing','2.3'),('academic_paper','Academic Research Skills','academic-paper','3.3.1'),('orchestra','Orchestra AI Research Skills','ml-paper-writing','1.2.0'),('ars_codex','ARS-Codex','academic-research-suite','3.24.2')]
variants=[]
for key,provider,skill,version in entries:
    obj=json.loads((BASE/(key+'.json')).read_text(encoding='utf-8-sig'))
    obj['abstract']=obj['abstract'].replace('SAGE, Semantic Exploration Guided by Experience,','SAGE (Semantic Exploration Guided by Experience),')
    obj['introduction']=[p.replace('SAGE, Semantic Exploration Guided by Experience,','SAGE (Semantic Exploration Guided by Experience),') for p in obj['introduction']]
    if obj['abstract'].startswith('GUI agents'):
        obj['abstract']=obj['abstract'].replace('GUI agents','Graphical user interface (GUI) agents',1)
    if key=='orchestra':
        obj['abstract']=obj['abstract'].replace('a GUI agent framework','a graphical user interface (GUI) agent framework',1)
    if obj['introduction'][0].startswith('GUI agents'):
        obj['introduction'][0]=obj['introduction'][0].replace('GUI agents','Graphical user interface (GUI) agents',1)
    if obj['introduction'][0].startswith('A GUI agent'):
        obj['introduction'][0]=obj['introduction'][0].replace('A GUI agent','A graphical user interface (GUI) agent',1)
    if 'GUI' in obj['introduction'][0] and '(GUI)' not in obj['introduction'][0]:
        obj['introduction'][0]=obj['introduction'][0].replace('GUI','graphical user interface (GUI)',1)
    for i,p in enumerate(obj['introduction']):
        if 'ADAS' in p:
            if 'Automated Design of Agentic Systems (ADAS)' not in p:
                obj['introduction'][i]=p.replace('ADAS','Automated Design of Agentic Systems (ADAS)',1)
            break
    if key=='ars_codex':
        obj['introduction']=[p.replace('We introduce SAGE, an experience-guided','We introduce SAGE (Semantic Exploration Guided by Experience), an experience-guided') for p in obj['introduction']]
    obj.update(provider=provider,version=version,key=key)
    obj['word_counts']={'abstract':len(obj['abstract'].split()),'introduction':sum(len(p.split()) for p in obj['introduction'])+sum(len(p.split()) for p in obj.get('contributions',[]))}
    assert 140<=obj['word_counts']['abstract']<=175
    assert 440<=obj['word_counts']['introduction']<=510
    assert '57.3%' in obj['abstract'] and '40.7%' in obj['abstract']
    assert 'preliminary' in obj['abstract'].lower()
    assert not re.search(r'state.of.the.art|significantly|token savings',obj['abstract'],re.I)
    variants.append(obj)
    d=BASE/key;d.mkdir(exist_ok=True)
    (d/'draft.md').write_text('# Introduction\n\n'+'\n\n'.join(obj['introduction'])+'\n\n'+'\n'.join('- '+p for p in obj.get('contributions',[])),encoding='utf-8')
    (d/'abstract.md').write_text('# English Abstract\n\n'+obj['abstract'],encoding='utf-8')
(BASE/'FINAL-CONTENT.json').write_text(json.dumps(variants,ensure_ascii=False,indent=2),encoding='utf-8')

doc=Document()
s=doc.sections[0]
s.page_width,s.page_height=Inches(8.5), Inches(11)
s.top_margin,s.bottom_margin=Inches(1), Inches(1.125)
s.left_margin=s.right_margin=Inches(.8125)
for st in doc.styles:
    for b in list(st.element.iter(qn('w:pBdr'))): b.getparent().remove(b)
for name,size,bold in [('Normal',10,False),('Title',20,True),('Subtitle',11,False),('Heading 1',12,True),('Heading 2',11,True)]:
    st=doc.styles[name];st.font.name='Times New Roman';st.font.size=Pt(size);st.font.bold=bold;st.font.color.rgb=RGBColor(0,0,0)
    f=st.element.get_or_add_rPr().find(qn('w:rFonts'))
    for k in list(f.attrib):
        if 'theme' in k.lower():del f.attrib[k]
    for k,v in [('ascii','Times New Roman'),('hAnsi','Times New Roman'),('eastAsia','黑体' if bold else '宋体')]:f.set(qn('w:'+k),v)
    st.paragraph_format.line_spacing=1
    st.paragraph_format.space_after=Pt(6)
    if name.startswith('Heading'):
        st.paragraph_format.keep_with_next=True;st.paragraph_format.space_before=Pt(10)
footer=s.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
r=footer.add_run();r.font.size=Pt(9);fld=OxmlElement('w:fldSimple');fld.set(qn('w:instr'),'PAGE');r._r.addnext(fld)
def para(text,style=None):
    p=doc.add_paragraph(text,style);p.paragraph_format.widow_control=True
    if not style:p.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
    return p
def cols(sec,n):
    c=sec._sectPr.find(qn('w:cols'));c.set(qn('w:num'),str(n));c.set(qn('w:space'),'450');c.set(qn('w:equalWidth'),'1')

p=para('SAGE 摘要与引言四版本','Title');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
para('统一题目  '+TITLE,'Subtitle')
para('本文件汇集四个已安装 Skill 入口下分别撰写的英文摘要与引言。每版标明项目来源、Skill 名称及版本，正文使用相同的方法与实验事实，末尾共用参考文献。各版参照 CVPR 的跨栏标题、双栏正文、10磅 Times 字体与斜体摘要排版，供作者比较和后续修改。')
table=doc.add_table(rows=1,cols=4);table.style='Table Grid'
for c,t in zip(table.rows[0].cells,['版本','项目来源','Skill 名称','版本号']):c.text=t
for n,v in enumerate(variants,1):
    for c,t in zip(table.add_row().cells,[str(n),v['provider'],v['skill_name'],v['version']]):c.text=t
for row in table.rows:
    no=OxmlElement('w:cantSplit');row._tr.get_or_add_trPr().append(no)
    for c in row.cells:
        for p in c.paragraphs:
            p.paragraph_format.space_after=Pt(4);p.paragraph_format.space_before=Pt(4)
            for r in p.runs:r.font.size=Pt(9)
para('调用范围','Heading 1')
para('四个入口均已实际读取并应用其写作资源。scientific-writing 执行证据提纲与一致性核对；academic-paper 执行论证、正文和摘要写作流程；ml-paper-writing 执行叙事与五句摘要组织；academic-research-suite 经 ARS-Codex 路由进入 academic-paper，并应用 CARS 引言结构及写作检查。它们是同一 Codex 环境使用的流程指引，不代表四种独立模型。Academic Research Skills 与 ARS-Codex 共享上游工作流。')
para('共同证据边界','Heading 1')
para('方法从单 Solver 和空经验库开始，包含明确路线假设、条件经验与有界角色图进化。150题结果由112题在线训练、32题早期保留、6题最终保留组成，纳入严格对账的工程补测；SAGE 为86/150，基线为61/150。它们是初步混合阶段累计结果。跨任务经验增量仍待验证，候选片段检查仅建立局部可执行性。四版均不宣称完整新 Benchmark 测试、统计显著性或 Token 效率提升。')
para('使用说明','Heading 1')
para('各版英文内容属于供作者审阅的章节草稿，人工源文献核验与投稿审批未记录。摘要后保留仓库链接占位。K-Dense 技能的来源论文按其要求列入文末的写作工具说明，与方法相关工作分开。')

for n,v in enumerate(variants,1):
    section=doc.add_section(WD_SECTION_START.NEW_PAGE);cols(section,1)
    label=para(f"Version {n}  |  {v['provider']}  |  Skill: {v['skill_name']}  v{v['version']}")
    label.alignment=WD_ALIGN_PARAGRAPH.CENTER;label.paragraph_format.space_after=Pt(8)
    for r in label.runs:r.font.size=Pt(8);r.bold=True
    p=para(TITLE,'Title');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after=Pt(18)
    for r in p.runs:r.font.size=Pt(14)
    two=doc.add_section(WD_SECTION_START.CONTINUOUS);cols(two,2)
    p=para('Abstract','Heading 1');p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.space_before=Pt(0)
    p=para(v['abstract']+' Code repository: [Repository URL].')
    p.paragraph_format.space_after=Pt(12)
    for r in p.runs:r.italic=True
    para('1. Introduction','Heading 1')
    for text in v['introduction']:
        p=para(text);p.paragraph_format.first_line_indent=Inches(1/6);p.paragraph_format.space_after=Pt(0)
    if v.get('contributions'):
        if not v['introduction'][-1].rstrip().endswith('Our contributions are:'):
            para('Our contributions are:')
        for text in v['contributions']:
            p=para('• '+text);p.paragraph_format.left_indent=Inches(.10);p.paragraph_format.first_line_indent=Inches(-.10);p.paragraph_format.space_after=Pt(3)

last=doc.add_section(WD_SECTION_START.NEW_PAGE);cols(last,1)
para('共同参考文献与 Skill 来源','Title')
refs=[
'[1] Tianbao Xie et al. OSWorld: Benchmarking Multimodal Agents for Open-Ended Tasks in Real Computer Environments. 2024. https://arxiv.org/abs/2404.07972',
'[2] Qijun Han et al. VLAA-GUI: Knowing When to Stop, Recover, and Search, A Modular Framework for GUI Automation. 2026. https://arxiv.org/abs/2604.21375',
'[3] Gonzalo Gonzalez-Pumariega et al. Scaling Agents for Computer Use. 2026 revision of the 2025 preprint. https://arxiv.org/abs/2510.02250',
'[4] Noah Shinn et al. Reflexion: Language Agents with Verbal Reinforcement Learning. 2023. https://arxiv.org/abs/2303.11366',
'[5] Shengran Hu, Cong Lu, and Jeff Clune. Automated Design of Agentic Systems. 2024; revised 2025. https://arxiv.org/abs/2408.08435',
'[6] Jiayi Zhang et al. AFlow: Automating Agentic Workflow Generation. 2024; revised 2025. https://arxiv.org/abs/2410.10762']
for r in refs:para(r)
para('写作工具来源','Heading 1')
para('K-Dense 来源说明：Timothy Kassis, Vinayak Agarwal, Yuhuan He, Darshil Patel, and Aubrey M. Brueckner. Scientific Agent Skills: A Library of Procedural Knowledge for Research Agents. 2026. https://arxiv.org/abs/2609.00065。该条记录写作工具来源，不用作 SAGE 方法或效果的证据。')
for v in variants:
    p=para(f"{v['provider']} — {v['skill_name']} v{v['version']}\n本地调用入口：{v['source_path']}")
    p.alignment=WD_ALIGN_PARAGRAPH.LEFT
para('四版字数','Heading 1')
for i,v in enumerate(variants,1):para(f"版本{i}：摘要 {v['word_counts']['abstract']} 词；引言（含贡献陈述）{v['word_counts']['introduction']} 词。")
doc.core_properties.title='SAGE 摘要与引言四版本'
doc.core_properties.author='';doc.core_properties.last_modified_by=''
dest=BASE/'SAGE四套Skill摘要与引言.docx';doc.save(dest)

manifest={'scope':'four English abstract/introduction drafts','human_verification':'not_recorded','submission_ready':False,'skill_runs':[],'evidence_sources':[],'acronym_advisory_manual_review':'GUI expanded independently in each abstract/body where used. SAGE is the author-confirmed method name and is expanded at first method introduction; the acronym checker does not validate that non-initial-letter name expansion. No all-clear certification is claimed.'}
for v in variants:
    manifest['skill_runs'].append({'provider':v['provider'],'skill':v['skill_name'],'version':v['version'],'entry':v['source_path'],'entry_sha256':hashlib.sha256(Path(v['source_path']).read_bytes()).hexdigest(),'draft_file':v['key']+'.json','word_counts':v['word_counts'],'actual_steps':v['notes']})
for i,p in enumerate(['projects/ZH/additive/agent.py','projects/ZH/additive/memory.py','projects/ZH/additive/graph.py','projects/ZH/additive/evolution.py','projects/os150-final-four-20261109/CORRECTED-SCORES.json','outputs/sage-project-summary/content.txt'],1):
    fp=Path(p);manifest['evidence_sources'].append({'id':f'E{i:02}','path':str(fp.resolve()),'sha256':hashlib.sha256(fp.read_bytes()).hexdigest(),'human_verified':False})
(BASE/'INVOCATION-RECORD.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
print(dest)
for v in variants:print(v['skill_name'],v['word_counts'])
