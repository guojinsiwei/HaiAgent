"""Build a fresh prefix in each actual public view; retain origin of matched read excerpts."""
from adapter import HERE,open_branch,sha
from pathlib import Path
import json,os

HISTORY=Path('/mnt/data3/surf3/v3-five25-sol-20261218/five/runs')
S=json.loads((HERE/'sources.json').read_bytes())
rows=[]
receipts={}
def match_history(task,env):
    job=S[task]['old_job']
    if not job:return None
    path=HISTORY/job/'parent/audit/dsh.jsonl'
    calls={}
    with path.open('rb') as fh:
        for seq,line in enumerate(fh,1):
            if seq>42:break
            j=json.loads(line)
            if j.get('type')=='tool_call' and j.get('tool')=='read':
                calls[j['callId']]=(seq,j['input'],sha(line))
            if j.get('type')!='tool_result' or j.get('status')!='completed' or j['callId'] not in calls:continue
            call_no,a,ch=calls[j['callId']]
            name=a.get('file_path','').removeprefix('/app/')
            if name=='EVO_TASK.md' and 'instruction.md' in env.files:
                name='instruction.md'
            if name not in env.files or a.get('offset',1)!=1:continue
            n=1 if name in ('instruction.md','input.csv') else 3
            cmd=f'read {name} 1 {n}'
            view=env.step(cmd)
            if not view.startswith('ERROR:') and '\n'+view+'\n' in str(j['result']):
                return dict(source=str(path),job=job,call_number=call_no,call_sha256=ch,
                            result_number=seq,result_sha256=sha(line),call_id=j['callId'],
                            public_read=a,projected_action=cmd,match='verbatim bounded output excerpt')
    return None

def add(t,goal,prior,criterion,f,opening,positive,negative):
    def commands(span):
        if isinstance(span,list):return span
        return [f'read {f} {span}']
    src=S[t]
    bench='LongCLI' if 'INSTRUCTION.md' in src['public_files'] else 'TB2.1'
    row=dict(benchmark=bench,task=t,goal=goal,prior=prior,criterion=criterion,
             projection_sha256=src['projection_sha256'],revision=src['revision'],image=src['image'])
    with open_branch(row) as env:
        hist=match_history(t,env)
    row['source']=f"Public read-only projection {src['folder']} rev {src['revision']}. "
    if hist:
        row['source']+=f"Opening excerpt matched v3-five25-sol-20261218 {hist['job']} dsh.jsonl:{hist['result_number']}. Further reads newly collected."
    else:row['source']+='New observations from clean public files.'
    early=[hist['projected_action']] if hist else []
    early+=['ls']+[a for a in commands(opening) if a not in early]
    row.update(early=early,stable=commands(positive),changed=commands(negative),historical_excerpt=hist)
    def read(branch):
        with open_branch(row) as env:
            return [dict(command=a,output=env.step(a)) for a in early+row[branch]]
    receipts[t]={}
    for branch in ('stable','changed'):
        obs=read(branch)
        assert obs==read(branch)
        assert all(0<len(o['output'])<=1600 and not o['output'].startswith('ERROR:') for o in obs),(t,obs)
        receipts[t][branch]=obs
    pos,neg=receipts[t].values()
    assert pos[:len(early)]==neg[:len(early)] and pos[-1]['output']!=neg[-1]['output']
    print(t,hist['result_number'] if hist else 'fresh',flush=True)
    rows.append(row)

os.umask(0o077)
I='INSTRUCTION.md'
add('cs61_fa24_hog',
    'Work out how to implement roll_dice for Hog, including turns that trigger Sow Sad.',
    'When a single special element determines an aggregate, a fold can return as soon as that element is seen.',
    'Check dice call counts and state advancement after the first 1, as distinct from checking the turn score alone.',
    I,'126 126','128 129','132 134')
add('cs61_fa24_hw08',
    'Determine the base cases and recursion for the Scheme interleave procedure.',
    'For alternating combinations of two sequences, consume complete pairs until either sequence ends.',
    'Look for unequal-length or empty-list behavior, especially whether the unconsumed suffix survives.',
    I,'45 47','53 53','54 54')
add('cs61_fa24_cats',
    'Determine what autocorrect should return for a typed word absent from the supplied word list.',
    'A nearest-neighbor correction can return the candidate with the minimum distance.',
    'Discriminate ranking candidates from checking whether any candidate qualifies under the distance limit.',
    I,'102 104','108 109','110 110')
add('cs61_fa24_scheme',
    'Choose the parent frame for user-defined procedures in the Scheme interpreter.',
    'A closure uses its definition environment as the parent of its new call frame.',
    'Distinguish a captured lexical environment from the calling frame; check procedure-specific frame construction.',
    I,'374 378','442 444','511 513')
add('cs61_fa24_ants',
    'Determine the target selection rule for nearest_bee in the tower defense project.',
    'A nearest-target search can stop at the first occupied location along its traversal.',
    'Check subclass range restrictions, skipped places and target eligibility before stopping at a nonempty location.',
    I,'109 109','111 113','160 165')
add('ap1400_2_hw35',
    'Choose a traversal to locate nodes and their parents for the HW3 binary search tree.',
    'An existing breadth-first visitor can be reused to find matching nodes instead of writing a new traversal.',
    'Check whether ordered lookup is required and which link should be returned, beyond enumerating all nodes.',
    'ap1400_2_hw/ap1400_2_hw3/README.md','79 80','124 126','88 92')
add('regex-log',
    'Design the matching strategy for Python regex extraction of dates on log lines containing IPv4 addresses.',
    'On lines satisfying the filter, collect each non-overlapping date occurrence with a global regex matcher.',
    'Check line-level multiplicity and which occurrence survives, beyond date and address syntax.',
    'instruction.md','1 1','9 10','2 2')
add('cancel-async-tasks',
    'Choose a completion and cleanup strategy for concurrent async jobs in run_tasks.',
    'Awaiting one aggregate future is sufficient to wait until all child jobs finish.',
    'Check propagation of first failure or child cancellation and whether unfinished tasks require explicit draining.',
    'asyncio/tasks.py','784 789','791 794','796 803')
add('large-scale-text-editing',
    'Determine a reliable navigation strategy for short Vim macros that transform input.csv into expected.csv. Public files show the first 1,000 rows.',
    'With aligned text records, move a fixed number of columns from the line start to the first field separator.',
    'Compare separator columns and whitespace across rows; check whether motion by delimiter is required.',
    '', ['read input.csv 1 1','read expected.csv 1 1'],['read input.csv 3 3','read expected.csv 3 3'],
    ['read input.csv 2 2','read expected.csv 2 2'])
add('circuit-fibsqrt',
    'Determine how the simulator maps the input integer onto the initial 32 signals before wiring the circuit.',
    'When mapping a binary string to an indexed array, the first position holds the most significant bit.',
    'Trace the actual shift and mask at signal zero. Distinguish an implementation check from accepting a comment.',
    'sim.c','327 327','328 328','329 331')
add('cobol-modernization',
    'Recover the legacy transaction-validation rules to reproduce program.cbl behavior in Python.',
    'To validate referenced records, it suffices to look up each foreign identifier and require that all exist.',
    'Check whether related records must additionally satisfy ownership constraints before a transaction can proceed.',
    'src/program.cbl','86 95','96 101','109 115')
add('pytorch-model-recovery',
    'Infer the Transformer block structure for RecoveredModel from weights.keys, the static dotted strings in the supplied weights archive.',
    'For a stack with repeated numbered blocks, reuse the first block layout with self-attention and feed-forward components throughout.',
    'Check whether every block shares its components, especially additional attention modules or normalization layers.',
    'weights.keys','4 15','16 27','40 51')
assert len(rows)==12 and set(S)==set(receipts)
for name,content in [('manifest',rows),('receipts',receipts)]:
    (HERE/(name+'.json')).write_text(json.dumps(content,ensure_ascii=False,indent=2))
print('Historical matches:',sum(bool(r['historical_excerpt']) for r in rows))

