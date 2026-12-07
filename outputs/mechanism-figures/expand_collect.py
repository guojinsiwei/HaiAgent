from pathlib import Path
import urllib.request,concurrent.futures,json,sys
ROOT=Path(__file__).parent/'expanded';ROOT.mkdir(exist_ok=True)
PAPERS={
'resnet':'1512.03385','densenet':'1608.06993','inception':'1409.4842','inceptionv3':'1512.00567','inceptionv4':'1602.07261',
'mobilenet':'1704.04861','mobilenetv2':'1801.04381','shufflenet':'1707.01083','shufflenetv2':'1807.11164','xception':'1610.02357',
'nonlocal':'1711.07971','bam':'1807.06514','sknet':'1903.06586','eca':'1910.03151','coordatt':'2103.02907','danet':'1809.02983','ccnet':'1811.11721','gcnet':'1904.11492',
'resnest':'2004.08955','fca':'2012.11879','triplet':'2010.03045','simam':'2103.06291',
'deformconv':'1703.06211','deformconv2':'1811.11168','carafe':'1905.02188','dynamicconv':'1912.03458','condconv':'1904.04971','involution':'2103.06255',
'pspnet':'1612.01105','deeplabv3':'1706.05587','deeplabv3plus':'1802.02611','fpn':'1612.03144','panet':'1803.01534','bifpn':'1911.09070',
'pvt':'2102.12122','pvtv2':'2106.13797','focal':'2107.00641','cswin':'2107.00652','twins':'2104.13840','crossvit':'2103.14899','coatnet':'2106.04803',
'swinv2':'2111.09883','maxvit':'2204.01697','nat':'2204.07143','dat':'2201.00520','restormer':'2111.09881','nafnet':'2204.04676','convnext':'2201.03545',
'repmix':'2303.09260','repvgg':'2101.03697','acnet':'1908.03930','ghostnet':'1911.11907','ddpm':'2006.11239','controlnet':'2302.05543','adapter':'1902.00751','prefix':'2101.00190','prompt':'2104.08691',
'flash':'2205.14135','mamba':'2312.00752','darts':'1806.09055','gcn':'1609.02907','graphsage':'1706.02216'}
def fetch(item):
 n,id=item;p=ROOT/(n+'.pdf')
 try:
  if not p.exists():
   with urllib.request.urlopen('https://arxiv.org/pdf/'+id,timeout=65) as r:data=r.read()
   if not data.startswith(b'%PDF'):raise ValueError('not PDF')
   p.write_bytes(data)
  return n,p.stat().st_size
 except Exception as e:return n,str(e)
if __name__=='__main__':
 (ROOT/'papers.json').write_text(json.dumps(PAPERS,indent=2))
 with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
  for r in pool.map(fetch,PAPERS.items()):print(r,flush=True)
