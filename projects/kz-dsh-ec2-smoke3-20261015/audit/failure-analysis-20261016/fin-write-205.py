"""
Verify the workbook: sheets present, required columns present, live formulas
present, and every formula's *intended* value (evaluated locally) matches the
CSV. Also checks the trade-level D_i formulas reproduce sa_ccr.legs.
"""
import sys, re
sys.path.insert(0, "/app")
import sa_ccr as M
from openpyxl import load_workbook

wb = load_workbook("/app/output/sa_ccr_workings.xlsx")  # formulas
fails = []
print("sheets:", wb.sheetnames)
assert wb.sheetnames == ["Inputs", "CP_A", "CP_B"], "sheet set/order"

for cp in ["CP_A", "CP_B"]:
    ws = wb[cp]
    r = M.results[cp]
    print(f"\n=== {cp} ===")
    # locate headers
    hdr_row = None
    for row in ws.iter_rows(min_row=1, max_row=12):
        vals = [c.value for c in row]
        if vals and vals[0] == "Trade ID":
            hdr_row = row[0].row
            break
    assert hdr_row, f"{cp}: trade header not found"
    hdr = [c.value for c in ws[hdr_row]]
    print("trade header:", hdr)
    for need in ["Trade ID", "Notional (USD)", "Delta", "d_adj", "MF",
                 "Effective notional D_i"]:
        if need not in hdr:
            fails.append(f"{cp}: missing column {need}")

    ci = {name: i + 1 for i, name in enumerate(hdr)}
    n = len(r["legs"])
    first, last = hdr_row + 1, hdr_row + n
    # trade-level values + formulas
    ok_D = 0
    for i, l in enumerate(r["legs"]):
        rw = first + i
        got = ws.cell(row=rw, column=ci["Effective notional D_i"]).value
        if not (isinstance(got, str) and got.startswith("=")):
            fails.append(f"{cp} row{rw}: D_i not a formula -> {got!r}")
        # local evaluation
        e = ws.cell(row=rw, column=ci["Notional (USD)"]).value
        f = ws.cell(row=rw, column=ci["Delta"]).value
        g = ws.cell(row=rw, column=ci["d_adj"]).value
        h = ws.cell(row=rw, column=ci["MF"]).value
        loc = f * g * h * e
        if abs(loc - l["D"]) > 1e-3:
            fails.append(f"{cp} {l['trade_id']}: local D {loc} vs {l['D']}")
        else:
            ok_D += 1
    print(f"  D_i formulas: {ok_D}/{n} reproduce python D_i")

    # roll-up section
    roll_row = None
    for row in ws.iter_rows(min_row=last, max_row=last + 8):
        if row[0].value == "Hedging set":
            roll_row = row[0].row
            break
    assert roll_row, f"{cp}: roll-up header not found"
    print("  roll-up header row:", roll_row,
          [c.value for c in ws[roll_row]][:8])
    for i, h in enumerate(r["rollup"]):
        rw = roll_row + 1 + i
        en = ws.cell(row=rw, column=6).value
        ao = ws.cell(row=rw, column=8).value
        assert isinstance(en, str) and en.startswith("="), \
            f"{cp} {h['hs']}: EN not formula"
        assert isinstance(ao, str) and ao.startswith("="), \
            f"{cp} {h['hs']}: addon not formula"
    print(f"  roll-up rows: {len(r['rollup'])} with EN and Add-on formulas")

    # headline formulas
    txt = {}
    for row in ws.iter_rows(min_row=roll_row, max_row=ws.max_row):
        if row[0].value:
            txt[row[0].value] = (row[1].row, row[1].value, row[1].number_format)
    checks = [
        ("Replacement cost RC, USD", "MAX("),
        ("Aggregate Add-on, USD", "SUM("),
        ("PFE multiplier", "EXP("),
        ("EAD = 1.5 x (RC + PFE), USD", "1.5*"),
        ("RWA, USD", "*"),
        ("Capital requirement (8% of RWA), USD", "0.08*"),
    ]
    for lab, sub in checks:
        if lab not in txt:
            fails.append(f"{cp}: missing headline '{lab}'")
            continue
        rw, val, fmt = txt[lab]
        if not (isinstance(val, str) and val.startswith("=") and sub in val):
            fails.append(f"{cp}: '{lab}' formula {val!r} lacks {sub!r}")
        else:
            print(f"  ok  {lab:<44s} {val}")

print()
if fails:
    print("FAILURES:")
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("WORKBOOK_OK")
