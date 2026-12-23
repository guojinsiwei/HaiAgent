from pathlib import Path
import os,shutil,tempfile,subprocess,hashlib,json
C=Path(__file__).resolve().parent
R=C.parent/('tb2-'+C.name)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def test():
    with tempfile.TemporaryDirectory(dir=C) as work:
        w=Path(work)
        def call(*args,**kw):
            return subprocess.check_output(args,cwd=w,text=True,timeout=65,**kw)
        call('tar','-xzf',R/'hld-new.tar.gz','node/bin/node','kz/node_modules/undici')
        (w/'node_modules').symlink_to(w/'kz/node_modules')
        for f in ['spending-client.mjs','relay-gpt-responses.mjs','shared-budget.mjs','messages-protocol.mjs','deadline.mjs']:
            shutil.copyfile(R/'budget-overlay/hld-new'/f,w/f)
        shutil.copyfile(C/'wire-repair.mjs',w/'relay-h2.mjs')
        shutil.copyfile(C/'wire-test.mjs',w/'test.mjs')
        call('openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout','test.key','-out','test.pem','-days','1',
             '-subj','/CN=api-cn.relaycore.cn','-addext','subjectAltName=DNS:api-cn.relaycore.cn',stderr=subprocess.DEVNULL)
        a=json.loads(call(w/'node/bin/node','test.mjs',env={'PATH':os.environ['PATH'],'NODE_EXTRA_CA_CERTS':str(w/'test.pem')}))
        a.update(wire=sha(w/'relay-h2.mjs'),guard=sha(w/'relay-gpt-responses.mjs'),test=sha(w/'test.mjs'))
        print(a,flush=True)
        (C/'offline5.json').write_text(json.dumps(a,indent=2))
if __name__=='__main__':test()
