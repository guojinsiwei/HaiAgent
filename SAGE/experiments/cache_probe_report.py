"""Read-only paired cache/cost report; never launches or retries a task."""
import argparse
import hashlib
import json
from pathlib import Path
import time


def read(path):
    return json.loads(path.read_text())


def usage_summary(rows):
    total = dict(calls=len(rows), input_tokens=0, output_tokens=0, cached_tokens=0,
                 cache_hit_calls=0, cache_field_missing=0)
    for row in rows:
        usage = row['usage']
        total['input_tokens'] += usage['prompt_tokens']
        total['output_tokens'] += usage['completion_tokens']
        cached = (usage.get('prompt_tokens_details') or {}).get('cached_tokens')
        if cached is None:
            total['cache_field_missing'] += 1
        else:
            total['cached_tokens'] += cached
            total['cache_hit_calls'] += int(cached > 0)
    total['cache_hit_rate'] = (total['cached_tokens']/total['input_tokens']
                              if total['input_tokens'] and not total['cache_field_missing'] else None)
    # Historical comparison tariff only; no claim about the provider's invoice.
    full = (total['input_tokens']*.8 + total['output_tokens']*2.8)/1e6
    total['historical_tariff_cny_no_cache_discount'] = full
    total['historical_tariff_cny_if_cached_input_free'] = full-total['cached_tokens']*.8/1e6
    return total


def summarize(root):
    config = read(root/'deployment.json')
    baseline = {x['task_id']: x for x in read(root/'baseline.json')}
    old_usage = read(root/'baseline-usage.json')['rows']
    cases, current_usage = [], []
    for job in config['jobs']:
        tid = job['task']['id']
        out = root/job['out']
        grade = read(out/'grade.json') if (out/'grade.json').exists() else {}
        result = read(out/'result.json') if (out/'result.json').exists() else {}
        rows = [dict(task_id=tid, **json.loads(line)) for line in (out/'api-usage.jsonl').read_text().splitlines()] \
            if (out/'api-usage.jsonl').exists() else []
        current_usage.extend(rows)
        known = bool(result) and not result.get('unknown_usage', 0) and not result.get('repair_unknown_usage', 0)
        official = (grade.get('status') == 'graded' and type(grade.get('score')) in (int, float)
                    and grade.get('cleaned') is True and grade.get('wz7_cleanup_verified') is True
                    and not grade.get('cleanup_errors'))
        project = [x for x in rows if x['role'] != 'repair']
        assistance = [x for x in rows if x['role'] == 'repair']
        usage_matches = known and (len(project), sum(x['usage']['prompt_tokens'] for x in project),
                         sum(x['usage']['completion_tokens'] for x in project)) == (
                         result.get('project_calls'), result['input_tokens']-result['repair_input_tokens'],
                         result['output_tokens']-result['repair_output_tokens'])
        usage_matches = usage_matches and (
            len(assistance), sum(x['usage']['prompt_tokens'] for x in assistance),
            sum(x['usage']['completion_tokens'] for x in assistance)) == (
            result.get('repair_calls'), result.get('repair_input_tokens'), result.get('repair_output_tokens'))
        cases.append(dict(task_id=tid, before_score=baseline[tid]['score'], after_score=grade.get('score'),
                          official_complete=official, known_usage=known, usage_matches=usage_matches,
                          paired_valid=bool(official and usage_matches), status=result.get('status',grade.get('status','waiting')),
                          project=usage_summary(project), assistance=usage_summary([x for x in rows if x['role']=='repair'])))
    paired = {x['task_id'] for x in cases if x['paired_valid']}
    def totals(rows, ids):
        selected = [x for x in rows if x['task_id'] in ids]
        return dict(project=usage_summary([x for x in selected if x['role']!='repair']),
                    assistance=usage_summary([x for x in selected if x['role']=='repair']))
    changed_sources = []
    for row in baseline.values():
        for name, expected in row['hashes'].items():
            p = Path(row['source'])/name
            if hashlib.sha256(p.read_bytes()).hexdigest() != expected:
                changed_sources.append(str(p))
    report = dict(at=time.time(), expected=8, paired_complete=len(paired), all_complete=len(paired)==8,
        baseline_successes=sum(x['score']==1 for x in baseline.values()),
        paired_before_successes=sum(baseline[tid]['score']==1 for tid in paired),
        paired_after_successes=sum(x['after_score']==1 for x in cases if x['task_id'] in paired),
        paired_before=totals(old_usage,paired), paired_after=totals(current_usage,paired),
        baseline_all=totals(old_usage,set(baseline)), observed_new_all=totals(current_usage,set(baseline)),
        cases=cases, historical_source_changes=changed_sources,
        accounting='Project and external repair separated. Only completed same-case pairs enter paired comparison; incomplete usage remains visible in observed_new_all.',
        pricing='Sensitivity estimates at historical tariff: input 0.8 CNY/M, output 2.8 CNY/M. Actual cached-input tariff and invoice unverified; the two estimates bound discount from none to cached input free.',
        inference='Eight-case historical paired regression, not a statistically conclusive quality or cost claim.')
    tmp = root/'comparison.json.tmp'
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    tmp.replace(root/'comparison.json')
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--wait', action='store_true')
    args = parser.parse_args()
    end = time.monotonic()+4*3600
    while True:
        report = summarize(args.root)
        status = read(args.root/'status.json') if (args.root/'status.json').exists() else {}
        if not args.wait or status.get('state')=='finished' or time.monotonic()>=end:
            print(json.dumps({k:report[k] for k in ('paired_complete','baseline_successes','paired_before_successes',
                                                   'paired_after_successes','historical_source_changes')}))
            return
        time.sleep(30)


if __name__=='__main__':
    main()
