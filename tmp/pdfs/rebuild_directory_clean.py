from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas


OUTPUT = Path(
    r"C:\Users\54177\Documents\ChatGPT\mcts\output\pdf\大创报销_仅保留API相关\1-1_大创项目报销目录_仅保留API等费用.pdf"
)


def center_lines(c, lines, x0, y0, x1, y1, font="SimSun", size=8.5, leading=None):
    if isinstance(lines, str):
        lines = lines.split("\n")
    leading = leading or size * 1.35
    total = leading * (len(lines) - 1)
    base = (y0 + y1) / 2 + total / 2 - size * 0.32
    c.setFont(font, size)
    for i, line in enumerate(lines):
        c.drawCentredString((x0 + x1) / 2, base - i * leading, line)


def draw_cell(c, x0, y0, x1, y1, text="", font="SimSun", size=8.5, leading=None):
    c.rect(x0, y0, x1 - x0, y1 - y0, stroke=1, fill=0)
    if text:
        center_lines(c, text, x0, y0, x1, y1, font, size, leading)


def main():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    pdfmetrics.registerFont(TTFont("SimSun", r"C:\Windows\Fonts\simsun.ttc"))
    pdfmetrics.registerFont(TTFont("SimHei", r"C:\Windows\Fonts\simhei.ttf"))

    page_w, page_h = landscape(A4)
    c = canvas.Canvas(str(OUTPUT), pagesize=(page_w, page_h))
    c.setTitle("2026大创报销目录")
    c.setLineWidth(0.75)

    c.setFont("SimHei", 22)
    c.drawString(172, 548, "2026大创报销-目录")
    c.setFont("SimSun", 8.5)
    c.drawString(460, 553, "报销提交日期：10月30日")
    c.drawString(578, 553, "导师签字：")
    c.line(626, 551, 692, 551)
    c.drawString(706, 553, "本次材料共计：42张纸")

    left = 38
    widths = [48, 48, 40, 56, 26, 64, 72, 72, 46, 62, 74, 64, 74]
    xs = [left]
    for width in widths:
        xs.append(xs[-1] + width)

    table_top = 522
    header_h = 66
    row_h = 31
    total_h = 29
    data_top = table_top - header_h
    data_bottom = data_top - row_h * 6
    table_bottom = data_bottom - total_h

    headers = [
        "项目名称",
        "报销额度",
        "报销款\n转账给\n项目负责人",
        "学号",
        "序号",
        "项目类型",
        "按类别\n总计",
        "明细",
        "金额",
        "发票号码",
        "订单详情：\n显示名称、数量、金额\n及收件人信息、收货地址",
        "支付记录",
        "备注",
    ]
    for i, header in enumerate(headers):
        size = 7.3 if i in (2, 10) else 8.6
        draw_cell(c, xs[i], data_top, xs[i + 1], table_top, header, "SimHei", size)

    merged = [
        (0, "细粒度可\n控语音合\n成技术研\n究", 8.5),
        (1, "3000", 9),
        (2, "粟瑞峰", 9),
        (3, "24336106", 9),
        (4, "3", 9),
        (5, "充值类", 9),
        (6, "9304.62", 9),
    ]
    for col, text, size in merged:
        draw_cell(c, xs[col], data_bottom, xs[col + 1], data_top, text, "SimSun", size)

    items = [
        ("DeepSeek API\n充值", "373.63", "26332000009\n179133166"),
        ("DeepSeek API\n充值", "5466.05", "26332000009\n132121981"),
        ("AutoDL 充值", "258.69", "26322000008\n820099886"),
        ("TaoToken\n（8601）", "644", "26952000004\n570595011"),
        ("TaoToken\n（8991）", "2426", "26952000004\n571111506"),
        ("ChatGPT 充值", "136.25", "26512000004\n814561551"),
    ]
    for row, (detail, amount, invoice) in enumerate(items):
        y1 = data_top - row * row_h
        y0 = y1 - row_h
        draw_cell(c, xs[7], y0, xs[8], y1, detail, "SimSun", 7.8)
        draw_cell(c, xs[8], y0, xs[9], y1, amount, "SimSun", 8.2)
        draw_cell(c, xs[9], y0, xs[10], y1, invoice, "SimSun", 7.6)
        draw_cell(c, xs[10], y0, xs[11], y1, "已附件", "SimSun", 8.2)
        draw_cell(c, xs[11], y0, xs[12], y1, "已附件", "SimSun", 8.2)
        draw_cell(c, xs[12], y0, xs[13], y1, "", "SimSun", 8.2)

    draw_cell(c, xs[0], table_bottom, xs[7], data_bottom, "总金额", "SimHei", 9)
    draw_cell(c, xs[7], table_bottom, xs[13], data_bottom, "9304.62", "SimSun", 9)

    note_top = 177
    title_h = 28
    line_h = 27
    note_bottom = note_top - title_h - line_h * 3
    draw_cell(c, left, note_top - title_h, xs[-1], note_top, "填表说明", "SimHei", 9)
    notes = [
        "1.以上目录附件附纸质版，（看打印预览，可缩小打印到一页纸上）；办公用品、书籍需要签领表，要求本人手签；",
        "2.报销内容本着真实性的原则，严格按照《大学生创新创业训练计划项目经费报销指南》进行报销；",
        "3.报销时间：各小组成员于每周二、周三可面交材料，以上资料需要提交纸质版至瀚林2号院办306魏老师工位。",
    ]
    for i, note in enumerate(notes):
        y1 = note_top - title_h - i * line_h
        y0 = y1 - line_h
        c.rect(left, y0, xs[-1] - left, line_h, stroke=1, fill=0)
        c.setFont("SimSun", 7.8)
        c.drawString(left + 5, y0 + 9, note)

    c.showPage()
    c.save()


if __name__ == "__main__":
    main()
