"""Run in the grading container only. Never emit tests, paths or test logs."""
import hashlib,json,re,sys
from pathlib import Path
def emit(**kw):
    meta=Path('/logs/metadata.jsonl')
    if meta.is_file():
        kw['metadata']=[json.loads(line) for line in meta.read_text().splitlines()]
    print(json.dumps(kw,sort_keys=True))
    raise SystemExit(0)
def fail(category):
    emit(status='ungraded',score=None,reason=category)
def main():
    ref=Path('/logs/verifier')
    report=ref/'report.json'
    reward=ref/'reward.txt'
    code=int(sys.argv[2])
    log=Path('/tmp/verifier-run.log').read_text(errors='replace')
    if not report.is_file() or not reward.is_file():
        flags=[]
        for pattern,key in [(r'permission denied','permission'),(r'command not found','missing_command'),
                        (r'could not resolve|unable to (?:resolve|locate)|failed to fetch|could not connect|network is unreachable','network'),
                        (r'no matching distribution|no module named|modulenotfounderror','python_dependency'),
                        (r'No such file or directory','file_missing'),(r'ImportError','import_failed'),
                        (r'out of memory|killed','resource'),(r'not a git|dubious ownership','git'),
                        (r'pip install|python package','package_install'),(r'curl:','curl'),
                        (r'pytest','pytest_seen'),(r'parser\.py','parser_seen')]:
            if re.search(pattern,log,re.I):flags.append(key)
        packages=sorted(set(re.findall(r"(?:No module named ['\"]|No matching distribution found for |Could not find a version that satisfies the requirement )([A-Za-z0-9_.-]+)",log)))
        for pattern,key in [(r'FileNotFoundError','missing_path'),(r'Traceback','exception'),(r'uv:','uv_failure'),(r'git apply','applying'),
                            (r'unexpected parser request','network_blocked'),(r'unrecognized public metadata request','metadata_blocked'),(r'environment revision not available','revision_missing'),
                            (r'No space left','temporary_disk'),(r'AssertionError','assertion'),(r'KeyError','bad_key'),
                            (r'ValueError','bad_value'),(r'TypeError','bad_type'),(r'JSONDecodeError','bad_json'),
                            (r'File ".+parser.py"','parser_error'),(r'pytest[^\n]*[0-9]+ passed','pytest_completed')]:
            if re.search(pattern,log):flags.append(key)
        suffix=log.rsplit('Traceback (most recent call last):',1)[-1]
        categories=('patch','apply','installation','install','pytest','timeout','error','found','report','warning','failed','passed','not','test','log','file','repo','results','expected','function','setup','output','failed','exception','version','missing','none','config','parse','parser','return','installing','building','successfully','wheel','pip','editable','resolved','unresolved','line','usage','invalid','module','absolute','relative','shell','venv','directories','is','succeeded','has','no','results','environment','uninstall','assert')
        summary=[w for w in re.findall(r'[a-zA-Z]+',suffix.lower()) if w in categories]
        pip_tokens=['Installing build dependencies','Getting requirements to build','Successfully installed','Successfully built','ERROR:','WARNING:','Permission denied','Successfully uninstalled','Failed building','BackendUnavailable','subprocess-exited-with-error','Failed to build','no tests ran']
        facts={p:log.count(p) for p in pip_tokens if p in log}
        frame_numbers=re.findall(r'parser\.py", line (\d+)',suffix)
        emit(status='ungraded',score=None,reason='official_report_missing',exit=code,flags=flags,missing_packages=packages[:10],
             facts=facts,parser_frames=frame_numbers,exception_categories=summary[-35:])
    raw=report.read_bytes()
    row=json.loads(raw)[sys.argv[1]]
    score=reward.read_text().strip()
    if type(row.get('resolved')) is not bool or score!=str(int(row['resolved'])) or code!=1-int(score):
        fail('reward_mismatch')
    counts={k:[len(v.get('success',[])),len(v.get('failure',[]))] for k,v in row['tests_status'].items() if k in ('FAIL_TO_PASS','PASS_TO_PASS','FAIL_TO_FAIL','PASS_TO_FAIL')}
    if row.get('patch_successfully_applied') is not True or not sum(counts.get('FAIL_TO_PASS',[])):
        fail('incomplete_verifier')
    if re.search(r'(?m)^error: (patch failed:|.*patch does not apply|.*already exists in working directory)|^.*(?:Killed +pytest|Segmentation fault +pytest)|^ERROR collecting |^INTERNALERROR>',log):
        fail('incomplete_test_run')
    emit(status='graded',score=int(score),tests=counts,report_sha256=hashlib.sha256(raw).hexdigest())
if __name__=='__main__':main()

