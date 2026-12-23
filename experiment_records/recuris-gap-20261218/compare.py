"""Matched historical results. Environment receipts only. Never run stored actions."""
from pathlib import Path
import sys,csv,json,math
from statistics import median,mean
from collections import Counter,defaultdict
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'context-gap-20261218'))
from audit import SRC,load,readcsv,cmd,output,short,reject,show
pairs=[r for r in readcsv(SRC/'pairs.csv') if r['baseline']=='recuris']
wins=[r for r in pairs if r['D_official']!=r['B_official']]
meta={r['id']:r for r in readcsv(SRC/'trials.csv')}
def arm(j,m):
    r=wins[j]
    return load(SRC/'blind'/r['group']/(r[m+'_id']+'.json'))['steps']
def tail(inds,sz=70,count=3):
    for j in inds:
        r=wins[j]
        print(j,r['task'],'win', 'D' if r['D_official']=='1' else 'R')
        for m in ('D','B'):
            d=[a for a in arm(j,m) if not reject(a)]
            print(m,len(d),meta[r[m+'_id']]['reason'][:45])
            for a in d[-count:]:print(a['n'],short(cmd(a),sz),short(output(a),sz))
if __name__=='__main__':
    for a in sys.argv[1:]:show(a)
