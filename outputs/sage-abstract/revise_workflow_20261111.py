from pathlib import Path
from docx import Document
from docx.shared import Pt

root = Path(__file__).resolve().parent
doc = Document(root / 'SAGE-CVPR-Abstract-Final.docx')
abstract = (
    'Complex graphical user interface (GUI) tasks require agents to revise their plans as visual states change and actions produce unexpected outcomes. '
    'A central challenge is to determine whether an unsuccessful interaction calls for local recovery or a change of strategy, and to adapt the reasoning workflow accordingly. '
    'To address this challenge, we propose SAGE (Semantic Exploration Guided by Experience), a framework that couples experience-guided semantic exploration with adaptive agent workflows. '
    'SAGE converts screenshots into task-relevant semantic states and formulates routes with explicit hypotheses, expected progress signals, and abandonment conditions. '
    'It distills executed interactions into task-local experience annotated with applicability conditions, exceptions, and supporting interaction records. '
    'This experience helps the agent determine whether an unsuccessful action calls for local recovery or reconsideration of the current route hypothesis. '
    'To adapt the reasoning process, SAGE represents reasoning roles and their information flow as a graph. '
    'From completed training trajectories, it proposes candidate workflows by revising the graph structure, activation conditions, and information flow to adjust when planning, monitoring, and experience consolidation participate in decision-making. '
    'These candidates undergo local executability checks on matched decision contexts from recorded interactions before adoption in subsequent tasks, while the underlying language model remains fixed. '
    'SAGE provides a unified framework for adapting both solution routes and reasoning workflows through interaction experience in complex GUI environments.'
)
body = next(p for p in doc.paragraphs if 'Long-horizon graphical' in p.text)
body.clear()
run = body.add_run(abstract + ' Code repository: [Repository URL].')
run.font.name = 'Times New Roman'
run.font.size = Pt(10)
run.italic = True
out = root / 'SAGE-CVPR-Abstract-Updated.docx'
doc.save(out)
print(out.resolve())
print('Abstract words:', len(abstract.split()))
