from check_temp import *
if __name__=='__main__':
    os.umask(0o077)
    for k,effort,t in [(2,'none',.3),(3,'none',1.2),(4,'low',0.0)]:
        v=probe(k,t,effort)
        if v.get('http') in (401,403,429):break

