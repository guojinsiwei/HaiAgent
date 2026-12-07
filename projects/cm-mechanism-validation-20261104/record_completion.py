"""Append this study's completed evidence to canonical status without changing old results."""
from pathlib import Path
import hashlib,json
r=Path(__file__).resolve().parent
result=json.loads((r/'RESULT.json').read_bytes())
p=r.parent/'yz-harness-evolution-v06-20261103/artifacts/STATUS.json'
d=json.loads(p.read_bytes())
d['mechanism_validation_20261104']={
    'status':result['status'],'report':'../../cm-mechanism-validation-20261104/RESULT.txt',
    'runtime_sha256':result['runtime_sha256'],'real_requests':8,'settled_cny':result['settled_cny'],
    'reserved_cny':0,'gui_actions':0,'train_task':'WebArena160','heldout_task':'WebArena694',
    'normal_unique_slices':1,'failure_unique_slices':1,'failure_repeated_pairs':3,
    'native_gate_passed':8,'failure_pairs':{'wins':1,'losses':2,'ties':0},
    'action_quality_pairs':{'wins':0,'losses':0,'ties':3},'normal_pair':'tie',
    'natural_cross_task_recall_verified':True,'positive_local_quality_benefit_proven':False,
    'task_level_benefit_proven':False,'candidate_published':False,'study_process_running':False,
    'formal_queues_stay_stopped':True,'evidence_archive_sha256':'d0203283128bb107fc4f9594c32a3525a3487d6303c9a17efb961a284a52da59'}
p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
names=['RESULT.txt','RESULT.json','blind-packets.json','blind-scores.json','blind-scores.sha256',
       'blind-mapping.json','QUALITY-RUBRIC.txt','PLAN.txt','final-verification.json','live-status.json',
       'summarize_results.py','freeze_blind_scores.py','record_completion.py','extract_results.py']
manifest={name:hashlib.sha256((r/name).read_bytes()).hexdigest() for name in names}
(r/'review-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
assert d['validation']['passed']==491 and d['activation']['published_candidate_count']==0
print(json.dumps({'status_recorded':True,'review_files':len(manifest),'previous_tests_preserved':491}))
