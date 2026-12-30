import eager_core as c
from math import log
def branch(name,prefix,k,scan):
    if not scan:return ' fin',None,name
    assert not prefix
    ts=[dict(token=t,logprob=-log(20)) for t in 'abcdefghijklmnopqrst']
    d=dict(token='p',top_logprobs=ts)
    return 'p',[d],name
x=c.generate(branch,2)
assert [z['plan'] for z in x['leaves']]==['a fin','b fin']
assert x['splits'][0]['index']==0
assert c.allocate({'a':1,'b':10,'c':10},10)=={'b':5,'c':4}
assert c.allocate({'a':5,'b':5},5)=={}
assert c.allocate({'a':1,'b':2},5)=={}
assert c.allocate({'a':1,'b':1,'c':1,'d':5},5)=={'d':10}
def same(*args):return 'x',[dict(token='x',top_logprobs=[dict(token='x',logprob=0)])],'x'
assert c.generate(same,5)['leaves'][0]['plan']=='x'
print('PASS split/retained prefix, no split, four allocation checks')
