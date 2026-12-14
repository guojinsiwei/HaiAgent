from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from docx.text.paragraph import Paragraph
from lxml import etree

from append_training_log_20261206 import WEEK, XML, clone, replace_run


RECORDS = (
    "实验记录",
    "HLD 的 25 道同题复盘中，迭代后的母版通过 18 道，历史 V7 通过 19 道，已知总用量分别为 2.14 亿和 2.89 亿 Token，两组各有 2 次请求缺少用量。用这 25 道题的历史轨迹回放 Evidence Delta，共复算 2,519 次求解决策，求解器输入从约 1.72 亿降至 5,413 万 Token，降幅为 68.5%。回放沿用原来的动作和结果，衡量的是输入压缩幅度。",
    "在线对照中，Evidence Delta 与 HLD V7 使用同一模型接口测试 14 道同题，两组各通过 13 道。在其中共同通过的 12 道题上，Evidence Delta 的已知总用量约为 3,565 万 Token，V7 约为 7,509 万，下降 52.5%。用量包含输入、输出和缓存读写。",
    "12 月 6 日晚的一次阶段汇总覆盖 32 道已出分同题。Evidence Delta、历史 HLD 和历史 Recuris 分别通过 29、28 和 26 道，已知总用量分别约为 7,769 万、3.18 亿和 6,440 万 Token。该汇总使用两版 Evidence Delta 的结果，每题取一次成绩，原先被替换的尝试费用另有记录。与 Recuris 相比，Evidence Delta 当时多通过 3 道，已知总用量约多 21%，还需要本周启动的 36 题同配置对照来检验。",
)


def build(source, target):
    original = source.read_bytes()
    doc = Document(BytesIO(original))
    body = doc.element.body
    starts = [paragraph for paragraph in doc.paragraphs if paragraph.text == WEEK]
    assert len(starts) == 1
    start = body.index(starts[0]._p)
    previous = [etree.tostring(node) for node in body]
    assert [Paragraph(body[start + i], doc._body).text for i in (1, 6, 7)] == ["进度", "", "人员分工"]
    assert Paragraph(body[start + 5], doc._body).text.startswith("周末启动 Evidence Delta")
    add_at = start + 6
    for offset, value in enumerate(RECORDS):
        node = clone(body[start + (1 if offset == 0 else 2)])
        paragraph = Paragraph(node, doc._body)
        replace_run(paragraph, value)
        paragraph.paragraph_format.keep_together = True
        body.insert(add_at + offset, node)

    payload = etree.tostring(doc.element, encoding="UTF-8", xml_declaration=True, standalone=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(BytesIO(original)) as old_zip, ZipFile(target, "w") as new_zip:
        for entry in old_zip.infolist():
            new_zip.writestr(entry, payload if entry.filename == XML else old_zip.read(entry))
    with ZipFile(BytesIO(original)) as old_zip, ZipFile(target) as new_zip:
        assert new_zip.testzip() is None
        assert old_zip.namelist() == new_zip.namelist()
        assert all(old_zip.read(name) == new_zip.read(name) for name in old_zip.namelist() if name != XML)
    verified = Document(target)
    nodes = list(verified.element.body)
    assert tuple(Paragraph(node, verified._body).text for node in nodes[add_at:add_at + len(RECORDS)]) == RECORDS
    assert [etree.tostring(node) for node in nodes[:add_at] + nodes[add_at + len(RECORDS):]] == previous
    print("source", sha256(original).hexdigest())
    print("output", sha256(target.read_bytes()).hexdigest())


if __name__ == "__main__":
    build(*(Path(arg) for arg in sys.argv[1:]))
