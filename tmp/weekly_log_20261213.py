from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml import etree
from append_training_log_20261206 import WEEK as old_week, XML, clone, replace_run
import table_training_experiments_20261206 as tables

src = Path("C:/Users/54177/Desktop/中级实训日志.docx")
dest = Path(__file__).parent / "training-log-20261213"
dest.mkdir(exist_ok=True)
week = "2026 年 12 月 7 日至 12 月 13 日"
paragraphs = [
    "这周我们把 LongCLI 的第一项贡献定为“基于结构化上下文的语义探索”。上周做 Evidence Delta 时，我们主要关心怎样少传重复的终端输出。这周回看解题轨迹时，有两段同样长的记录让我印象很深。在一道仿真题里，智能体用了 12 步来回读两页源码，一次测速都没做。在另一道模型恢复题里，同样是 12 步，它已经在同一份数据上做了两次评估，第二次的误差更小。前者需要停下来检查思路，后者值得继续尝试。要区分这两种情况，得知道当前这条路线想验证什么。",
    "围绕这个问题，我们把任务目标、工作区状态、当前路线和备选路线、终端反馈、待验证事项及剩余预算整理成结构化上下文。每条路线都写清楚解题假设、预期进展和放弃条件，并把命令的实际结果关联到当时的路线。这样，规划器在比较几种解法时，就能根据新结果判断该沿哪条路线深入，什么时候需要换路，哪些旧思路值得重新考虑。",
    "第二项贡献开始围绕 Harness 的语义探索策略做自进化。早期对照中，Delta2 比 Delta 多做对了 1 道题，但逐条检查后发现，31 次规划都没有调用新增的路线提案和比较功能。这让我意识到，除了看最终成绩，还要追踪策略在哪一步改变了解题过程。v5 尝试在连续 3 次或 5 次重复读取旧内容时请规划器复核。到 v6，我们开始让系统根据历史轨迹修改探索规则，用同题对照筛选改动，保留有效规则供后续任务使用。周日晚已启动首轮验证。",
    "主实验方案已经确定。我们计划用 Gemini、Claude、GPT、DeepSeek 和 Qwen 五个模型系列，分别在 AppWorld、Terminal-Bench 2.1、LongCLI-Bench、SWE-bench Verified 和 SWE-bench Pro 上评测。每组统一题目、模型配置和单题预算，将我们的方法与 DSH、Recuris、TACO、RE-TRAC、LATS 和 Reflexion 对照。除官方通过率和平均每题的 Token 用量外，还会单独比较各方法共同做对的题，看看完成同样的任务需要多少开销。",
    "周末搭好了英文论文的框架，引言从两段同为 12 步的轨迹写起，方法部分接着说明智能体怎样利用上下文选择路线，以及怎样从过去的任务中改进选择。实验部分列出了主结果表和消融方案，其中一组会保持复核次数相同，只改变复核时机，用来检验上下文判断的作用。随后补入论文的图 2 把两项贡献画在了一起，展示了单题内规划器与求解器如何协作，以及跨任务的反馈如何用于修改探索策略。",
]
tables.ROWS = (
    ("评测批次", "方法版本", "做题情况"),
    ("DeepSeek Flash 对照", "Delta", "3 / 7 通过"),
    ("", "Delta2", "3 / 7 通过"),
    ("", "Recuris", "1 / 7 通过"),
    ("GPT-6.2-Sol 30 题", "Delta", "19 / 29 通过"),
    ("", "Recuris", "17 / 29 通过"),
    ("GPT-6.2-Sol 8 题", "Delta", "6 / 7 通过"),
    ("", "Delta2", "7 / 7 通过"),
    ("同一进度分叉续做", "沿原路线继续", "2 / 7 通过"),
    ("", "立即复核路线", "4 / 7 通过"),
    ("关闭 Monitor 后对照", "固定策略", "6 / 7 通过（18 时 47 分）"),
    ("", "初版自进化策略", "4 / 7 通过（18 时 47 分）"),
    ("v4 整题开发测试", "Delta2 固定 v2", "2 / 3 通过"),
    ("", "Delta2 v4", "3 / 3 通过"),
    ("v5 开发测试", "Delta2 固定 v2", "2 / 3 通过（23 时 30 分）"),
    ("", "v5 重复读 3 次后复核", "3 / 3 通过（23 时 30 分）"),
    ("", "v5 重复读 5 次后复核", "3 / 3 通过（23 时 30 分）"),
    ("v6 首轮开发测试", "固定策略与 v6 候选", "各 6 题，已启动"),
)
roles = {
    "李泽昊": "负责确定两项贡献的研究思路，修改语义探索策略，设计主实验，搭建论文框架并绘制图 2。",
    "霍彦凯": "负责 CLI 对照实验的部署、运行和故障排查，整理官方评分与 Token 用量。",
    "鲁天昱": "负责核对基线配置与配对题单，协助整理各版本的同题结果。",
}

original = src.read_bytes()
assert sha256(original).hexdigest() == "9d56cd91f08a1f98b3072b7fe0b709eb30678ad53a6b0647c339b00bbd0aa97d"
doc = Document(BytesIO(original))
body = doc.element.body
start = body.index(next(p._p for p in doc.paragraphs if p.text == old_week))
template = list(body)[start:-1]
assert [t.tag.split("}")[-1] for t in template] == ["p"]*7 + ["tbl","p","p","p","tbl"]
assert not any(p.text == week for p in doc.paragraphs)
def copied(index, value=None):
    element = clone(template[index])
    if value is not None:
        replace_run(Paragraph(element, doc._body), value)
    return element

staged = [copied(0, week), copied(1)] + [copied(2, value) for value in paragraphs]
record = tables.make_table(doc)
body.remove(record._tbl)
roles_table = Table(copied(-1), doc._body)
for row in roles_table.rows[1:]:
    name, content = row.cells
    replace_run(content.paragraphs[0], roles[name.text])
staged += [copied(6, "实验记录（Terminal-Bench 2.0 各组共同出分题目）"), record._tbl, copied(8), copied(9), copied(10), roles_table._tbl]
for element in staged:
    body.insert(len(body)-1,element)
target = dest / src.name
payload = etree.tostring(doc.element, encoding="UTF-8", xml_declaration=True, standalone=True)
with ZipFile(BytesIO(original)) as source, ZipFile(target, "w") as output:
    for entry in source.infolist():
        output.writestr(entry, payload if entry.filename == XML else source.read(entry))
with ZipFile(BytesIO(original)) as source, ZipFile(target) as output:
    assert output.testzip() is None and source.namelist() == output.namelist()
    assert all(source.read(k)==output.read(k) for k in source.namelist() if k!=XML)
old = Document(BytesIO(original))
new = Document(target)
before = [etree.tostring(x) for x in old.element.body]
after = [etree.tostring(x) for x in new.element.body]
assert before == after[:len(before)-1] + after[-1:]
assert len(after)-len(before)==len(staged)
assert [p.text for p in new.paragraphs[len(old.paragraphs):]] == [week, "进度", *paragraphs, "实验记录（Terminal-Bench 2.0 各组共同出分题目）", "", "人员分工", ""]
def cells(table):
    return tuple(tuple(c.text for c in r.cells) for r in table.rows)
assert cells(new.tables[-2]) == tables.ROWS
assert cells(new.tables[-1]) == (("成员", "分工"), *roles.items())
assert all(x not in "".join(paragraphs) for x in ("不是","而是","；","："))
print("Verified", len(before)-1,"prior elements,",len(tables.ROWS)-1,"experiment rows.")
print("source",sha256(original).hexdigest(),"output",sha256(target.read_bytes()).hexdigest())
