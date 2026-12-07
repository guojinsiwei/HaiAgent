"""Read saved public HTML to audit category equivalence; never sent to an agent."""
from pathlib import Path
from html.parser import HTMLParser
import base64,json,hashlib
P=Path('/data/share/lizh639/kam-yz-login-repair-20261030/environments/webarena_verified/runs/suz/269/network.har')
data=json.loads(P.read_text());rows=[]
class Links(HTMLParser):
    def __init__(self):super().__init__();self.current=None;self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=='a':self.current=[dict(attrs).get('href',''),'']
    def handle_data(self,text):
        if self.current:self.current[1]+=text
    def handle_endtag(self,tag):
        if tag=='a' and self.current:self.links.append(self.current);self.current=None
for entry in data['log']['entries']:
    url=entry['request']['url'];content=entry.get('response',{}).get('content',{})
    if 'clothing-shoes-jewelry.html' not in url or 'html' not in content.get('mimeType',''):continue
    raw=content.get('text','')
    if content.get('encoding')=='base64':raw=base64.b64decode(raw).decode('utf-8',errors='replace')
    parser=Links();parser.feed(raw)
    interesting=[dict(url=href,text=' '.join(text.split())) for href,text in parser.links if
                 'cat=144' in href or '/women/shoes' in href or 'cat=27' in href]
    rows.append(dict(request=url,status=entry['response']['status'],html_chars=len(raw),links=interesting[:16]))
print(json.dumps(dict(source=str(P),source_sha256=hashlib.sha256(P.read_bytes()).hexdigest(),
                     note='Auditor-only saved public HTML; never given to the model',rows=rows),ensure_ascii=False,indent=2))
