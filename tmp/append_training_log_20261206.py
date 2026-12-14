from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml import etree


PREVIOUS_WEEK = "2026 年 11 月 23 日至 11 月 29 日"
WEEK = "2026 年 11 月 30 日至 12 月 6 日"
BODY = (
    "本周和老师讨论了后续研究方向。此前在计算机视觉（CV）方向做了多轮桌面 GUI 智能体实验，但几次改动还没有形成稳定的优势，现有结果也难以讲清楚改进主要来自哪里。周末的同题对照中，SAGE v11 在 30 题上拿到 16 道满分，v4 为 18 道。在与 VLAA-GUI 都有评分的 27 题上，两组分别拿到 15 道和 21 道满分。结合讨论，我们决定把研究重心转回此前的命令行（CLI）智能体，沿着 LongCLI 项目继续研究长程任务中的重复探索和交付核验。",
    "回到 CLI 后，我们重新梳理 HLD V7 和 Recuris 的历史对照。结合近期与 GPT 的讨论，逐题回看任务要求、模型判断、终端命令和官方评分，查找智能体从哪一步开始偏离目标。比如，光线追踪题有一版长期停在重复分析，留给实际实现和验证的机会太少。围绕这些失败反复修改停滞提醒、证据引用和提交核验，并用同题结果决定是否保留改动。其中一轮候选在 8 题上通过 4 道，低于母版的 5 道，随后从母版继续迭代。",
    "针对长任务里反复传入相同终端输出的问题，在 HLD 母版上实现了 Evidence Delta。新证据首次出现时提供正文，后续用编号引用，需要细节时再取回原始回执。用 25 道历史题的真实轨迹回放后，按原决策顺序重算的求解器输入 Token 约减少 68.5%。这个结果说明重复输入有较大的压缩空间，实际解题时还需观察证据取回、换路和最终评分是否受影响。",
    "周末启动 Evidence Delta 与 Recuris 的 36 道 Terminal-Bench 2 同题对照，统一模型、单题预算和官方评分。开跑后根据日志排查了输出截断、环境依赖和评分预检问题，保留各次尝试的轨迹与用量。后续将根据完整的同题成绩和 Token 记录，判断证据压缩能否在维持解题质量的同时降低整题开销。",
)
ROLES = {
    "李泽昊": "负责与老师讨论研究方向，梳理 LongCLI 历史轨迹，推进 HLD 方案迭代与 Evidence Delta 验证。",
    "霍彦凯": "负责 CLI 评测环境、对照批次运行和故障排查，整理评分与 Token 记录。",
    "鲁天昱": "负责核对 Recuris 等对照配置和历史实验材料，协助整理同题结果。",
}
XML = "word/document.xml"


def clone(node):
    result = deepcopy(node)
    for child in result.iter():
        for attribute in ("w14:paraId", "w14:textId"):
            child.attrib.pop(qn(attribute), None)
    return result


def replace_run(paragraph, value):
    if len(paragraph.runs) != 1:
        raise ValueError("Expected a single formatted run in the source template")
    paragraph.runs[0].text = value


def verify(original, updated, additions_count):
    with ZipFile(BytesIO(original)) as source, ZipFile(BytesIO(updated)) as result:
        assert result.testzip() is None
        assert source.namelist() == result.namelist()
        assert all(source.read(name) == result.read(name) for name in source.namelist() if name != XML)
    old_doc = Document(BytesIO(original))
    new_doc = Document(BytesIO(updated))
    before, after = list(old_doc.element.body), list(new_doc.element.body)
    assert len(after) == len(before) + additions_count
    assert [etree.tostring(node) for node in before[:-1]] == [
        etree.tostring(node) for node in after[: len(before) - 1]
    ]
    assert etree.tostring(before[-1]) == etree.tostring(after[-1])
    assert [p.text for p in new_doc.paragraphs].count(WEEK) == 1
    assert [p.text for p in new_doc.paragraphs if p.text in BODY] == list(BODY)
    assert [[cell.text for cell in row.cells] for row in new_doc.tables[-1].rows] == [
        ["成员", "分工"], *[[name, role] for name, role in ROLES.items()]
    ]


def build(source, output):
    original = source.read_bytes()
    doc = Document(BytesIO(original))
    starts = [p for p in doc.paragraphs if p.text == PREVIOUS_WEEK]
    if len(starts) != 1 or any(p.text == WEEK for p in doc.paragraphs):
        raise ValueError("Unexpected or duplicate week")
    body = doc.element.body
    start = body.index(starts[0]._p)
    template = list(body)[start : start + 10]
    assert [node.tag.rsplit("}", 1)[-1] for node in template] == ["p"] * 9 + ["tbl"]
    updated = [clone(node) for node in template]
    for i, value in {0: WEEK, **dict(enumerate(BODY, start=2))}.items():
        replace_run(Paragraph(updated[i], doc._body), value)
    Paragraph(updated[8], doc._body).paragraph_format.keep_with_next = True
    table = Table(updated[9], doc._body)
    for row in table.rows[1:]:
        name, description = row.cells
        replace_run(description.paragraphs[0], ROLES[name.text])
    for row in table.rows[:-1]:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.keep_with_next = True
    for node in updated:
        body.insert(len(body) - 1, node)
    output.parent.mkdir(parents=True, exist_ok=True)
    document_xml = etree.tostring(doc.element, encoding="UTF-8", xml_declaration=True, standalone=True)
    with ZipFile(BytesIO(original)) as src, ZipFile(output, "w") as copy:
        for entry in src.infolist():
            copy.writestr(entry, document_xml if entry.filename == XML else src.read(entry))
    verify(original, output.read_bytes(), len(updated))
    print("source", sha256(original).hexdigest())
    print("output", sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    build(*(Path(arg) for arg in sys.argv[1:]))
