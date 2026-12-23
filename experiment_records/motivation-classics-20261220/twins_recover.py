"""Induction-only compatibility note. Run the registered decision protocol without modification."""
import twins as e
from twins import *
if __name__=='__main__':
    lock=singleton('twins01')
    wire.EXP=EXP+'/twins01'
    e.p=p=design()
    if sys.argv[-1]=='--memory':
        missing=[t for t in p['refs'] if not (D/'bank'/t/'mem.json').exists()]
        assert missing==['pydata__xarray-3677']
        t=missing[0]
        assert not list(D.glob('decisions/*/*/*/done.json'))
        e.SUCCESSFUL_SI+='\nRespond directly with the Memory Items in the requested format. Do not generate a reasoning trace.'
        save(D/'induction-exception.json',dict(task=t,time=now(),script=sha(P(__file__).read_bytes()),si=e.SUCCESSFUL_SI,reason='provider returned reasoning tokens on three attempts'))
        induce_one(t)
        print(now(),'ready')
    elif sys.argv[-1]=='--resume':
        assert all((D/'bank'/t/'mem.json').exists()for t in p['refs'])
        todo=[j for j in p['jobs'] if not (D/'decisions'/j['target']/j['arm']/str(j['rep'])/'done.json').exists()]
        batch(trial,todo)

