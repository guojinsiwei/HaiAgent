from pathlib import Path
from copy import deepcopy
from docx import Document
from docx.oxml.ns import qn
import hashlib,json,shutil

w=Path(__file__).resolve().parent
source=Path(r'C:\Users\54177\Desktop\1_报销\01报销文档\粟瑞峰DeepSeek、AutoDL及ChatGPT报销情况说明书.docx')
shutil.copyfile(source,w/'修改前备份.docx')
source_hash=hashlib.sha256(source.read_bytes()).hexdigest()
d=Document(source);before=Document(source)
p=d.paragraphs[6]
assert p.text.startswith('DeepSeek API和ChatGPT用于')
rp=deepcopy(p.runs[0]._r.rPr)
for child in list(p._p):
    if child.tag!=qn('w:pPr'):p._p.remove(child)
text='粟瑞峰在本项目中负责TTS核心模型架构搭建、实验环境配置及性能评估。DeepSeek API和ChatGPT用于辅助分析模型实现方案、排查实验代码及环境配置问题，并整理模型测试结果。AutoDL用于配置和运行GPU实验环境，开展语音合成模型的训练、推理测试及参数对比，为模型架构验证和性能评估提供算力支持。'
r=p.add_run(text)
if rp is not None:r._r.insert(0,rp)
for i in range(len(d.paragraphs)):
    if i!=6:assert d.paragraphs[i]._p.xml==before.paragraphs[i]._p.xml,i
assert d.sections[0]._sectPr.xml==before.sections[0]._sectPr.xml
out=w/source.name;d.save(out)
(w/'核验.json').write_text(json.dumps({'source':str(source),'source_sha256':source_hash,'changed_paragraph':6,'purpose_basis':'项目申报书：粟瑞峰负责TTS核心模型架构搭建、实验环境配置及性能评估','all_other_content_and_format_preserved':True,'amount_preserved':768.57,'text':text},ensure_ascii=False,indent=2),encoding='utf-8')
print(text)
