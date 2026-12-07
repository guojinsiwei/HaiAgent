from pathlib import Path
import json,collections,csv
from decimal import Decimal,ROUND_HALF_UP
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from task_descriptions import SWE,OTHER,TERMINAL

base=Path(__file__).with_name('build_doc.py').read_text(encoding='utf8')
exec(base.split('hp=sec.header')[0])
doc=Document(OUT/'DeepSeek官方调用任务分类汇总.docx')
summary=json.loads((HERE/'official_category_summary.json').read_text(encoding='utf8'))
runs=json.loads((HERE/'official_task_runs.json').read_text(encoding='utf8'))
API='https://api.deepseek.com/chat/completions'
# The endpoint is shared. Keep the model names recorded by responses or batch protocols.
def run_models(r):
    if r['models']:return r['models']
    if r['source'].startswith('BestFGS_work'):return ['未记载']
    # Missing response-model fields in these batches are resolved from their frozen protocols.
    if r['source'].startswith('实验日志') or r['source'].startswith('experiment_records\\longcli-'):
        return ['deepseek-flash']
    raise ValueError(('model evidence requires review',r['source']))

api_note=doc.tables[0].rows[-1].cells[0].paragraphs[0]
font(api_note.add_run('\n调用接口：POST '+API+'。具体调用模型列在逐题明细表中；“未记载”表示早期运行记录未保存模型名称。'),'宋体',9)
known={**OTHER,**TERMINAL,**{k:(k,v) for k,v in SWE.items()}}
bytask=collections.defaultdict(list)
for r in runs:bytask[r['task']].append(r)
assert set(bytask)==set(known),(set(bytask)-set(known),set(known)-set(bytask))

def rounded(n):return f'{Decimal(str(n)).quantize(Decimal("1"),rounding=ROUND_HALF_UP):,}'
def url(task,rs):
    if task in SWE:
        repo,n=task.rsplit('-',1);return 'https://github.com/'+repo.replace('__','/')+'/pull/'+n
    if task in TERMINAL:return 'https://github.com/harbor-framework/terminal-bench-2/blob/main/'+task.split('/')[-1]+'/instruction.md'
    if task.startswith(('61810_','cmu15_445_','cs61_','ap1400_')):return 'https://github.com/finyorko/longcli-bench/tree/main/tasks_long_cli/'+task
    if task in ['asana001','asset001']:return 'https://github.com/xlang-ai/Spider2/tree/main/spider2-dbt/examples/'+task
    # The retained record contains the exact task identity, inputs and artifacts.
    if task in ['path','dependency','shape']:return str((ROOT/'releases/memory-injection-v8/evidence/live-memory-reviewed-bMpgaM/summary.json').resolve())
    return 'https://zli12321.github.io/LHTB/'

taskstats=[]
for task,rs in bytask.items():
    inp=sum(r['usage']['prompt_tokens'] for r in rs);outp=sum(r['usage']['completion_tokens'] for r in rs)
    name,desc=known[task]
    model_names=sorted({m for r in rs for m in run_models(r)},key=lambda m:(m=='未记载',m))
    taskstats.append(dict(task=task,name=name,description=desc,category=rs[0]['category'],runs=len(rs),input_tokens=inp,output_tokens=outp,total_tokens=inp+outp,average_per_run=(inp+outp)/len(rs),url=url(task,rs),models=model_names,api=API))
for g in summary['groups']:
    these=[r for r in taskstats if r['category']==g['category']]
    for k in ['runs','input_tokens','output_tokens','total_tokens']:assert sum(r[k] for r in these)==g[k],(g['category'],k)
assert len(taskstats)==188 and sum(r['runs'] for r in taskstats)==658
assert sum(r['total_tokens'] for r in taskstats)==2557092147

def link(para,label,target,size=9):
    h=OxmlElement('w:hyperlink');h.set(qn('r:id'),para.part.relate_to(target,RT.HYPERLINK,is_external=True))
    r=OxmlElement('w:r');props=OxmlElement('w:rPr');rf=OxmlElement('w:rFonts')
    for a in ['ascii','hAnsi','eastAsia','cs']:rf.set(qn('w:'+a),'宋体')
    props.append(rf)
    for name,attrs in [('color',{'val':'000000'}),('sz',{'val':str(int(size*2))}),('u',{'val':'single'})]:
        e=OxmlElement('w:'+name)
        for k,v in attrs.items():e.set(qn('w:'+k),v)
        props.append(e)
    r.append(props);txt=OxmlElement('w:t');txt.text=label;r.append(txt);h.append(r);para._p.append(h)

# Preserve the original summary table as page 1, then append the full task ledger.
doc.add_page_break()
table_rows=[];rowmeta=[];ordered=[]
for group in summary['groups']:
    extra=''
    if group['category']=='软件仓库缺陷修复':extra=' 各题输入为问题说明、相关源码与测试反馈，输出为代码补丁、验证脚本和回归测试。'
    band=f'{group["category"]}  {group["unique_tasks"]} 题  {group["runs"]} 次运行  累计 {num(group["total_tokens"])} Tokens'+extra
    table_rows.append([band,'','','','','','','']);rowmeta.append(('band',group))
    these=sorted((r for r in taskstats if r['category']==group['category']),key=lambda r:-r['total_tokens'])
    for r in these:
        ordered.append(r)
        table_rows.append(['',r['description'],'\n'.join(r['models']),str(r['runs']),num(r['input_tokens']),num(r['output_tokens']),num(r['total_tokens']),rounded(r['average_per_run'])]);rowmeta.append(('task',r))
table_rows.append(['全部任务合计','188 道不同任务，共658次有用量记录的实际运行。','DeepSeek 官方','658',num(summary['total']['input_tokens']),num(summary['total']['output_tokens']),num(summary['total']['total_tokens']),rounded(summary['total']['average_per_run'])]);rowmeta.append(('total',None))
t=table(['任务名称与链接','具体任务及输入输出','调用模型','运行\n次数','输入 Tokens\n含缓存','输出 Tokens','累计 Tokens','平均每次\nTokens'],table_rows,[4.6,7.5,2.7,1.3,2.9,2.6,2.9,2.8],9.5)
for row,(kind,r) in zip(t.rows[1:],rowmeta):
    if kind=='band':
        c=row.cells[0].merge(row.cells[-1]);p=c.paragraphs[0]
        for extra in list(c.paragraphs[1:]):extra._element.getparent().remove(extra._element)
        for run in p.runs:font(run,'黑体',10)
        p.paragraph_format.keep_with_next=True;p.paragraph_format.line_spacing=Pt(14)
        sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'F0F0F0');c._tc.get_or_add_tcPr().append(sh)
        continue
    if kind=='task':
        p=row.cells[0].paragraphs[0]
        label=r['task'] if r['task'] in SWE else r['name']+'\n'+r['task'].split('/')[-1]
        font(p.add_run(label),'宋体',9.5)
        p.add_run('\n');link(p,'任务说明' if r['task'] not in SWE else '原始问题与修复',r['url'])
    for j,c in enumerate(row.cells):
        for p in c.paragraphs:
            p.alignment=WD_ALIGN_PARAGRAPH.LEFT if j<2 else WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.line_spacing=Pt(13)
            if j==2:
                for run in p.runs:font(run,'宋体',9)
            if kind=='total':
                for run in p.runs:run.bold=True

# Page numbers help locate individual tasks in the full ledger.
for sec in doc.sections:
    f=sec.footer.paragraphs[0];f.alignment=WD_ALIGN_PARAGRAPH.CENTER
    font(f.add_run('第 '),'宋体',9)
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');f._p.append(field)
    font(f.add_run(' 页'),'宋体',9)
for part in doc.part.package.parts:
    if hasattr(part,'element'):
        for c in part.element.iter(qn('w:color')):c.attrib.clear();c.set(qn('w:val'),'000000')
        for b in list(part.element.iter(qn('w:pBdr'))):b.getparent().remove(b)
doc.core_properties.title='DeepSeek 官方调用任务汇总及逐题明细'
path=OUT/'DeepSeek官方任务汇总及逐题明细_API标注版.docx';doc.save(path)
(HERE/'official_task_detail.json').write_text(json.dumps(ordered,ensure_ascii=False,indent=2),encoding='utf8')
with (HERE/'official_task_detail.csv').open('w',encoding='utf-8-sig',newline='') as f:
    wr=csv.DictWriter(f,fieldnames=list(ordered[0]));wr.writeheader();wr.writerows(ordered)
print(path)
print('task_rows',len(ordered),'runs',sum(r['runs'] for r in ordered),'tokens',sum(r['total_tokens'] for r in ordered))
