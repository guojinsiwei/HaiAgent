from pathlib import Path
import urllib.request, concurrent.futures, json
import pdfplumber
import pypdfium2 as pdfium
ROOT=Path(__file__).parent
papers={
'transformer':'https://arxiv.org/pdf/1706.03762',
'cbam':'https://openaccess.thecvf.com/content_ECCV_2018/papers/Sanghyun_Woo_Convolutional_Block_Attention_ECCV_2018_paper.pdf',
'swin':'https://openaccess.thecvf.com/content/ICCV2021/papers/Liu_Swin_Transformer_Hierarchical_Vision_Transformer_Using_Shifted_Windows_ICCV_2021_paper.pdf',
'senet':'https://openaccess.thecvf.com/content_cvpr_2018/papers/Hu_Squeeze-and-Excitation_Networks_CVPR_2018_paper.pdf',
'lora':'https://arxiv.org/pdf/2106.09685',
'gat':'https://arxiv.org/pdf/1710.10903'}
def fetch(item):
 name,url=item
 path=ROOT/(name+'.pdf')
 try:
  if not path.exists():
   with urllib.request.urlopen(url,timeout=55) as r:path.write_bytes(r.read())
  with pdfplumber.open(path) as pdf:
   result=[]
   for i,p in enumerate(pdf.pages[:6]):
    words=p.extract_words()
    caps=[w for w in words if w['text'] in ('Figure','Fig.')]
    if caps:
     result.append({'page':i+1,'size':[p.width,p.height],'captions':[{'y':w['top'],'x':w['x0'],'text':p.crop((0,max(0,w['top']-2),p.width,min(p.height,w['top']+45))).extract_text()} for w in caps]})
   (ROOT/(name+'-captions.json')).write_text(json.dumps(result,indent=2))
  return name,result
 except Exception as e:return name,str(e)
if __name__=='__main__':
 with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
  for result in pool.map(fetch,papers.items()): print(json.dumps(result),flush=True)
