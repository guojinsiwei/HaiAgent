"""Compare local tokenized content under identical recorded V7 solver actions.

Usage: python count-replay-tokens.py tokenizer.json session-directory output.json
Session files use hld-compact-20261205-<task>.zstd; see session-replay-results.json
for the exact input digests. Requires tokenizers==0.22.2 and the local DSH install.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from importlib.metadata import version

from tokenizers import Tokenizer


def sha(data):
    return hashlib.sha256(data).hexdigest()


def measure(rows):
    return [sum(counts[arm] * length for counts, length in rows) for arm in (0, 1)]


def run():
    tokenizer_path, sessions, output = map(Path, sys.argv[1:])
    tokenizer_hash = sha(tokenizer_path.read_bytes())
    assert tokenizer_hash == '8f9f37ca37fdc4f5fd36d5cf4d3b0e8392edb4e894fd10cc0d70b4957c8633cf'
    tokenizer = Tokenizer.from_file(str(tokenizer_path))
    verify = Path(__file__).resolve().parent
    corpus = json.loads((verify/'session-replay-results.json').read_text(encoding='utf-8'))['rows']
    previous = 'a809103eed85cd3df861bfcbf083bf91539c4eee239cbef694fc0635c1b706db'
    rows = []
    with tempfile.TemporaryDirectory(prefix='compact-local-count-') as scratch:
        directory = Path(scratch)
        helper_name = 'panel-updates.mjs'
        with tarfile.open(verify/f'source-{previous[:12]}.tar.gz') as archive:
            helper = archive.extractfile('src/'+helper_name).read()
            lock = json.load(archive.extractfile('verification/source-lock.json'))
        assert lock['candidate'] == previous and lock['files'][helper_name] == sha(helper)
        (directory/helper_name).write_bytes(helper)
        loader = directory/'previous-loader.mjs'
        loader.write_text("""export function resolve(name,ctx,next){
  if(name.endsWith('/src/panel-updates.mjs') && ctx.parentURL.endsWith('/replay-session.mjs'))
    return next(new URL('./panel-updates.mjs',import.meta.url).href,ctx);
  return next(name,ctx);
}""",encoding='utf-8')
        base = ['node','--no-warnings','--loader',
                (verify.parent.parent/'HLD_cli/scripts/offline-dependency-loader.mjs').as_uri()]
        for trial in corpus:
            task = trial['task']
            session = sessions/f'hld-compact-20261205-{task}.zstd'
            assert sha(session.read_bytes()) == trial['sessionSha256']
            counts_file = directory/'frequencies.json'
            row = {'task':task,'solver_steps':trial['requests']}
            known_lengths = {}
            for arm, flags in [('previous',['--loader',loader.as_uri()]),('candidate',[])]:
                args = [*base,*flags,str(verify/'replay-session.mjs'),str(session),str(counts_file)]
                result = json.loads(subprocess.check_output(args, text=True, cwd=verify.parent))
                assert result['reconstructed'] == result['requests'] == trial['requests']
                frequencies = json.loads(counts_file.read_bytes())
                new = [text for text,_ in frequencies if text not in known_lengths]
                for start in range(0,len(new),64):
                    batch = new[start:start+64]
                    encoded = tokenizer.encode_batch(batch,add_special_tokens=False)
                    known_lengths.update((text,len(enc.ids)) for text,enc in zip(batch,encoded,strict=True))
                totals = measure([(counts,known_lengths[text]) for text,counts in frequencies])
                assert row.setdefault('v7',totals[0]) == totals[0]
                row[arm] = totals[1]
            rows.append(row)
    keys = ['solver_steps','v7','previous','candidate']
    report = {'tokenizer':'deepseek-ai/DeepSeek-V4-Flash','tokenizer_sha256':tokenizer_hash,
              'tokenizer_source':'https://modelscope.cn/models/deepseek-ai/DeepSeek-V4-Flash/resolve/b630841971f51c7de8ffde8ef8942e717adae799/tokenizer.json',
              'tokenizers_version':version('tokenizers'),'previous':previous,
              'candidate_helper_sha256':sha((verify.parent/'src'/helper_name).read_bytes()),
              'scope':'Tokenize each model-visible content block and serialized tools locally without special tokens, '
                      'then weight by appearances across historical Solver requests. Original actions, compaction, '
                      'and tool results fixed. Always charge the short runtime pointer when replaying a historical '
                      'runtime-context. Excludes provider-specific chat framing and auxiliary roles. No API calls.',
              'rows':rows,'sums':{key:sum(r[key] for r in rows) for key in keys}}
    output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(report['sums'])


if __name__ == '__main__':
    run()
