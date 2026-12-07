from pathlib import Path
import hashlib,json,shutil,zipfile

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'八版图标样式-可编辑交付'
OUT.mkdir(exist_ok=True)
records=[]
keep=['Figure3.drawio','Figure3.svg','Figure3.pdf','preview.png','native-preview.png','style.json','evidence.json','verification.json','font-fit.json','text-fit.json']
for i in range(1,9):
    slug=f'25-icon-style-{i:02d}'
    d=ROOT/'variants'/slug
    for name in ['text-fit.json','font-fit.json']:
        assert json.loads((d/name).read_text(encoding='utf8'))==[],(slug,name)
    v=json.loads((d/'verification.json').read_text(encoding='utf8'))
    assert not v['outside'],slug
    v['visual_review']='Reviewed in rendered eight-style overview; checked layout, matched rows, icons, text, and arrow directions.'
    if i in [1,2,3]:v['visual_review']+=' Also inspected a full-resolution individual rendering.'
    (d/'verification.json').write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
    dest=OUT/'variants'/slug;dest.mkdir(parents=True,exist_ok=True)
    for name in keep:
        assert (d/name).stat().st_size>0
        shutil.copy2(d/name,dest/name)
    records.append(json.loads((d/'style.json').read_text(encoding='utf8')))

for name in ['八版图标样式总览.html','八版图标样式总览.png','01与03重点对照.html','01与03重点对照.png']:
    shutil.copy2(ROOT/name,OUT/name)

source=OUT/'source';source.mkdir(exist_ok=True)
for name in ['build_mechanism_icon_styles.py','build_case_mechanism_columns.py','build_real_case.py','common.py','engine_base.py']:
    shutil.copy2(ROOT/name,source/name)
shutil.copytree(ROOT/'真实案例图三-交付包/source/case-source',source/'case-source',dirs_exist_ok=True)
shutil.copy2(ROOT/'真实案例图三-交付包/case-evidence-extract.json',OUT/'case-evidence-extract.json')
shutil.copy2(ROOT/'variants/25-icon-style-01/official-eval.json',OUT/'official-eval.json')
shutil.copytree(ROOT/'variants/25-icon-style-01/original-frames',OUT/'original-frames',dirs_exist_ok=True)

assets=source/'icon-assets';assets.mkdir(exist_ok=True)
used={f"{x['library']}-{x['name']}.svg" for p in records for x in p['icons'] if x['library']!='custom'}
catalog=json.loads((ROOT/'icon-assets/sources.json').read_text(encoding='utf8'))
subset=[]
for item in catalog:
    name=f"{item['library']}-{item['name']}.svg"
    if name not in used:continue
    p=ROOT/'icon-assets'/name
    assert hashlib.sha256(p.read_bytes()).hexdigest()==item['sha256']
    shutil.copy2(p,assets/name)
    subset.append({**item,'path':name})
assert len(subset)==len(used)==8
(assets/'sources.json').write_text(json.dumps(subset,ensure_ascii=False,indent=2),encoding='utf8')
for name in ['lucide-LICENSE','phosphor-LICENSE']:shutil.copy2(ROOT/'icon-assets'/name,assets/name)

names=['01 海蓝珊瑚 | Arial Bold | 实心箭头 | 线性图标',
       '02 靛蓝琥珀 | Segoe UI Bold | 空心箭头 | 线性图标',
       '03 森林书刊 | Georgia Bold 标题、Arial Bold 正文 | 开口箭头 | 双色图标',
       '04 紫灰鼠尾草 | Calibri Bold | 实心箭头 | 双色图标',
       '05 深海青金 | Arial Bold | 燕尾箭头 | 线性图标',
       '06 陶土橄榄 | Segoe UI Bold | 燕尾箭头 | 双色图标',
       '07 石墨蓝 | Arial Bold | 空心箭头 | 线性图标',
       '08 经典墨黑 | Times New Roman Bold 标题、Arial Bold 正文 | 开口箭头 | 线性图标']
note='''图三：八版配色、字体、箭头与图标

打开“八版图标样式总览.html”，可点击每版查看SVG大图；“01与03重点对照.html”提供两种重点方案的并排放大预览。
全部保留1360×2260细高双列：左边归档案例，右边逐段对应机制。字体和主要线段保持加粗。每版11个图标覆盖人物、文档、点击、监测、记忆、商品标签、星级、邮件、证据确认；没有机器人。

样式索引
'''+ '\n'.join(names)+'''

编辑与导出
每个 variants/25-icon-style-XX 文件夹包含 draw.io、SVG、PDF、PNG。
Figure3.drawio：在diagrams.net打开。文字、线段、节点、外框可分别编辑；图标为独立矢量图像对象，可移动、缩放和替换。图标内部路径可在SVG编辑器中修改。
Figure3.svg：矢量排版文件，保留文字对象；应安装相应字体。PNG和PDF保留已渲染的视觉外观。
native-preview.png：draw.io原生对象的渲染预览；preview.png：SVG渲染预览。两种渲染器的箭头头部和虚线节距有细小差别。
source/build_mechanism_icon_styles.py：Python/Pillow生成源文件，按Windows字体目录读取字体，附同目录依赖及自包含case-source。运行生成SVG和draw.io；PDF和PNG为已导出的成品。
图标来自Lucide、Phosphor及自绘基础符号，源文件、来源记录和许可证在source/icon-assets。

案例与事实
使用WebArena Verified #244的2026-10-30归档记录。任务为获取对Olivia zip jacket最不满意顾客的邮箱。官方评分为1，答案为emma.lopez@gmail.com。
1. 已知评论351昵称Emma；F13显示Emma Davis与Emma Lopez两个候选。对应语义状态分离事实与未知作者身份。
2. E13–E15的姓名点击、内联编辑和取消未增加身份信息，记录出现visual_monitor_stalled。对应进展监测。
3. E15之后D3.memory_use采用M2/M3/M5；E16/E17/E18返回Marketing、All Reviews、Edit351，Olivia过滤保留。对应保留有效证据、修订路线。
4. F18同时显示目标商品、一星评价、Emma Lopez及邮箱；对应可见证据支持答案。图中没有声称该历史运行实际调用当前Critic模块。
路径图是对语义路线与证据关系的概括；实线节点不逐一代表独立点击。右侧虚线分支表示提出的修订路线，左侧虚线回路表示重复交互。
截图取自归档原文件，仅通过视口裁切展示；像素内容及颜色未修改。08的图形采用灰阶，原始截图保留原色。原图、来源和官方评分记录随包提供。

验证
8版SVG及draw.io均已渲染；文字适配检查与画布边界检查通过。已检查总览，并放大查看01、02、03。未调用模型实验、GUI实验或重跑评测。
'''
(OUT/'阅读与编辑说明.txt').write_text(note,encoding='utf8')
manifest=[]
for p in sorted(OUT.rglob('*')):
    if p.is_file() and p.name!='delivery-manifest.json':
        manifest.append({'path':p.relative_to(OUT).as_posix(),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
(OUT/'delivery-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
archive=ROOT/'图三-八版配色字体箭头与图标-可编辑.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
    for p in OUT.rglob('*'):
        if p.is_file():z.write(p,p.relative_to(OUT))
with zipfile.ZipFile(archive) as z:assert z.testzip() is None
print(json.dumps({'zip':str(archive),'bytes':archive.stat().st_size,'files':len(manifest)+1,'styles':len(records),'icons_per_style':[len(p['icons']) for p in records]},ensure_ascii=False))
