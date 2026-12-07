from pathlib import Path
import json
N=Path('/data/share/lizh639/kam-yz-login-repair-20261030')
for p in [N/'SUZ/integrations/webarena_verified/web_worker.py',N/'environments/webarena_verified/harness/web_worker.py']:
    s=p.read_text();start=s.index("            elif site=='shopping':");end=s.index("            elif site=='gitlab':",start)
    block=s[start:end];old="                page.wait_for_url(lambda u:'/login' not in str(u),timeout=300000,wait_until='domcontentloaded')"
    assert block.count(old)==1
    block=block.replace(old,"                from shopping_login import wait_for_shopping_login\n                wait_for_shopping_login(page,setup,url,self.directory)")
    s=s[:start]+block+s[end:];compile(s,str(p),'exec');p.write_text(s)
print(json.dumps({'patched':True,'paid_calls':0}))
