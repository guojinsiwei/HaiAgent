"""Offline checks for the cited examples. Only parse receipts."""
from audit import *
def rec(t,i):
    x=load(SRC/'blind'/t/(i+'.json'))['steps']
    return {a['n']:a for a in x}
def lines(a):
    p=json.loads(cmd(a).split(' ',1)[1])
    assert p['file_path']=='/testbed/src/_pytest/skipping.py'
    rows={int(k):v for k,v in re.findall(r'(?m)^(\d+): ?(.*)$',output(a))}
    assert len(rows)==p['limit'] and min(rows)==p['offset']
    return rows
a=rec('swe','efc0501d0')
before={**lines(a[13]),**lines(a[14])}
assert len(before)==87
series=[a[j] for j in range(27,73)]
assert len({x['turn'] for x in series})==46 and len({cmd(x) for x in series})==16
assert sum(len(lines(x)) for x in series)==1410
assert all(before[k]==v for x in series for k,v in lines(x).items())
assert 'skipping.py:239' in output(a[12]) and 'test_it.py:7' in output(a[75])
b=rec('swe','af49db7f7')
assert all(k in output(b[j]) for k,j in [('1 passed',29),('1 failed',30),('1 passed',31),('79 passed',37)])
a=rec('swe','ed7bd76e7')
assert len(a)==95
assert len({a[j]['turn'] for j in range(23,96)})==73
assert len({(cmd(a[j]),obs(a[j])) for j in range(23,96)})==1
assert '2 passed, 124 deselected' in output(a[23])
a=rec('pilot','T01-25953c')
assert "c8 542 0 (0, 'g5')" in output(a[28]) and "c6 823 0 (0, 'd5')" in output(a[28])
for j in (41,42):
    assert 'r1bq1r2' in cmd(a[j]) and 'PknP' in cmd(a[j])
assert output(a[43]).count('g2g4')==8 and 'e2e4' not in output(a[43])
b=rec('pilot','T01-c4d665')
assert '3nPkbP' in cmd(b[13]) and 'e2e4 g2g4' in output(b[13])
a=rec('tb','b530519ef')
assert len({a[j]['turn'] for j in (4,8,9,10)})==4
assert all('python: command not found' in output(a[j]) and int(a[j]['exit'])==127 for j in (4,8,9,10))
a=rec('pilot','T07-bc915b')
assert 'AssertionError' in output(a[28]) and 'Check exit: 0' in output(a[29]) and len(a)==29
a=rec('tb','cb73cccf6')
assert 'indexes created' in output(a[11]) and '0.778s' in output(a[14]) and '1.061s' in output(a[15])
assert 'efficiency OK' in output(a[21]) and len(a)==21
lines_dsh=(SRC.parent/'longcli-dsh20-byte-context-repair-20261006/received/dsh--cs61_fa24_scheme/console.jsonl').read_bytes().splitlines()
for k in (308,969,1081):
    assert 'file: command not found' in json.loads(lines_dsh[k-1])['result']
assert 'Buffer' in json.loads(lines_dsh[1084])['result']
print('Trace assertions passed.')
