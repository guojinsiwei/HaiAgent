from pathlib import Path
import json,shutil,zipfile
ROOT=Path(__file__).resolve().parent
out=ROOT/'六种样式-可编辑交付';out.mkdir(exist_ok=True)
lines=['图三：六种配色与样式','', '六版使用相同的节点位置、路径关系与真实案例。变化包含配色、字体、线宽、圆角和外边框。原始 F18 截图保持原色及原始像素。','']
for n in range(1,7):
    slug=f'22-style-{n:02d}';d=ROOT/'variants'/slug;t=out/'variants'/slug;t.mkdir(parents=True,exist_ok=True)
    p=json.loads((d/'style.json').read_text(encoding='utf8'))
    v=json.loads((d/'verification.json').read_text(encoding='utf8'))
    assert not v['outside']
    assert json.loads((d/'font-fit.json').read_text(encoding='utf8'))==[]
    v['visual_review']='Reviewed six-way contact sheet; serif and technical styles additionally checked at full size; original screenshot colors retained.'
    (d/'verification.json').write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
    for name in ['Figure3.svg','Figure3.drawio','Figure3.pdf','preview.png','native-preview.png','style.json','evidence.json','verification.json','font-fit.json']:
        shutil.copy2(d/name,t/name)
    lines.append(f"{n:02d} {p['name']}：{' / '.join(p['c'])}；标题 {p['head']}；正文 {p['font']}。")
for name in ['六种样式总览.png','六种样式总览.html']:shutil.copy2(ROOT/name,out/name)
source=out/'source';source.mkdir(exist_ok=True)
for name in ['build_case_styles.py','build_compact_case.py','build_real_case.py','common.py','engine_base.py']:
    shutil.copy2(ROOT/name,source/name)
shutil.copytree(ROOT/'真实案例图三-交付包/source/case-source',source/'case-source',dirs_exist_ok=True)
shutil.copy2(ROOT/'紧凑案例图-重绘交付/图注与证据说明.txt',out/'案例与图注.txt')
lines.extend(['','打开 六种样式总览.html 可比较全部版本，并点击图打开 SVG。','每个 variants 子目录含 draw.io、SVG、PDF、PNG。draw.io 中的文本、图形、箭头与配色均可编辑，截图是可移动替换的独立对象。','用 Python + Pillow 运行 source/build_case_styles.py 可重新生成六套 SVG/draw.io。','图例已改为与颜色无关的语义，虚线表示提案、浅色表示保留的既有证据。三阶段属于同一历史任务。'])
(out/'使用说明.txt').write_text('\n'.join(lines),encoding='utf8')
zpath=ROOT/'图三-六种配色与样式-可编辑.zip'
with zipfile.ZipFile(zpath,'w',zipfile.ZIP_DEFLATED) as z:
    for p in out.rglob('*'):
        if p.is_file():z.write(p,p.relative_to(out))
print(zpath.stat().st_size)
