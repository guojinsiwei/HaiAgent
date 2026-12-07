"""Aggregate the four independent, completed reviews without changing any store."""
from pathlib import Path
import json

ARMS = ('full', 'without_local', 'without_task', 'without_collaboration')


def collect(directory):
    rows = []
    for arm in ARMS:
        root = directory / arm
        result = json.loads((root / 'summary.json').read_bytes())
        selection = json.loads((root / 'selection.json').read_bytes())
        search = root / 'learning/history-search.json'
        history = json.loads(search.read_bytes()) if search.exists() else {}
        candidate = result.get('learning', {}).get('candidate', {})
        rows.append({
            'arm': arm, 'model': result['model'],
            'status': result.get('learning', {}).get('status'),
            'error': result.get('error'),
            'actual_requests': result.get('actual_requests', 0),
            'charged_or_reserved_cny': result.get('reserved_or_spent_cny', 0),
            'scored_training_sources': len(selection['history']),
            'direct_source_indices': [x['index'] for x in selection['selected']],
            'history_searched': history.get('searched', 0),
            'history_matches': len(history.get('matched_sha256', [])),
            'decisions': result.get('decisions', []),
            'candidate_id': result.get('candidate_id'),
            'graph_diff': result.get('graph_diff'),
            'candidate_experiences': len(candidate.get('experiences', [])),
            'published': result['published'], 'gui_actions': result['gui_actions'],
        })
    return {'arms': rows, 'actual_requests': sum(r['actual_requests'] for r in rows),
            'charged_or_reserved_cny': sum(r['charged_or_reserved_cny'] for r in rows),
            'recorded_graph_changes': sum(bool(r['graph_diff'] and r['graph_diff']['changed']) for r in rows),
            'published': False, 'gui_actions': 0,
            'method': 'Targeted diagnostic review of original per-arm training trajectories; no held-out benefit claim'}


if __name__ == '__main__':
    import sys
    root = Path(sys.argv[1]).resolve()
    result = collect(root)
    (root / 'final-summary.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(result, ensure_ascii=False))
