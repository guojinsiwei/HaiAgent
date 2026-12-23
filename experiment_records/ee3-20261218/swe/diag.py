from inspect_blind import *
src=Path(__file__).parent
def matching(i,patt):
 i=int(i)
 row=(src/"blind-index.tsv").read_text("utf-8-sig").splitlines()[i].split("\t")
 _,b,p,r=map(int,row[:4]);v=records[order[i]]
 print(i,row[4])
 seen=set();num=0
 for a in v['steps'][:b+12]:
  for t in a["out"].splitlines():
   line=re.sub(r'^(?:Line )?\d+[: -]\s*','',norm(t))
   if line in seen or not re.search(patt,line):continue
   seen.add(line);print(a['n'],shorten(line,108));num+=1
   if num>=10:return
if __name__=='__main__':
 for c in sys.argv[1:]:matching(*c.split(':',1))
