from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from lxml import etree

from add_training_experiment_records_20261206 import RECORDS, WEEK, XML


ROWS = (
    ("评测批次", "方法版本", "做题情况"),
    ("CLI · 8 题早期对照", "HLD V7", "4 / 8 通过"),
    ("", "HLD v8", "3 / 7 通过，1 题未出分"),
    ("CLI · 提交复核", "HLD V7（历史对照）", "14 / 18 通过"),
    ("", "HLD V7 提交复核版", "12 / 18 通过，另 1 题预检超时"),
    ("CLI · 25 题同题对照", "HLD V7（历史对照）", "19 / 25 通过"),
    ("", "HLD V7 迭代母版", "18 / 25 通过"),
    ("CLI · 8 题候选筛选", "HLD V7 迭代母版", "5 / 8 通过"),
    ("", "HLD V7 轨迹修复候选", "4 / 8 通过，未采用"),
    ("CLI · 14 题同接口对照", "HLD V7", "13 / 14 通过"),
    ("", "Evidence Delta", "13 / 14 通过"),
    ("CLI · 32 题阶段汇总", "Evidence Delta（两版汇总）", "29 / 32 通过"),
    ("", "HLD V7（历史对照）", "28 / 32 通过"),
    ("", "Recuris（历史对照）", "26 / 32 通过"),
    ("CLI · 新 36 题对照", "Evidence Delta、Recuris", "各 36 题，周末已启动"),
    ("GUI · 66 题冻结评测", "SAGE v4", "36 / 66 满分"),
    ("", "SAGE v8", "31 / 66 满分"),
    ("GUI · v9 与 v10 同题", "SAGE v9", "16 / 28 满分，2 题未出分"),
    ("", "SAGE v10", "16 / 28 满分，2 题未出分"),
    ("GUI · v11 与 v4 同题", "SAGE v4", "18 / 30 满分"),
    ("", "SAGE v11", "16 / 30 满分"),
    ("GUI · v11 与 VLAA 同题", "SAGE v11", "15 / 27 满分"),
    ("", "VLAA-GUI", "21 / 27 满分，另 3 题未出分"),
)


def property_element(parent, name, **attrs):
    node = OxmlElement(f"w:{name}")
    for key, value in attrs.items():
        node.set(qn(f"w:{key}"), str(value))
    parent.append(node)


def make_table(doc):
    table = doc.add_table(rows=len(ROWS), cols=3)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    widths = [Cm(n) for n in (5.25, 5.4, 5.8)]
    section = doc.sections[-1]
    assert sum(widths) < section.page_width - section.left_margin - section.right_margin
    for column, width in zip(table.columns, widths):
        column.width = width
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        property_element(borders, side, val="single", color="D9D9D9", sz=4)
    tbl_pr.insert_element_before(borders, "w:tblLayout")
    margins = OxmlElement("w:tblCellMar")
    for side, number in (("top", 48), ("left", 100), ("bottom", 48), ("right", 100)):
        property_element(margins, side, w=number, type="dxa")
    tbl_pr.insert_element_before(margins, "w:tblLook")
    for i, (row, contents) in enumerate(zip(table.rows, ROWS)):
        tr_pr = row._tr.get_or_add_trPr()
        property_element(tr_pr, "cantSplit")
        if i == 0:
            property_element(tr_pr, "tblHeader")
        next_in_group = i + 1 < len(ROWS) and not ROWS[i + 1][0]
        for j, (cell, content) in enumerate(zip(row.cells, contents)):
            cell.width = widths[j]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            paragraph = cell.paragraphs[0]
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            fmt = paragraph.paragraph_format
            fmt.space_before = Pt(0)
            fmt.space_after = Pt(0)
            fmt.line_spacing = 1.05
            fmt.keep_with_next = i == 0 or next_in_group
            run = paragraph.add_run(content)
            run.font.name = "宋体"
            run._r.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
            run.font.size = Pt(11)
            run.font.color.rgb = RGBColor(0, 0, 0)
            run.bold = i == 0 or (j == 0 and bool(content))
            if i == 0:
                shading = OxmlElement("w:shd")
                shading.set(qn("w:fill"), "EDEDED")
                cell._tc.tcPr.insert_element_before(shading, "w:vAlign")
    return table


def build(source, target):
    original = source.read_bytes()
    doc = Document(BytesIO(original))
    body = doc.element.body
    p_by_node = {p._p: p.text for p in doc.paragraphs}
    week_start = next(i for i, node in enumerate(body) if p_by_node.get(node) == WEEK)
    title = next(i for i, node in enumerate(body) if i > week_start and p_by_node.get(node) == RECORDS[0])
    stop = title + len(RECORDS)
    assert tuple(p_by_node.get(body[i]) for i in range(title, stop)) == RECORDS
    keep = [etree.tostring(node) for i, node in enumerate(body) if not title < i < stop]
    for node in list(body)[title + 1:stop]:
        body.remove(node)
    table = make_table(doc)
    body.insert(title + 1, table._tbl)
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
    verified_table = next(t for t in verified.tables if t._tbl is nodes[title + 1])
    assert tuple(tuple(c.text for c in row.cells) for row in verified_table.rows) == ROWS
    assert [etree.tostring(n) for i, n in enumerate(nodes) if i != title + 1] == keep
    print("source", sha256(original).hexdigest())
    print("output", sha256(target.read_bytes()).hexdigest())
    print("data rows", len(ROWS) - 1)


if __name__ == "__main__":
    build(*(Path(arg) for arg in sys.argv[1:]))
