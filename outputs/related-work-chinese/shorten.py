from pathlib import Path
p=Path(__file__).resolve().parent
s=(p/'build.py').read_text(encoding='utf8')
sections=[('测试时搜索与失败恢复',[
'测试时搜索通过增加候选动作或完整轨迹扩展GUI智能体的求解空间。Agent S3相关研究使用行为叙事比较多次执行并选择结果[1]，动作树搜索则依据环境观察与价值估计扩展动作前缀[2]。在单条轨迹内部，Agent S3通过反思利用执行历史，VLAA-GUI结合完成验证和循环检测推动策略调整[3]。这些方法为利用反馈改进执行提供了基础。本文关注同一次执行中失败证据如何改变求解路线：将路线前提、预期进展和放弃条件显式关联，使智能体能够根据界面变化判断应修复局部操作、补充观察，还是切换路线。']),
('题内经验与跨任务记忆',[
'经验利用涵盖轨迹反思、案例检索和操作流程复用。Reflexion将评价反馈总结为供后续尝试使用的语言反思[4]；早期Agent S通过整题及子任务经验支持规划与执行[5]；AWM从历史轨迹中归纳可复用流程[6]。ExpSeek进一步利用步级生成熵触发经验指导，强调执行过程中的介入时机[7]。本文依据环境反馈，将本题交互提炼为包含适用条件、结论、例外和来源步骤的经验，并在后续决策中复核其适用性。Agent S3和VLAA-GUI的任务内反思构成直接比较对象，早期Agent S的跨任务检索与S3的当前轨迹反思则分别讨论。']),
('工作流优化与自进化',[
'ADAS利用设计档案与评价反馈，通过代码生成新的智能体[8]；AFlow以蒙特卡洛树搜索探索代码表示的工作流，并根据执行反馈修改候选[9]；GPTSwarm将智能体表示为计算图，优化节点提示和信息连接[10]。本文采用可执行角色图，将GUI执行状态纳入角色激活条件，并利用已完成训练轨迹修订节点、连接和触发条件。候选与父图在相同的历史决策输入上接受局部可执行性检查，后续完整任务用于评估成功率与成本。由此，本文考察环境反馈如何同时支持题内路线调整与题后工作流更新。'])]
start=s.index('sections=[');end=s.index('for title,paras in sections:',start)
s=s[:start]+'sections='+repr(sections)+'\n'+s[end:]
s=s.replace("doc.add_heading('参考文献',level=1)","doc.add_page_break();doc.add_heading('参考文献',level=1)")
s=s.replace("OUT/'相关工作_中文稿.docx'","OUT/'相关工作_精简版.docx'")
s=s.replace("doc.core_properties.title='相关工作中文稿'","doc.core_properties.title='相关工作精简版'")
exec(compile(s,str(p/'build_short.py'),'exec'),{'__file__':str(p/'build_short.py'),'__name__':'__main__'})
