from pathlib import Path
import json,collections
R=Path(__file__).resolve().parent
source=json.loads((R/'task-1/collaboration-learning/source.json').read_bytes())
data=json.loads((R/'learning-recovery-r3/collaboration-learning/input.json').read_bytes())
print(json.dumps({'native_event_counts':dict(collections.Counter(x.get('type') for x in source['events'])),
    'shown_event_counts':dict(collections.Counter(x['value'].get('type') for x in data['events'])),
    'coverage':data['coverage'],'reference_contract':data.get('reference_contract')}))
print('reflection_status', (R/'learning-recovery-r3/collaboration-learning/status.json').read_text() if (R/'learning-recovery-r3/collaboration-learning/status.json').exists() else 'running')
cfg=json.loads((R/'validation-source-task2-enforce/config.json').read_bytes());print('validation_mode',cfg['collaboration_evolution']['mode'])
