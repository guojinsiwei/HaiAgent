from pathlib import Path
import argparse
import importlib.util
import os

ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser()
parser.add_argument('--qa',default='final-render-v1')
parser.add_argument('--docx',default='2026年记忆管理与探索baseline论文汇总.docx')
args=parser.parse_args()
qa=ROOT/args.qa
pdf=qa/'word-layout-check.pdf'
assert pdf.is_file() and pdf.stat().st_size>0
os.environ['PATH']='C:/Users/54177/.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin'+os.pathsep+os.environ.get('PATH','')
spec=importlib.util.spec_from_file_location('packaged_renderer','C:/Users/54177/.codex/plugins/cache/openai-primary-runtime/documents/26.1009.11318/skills/documents/render_docx.py')
renderer=importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)
renderer.convert_to_pdf=lambda *a,**kw:(str(pdf),'Native Word read-only PDF export; selected bundled runtime has no LibreOffice')
pages=renderer.rasterize(str(ROOT/args.docx),str(qa),140,False,False)
print('\n'.join(pages))
