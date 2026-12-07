from pathlib import Path
from docx import Document
from docx.shared import Pt

root = Path(__file__).resolve().parent
text = ('Long-horizon graphical user interface (GUI) tasks require agents to revise their plans as visual states change and actions produce unexpected outcomes. '
'Action-level exploration can diversify interactions while repeatedly following an ineffective strategy, and fixed reasoning workflows limit adaptation to execution feedback. '
'We propose SAGE (Semantic Exploration Guided by Experience), a framework that couples experience-guided semantic exploration with adaptive agent workflows. '
'SAGE converts screenshots into task-relevant semantic states and formulates routes with explicit hypotheses, expected progress signals, and abandonment conditions. '
'It distills executed interactions into task-local experience with applicability conditions, helping the agent distinguish recoverable action errors from failing route assumptions and guide subsequent attempts. '
'To adapt the reasoning process, SAGE represents reasoning roles and their information flow as a graph, whose structure and activation conditions evolve from completed training trajectories. '
'This allows the workflow to adjust when planning, monitoring, and experience consolidation participate in decision-making. '
'Candidate workflows undergo local executability checks on matched contexts from recorded interactions before adoption in subsequent tasks, while the underlying language model remains fixed. '
'Preliminary evaluations on GUI tasks show promising task-completion performance.')
doc = Document(root / 'SAGE-CVPR-Abstract.docx')
body = next(p for p in doc.paragraphs if p.text.startswith('Complex graphical'))
body.clear()
run = body.add_run(text + ' Code repository: [Repository URL].')
run.italic = True
run.font.name = 'Times New Roman'
run.font.size = Pt(10)
dest = root / 'SAGE-CVPR-Abstract-Revised.docx'
doc.save(dest)
assert len(doc.sections) == 2
assert '57.3%' not in '\n'.join(p.text for p in doc.paragraphs)
assert len(text.split()) < 200
print(dest)
print('Abstract words:', len(text.split()))
