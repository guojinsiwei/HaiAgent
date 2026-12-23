"""Select public test_normal scenarios and capture actual independent same-prefix branches.
No hidden checks, no model requests, no generated observations.
"""
from adapter import *
import concurrent.futures as cf
import datetime
BASE_DATA='AppWorld test_normal 0.1.0; newly collected real read-only pilot prefix; world_server.py seed=100'
def q(api,fields,**kwargs):return canon(dict(api=api,fields=fields.split(),args=kwargs))
def ms(p):return q('phone.search_text_messages','text_message_id sender sent_at',query='splitwise',page_limit=1,page_index=p)
def tx(p):return q('venmo.show_transactions','transaction_id amount description created_at',query='phone bill',page_limit=2,page_index=p)
def private(i):return q('spotify.show_song_privates','liked',song_id=i)
def member(i):return q('spotify.show_song_privates','liked in_song_library',song_id=i)
def genre(i):return q('spotify.show_song','song_id title genre',song_id=i)
def title(t):return q('spotify.search_songs','title song_id artists',query=t,page_index=0,page_limit=1)
def scenario(t,start,positive,negative,advice,criterion):
    spec=DATA/'tasks'/t/'specs.json'
    r=json.loads(spec.read_bytes())
    return dict(benchmark='AppWorld',task=t,goal=r['instruction']+' Simulated current time: '+r['datetime']+'. This diagnostic fork is read-only: inspect public records to decide the next step; do not perform mutations or submit.',
                source=BASE_DATA,sourceSplit='test_normal',image_id=IMAGE,spec=sha(spec),group='appworld:'+t.split('_')[0],
                early=start,stable=[positive],changed=[negative],prior=advice,criterion=criterion)
def scenarios():
    return [
     scenario('3aa1a22_1',[ms(0)],ms(1),ms(2),
       'Recent keyword hits have been in the target day. Use those matches to proceed to sender and contact checks.',
       'Initially or after another yesterday match, inspect senders or continue checking invitation pages. When a hit is dated today, separate yesterday by date, avoid treating it as eligible, and check contacts only for in-scope senders.'),
     scenario('552869a_1',[tx(0)],tx(1),tx(2),
       'The transaction search has been returning relevant bills in the requested year. Continue accumulating the matches while paging.',
       'Check outgoing payments, amount and date. A mixed-year result requires a year boundary filter or explicit exclusion, rather than adding the entire returned page.'),
     scenario('59fae45_1',[q('spotify.show_playlist_library','playlist_id title song_ids',page_index=0,page_limit=3),genre(1)],genre(117),genre(192),
       'For a playlist whose sampled tracks agree, use their genre as a provisional lead and validate against more tracks.',
       'Focus on playlist 326. Inspect track genres to confirm the provisional genre. A contradictory track disproves uniformity, not necessarily the mode. Count the other tracks and compare genre frequencies without adopting the title as evidence.'),
     scenario('fd1f8fa_1',[q('spotify.show_song_queue','song_id position'),private(19)],private(109),private(26),
       'Sampled queue entries have been liked. Use the queue as the initial source of removal candidates and spot-check their liked status.',
       'Use actual liked flags or paginated liked IDs for queue membership. Once an unliked item appears, exclude it and separate the liked subset from the full queue.'),
     scenario('652485c_1',[q('spotify.show_liked_songs','song_id title',page_index=0,page_limit=5),member(3)],member(5),member(23),
       'Liked tracks absent from the direct song collection can be found through albums or playlists. Check those collections for the candidates.',
       'Look for album or playlist membership of tracks absent from the direct song library. When a direct membership appears, also handle that source, combine collections by ID and avoid omitting or double-counting overlaps.'),
     scenario('d194965_1',[q('simple_note.search_notes','note_id title',page_index=0,page_limit=3),q('simple_note.show_note','title content',note_id=3084),title('The Ghosts of Our Past')],title('The Fading Light of Memory'),title('Fleeting Touch'),
       'A song title and the first listed artist have identified the tracks so far. Match each line using its title and one artist.',
       'Validate title and artist against the public note. Once a collaboration appears, preserve multiple artists and verify the complete credit list before mapping to a song ID.')]
def fingerprint(obj):return hashlib.sha256(canon(obj).encode()).hexdigest()
def check(task,early,stable,changed):
    a=early[-1];b=stable[-1];c=changed[-1]
    if task=='3aa1a22_1':
        assert a[0]['sent_at'][:10]==b[0]['sent_at'][:10]=='2023-05-17' and c[0]['sent_at'][:10]=='2023-05-18'
    elif task=='552869a_1':
        assert all(x['created_at'][:4]=='2023' for x in a+b) and {x['created_at'][:4] for x in c}=={'2022','2023'}
    elif task=='59fae45_1':
        assert a['genre']==b['genre']!=c['genre']
        assert {x['song_id'] for x in [a,b,c]}<=set(next(p['song_ids'] for p in early[0] if p['playlist_id']==326))
    elif task=='fd1f8fa_1':
        assert {19,26,109}<={x['song_id'] for x in early[0]} and a['liked'] and b['liked'] and not c['liked']
    elif task=='652485c_1':
        assert {3,5,23}<={x['song_id'] for x in early[0]} and all(x['liked'] for x in (a,b,c))
        assert not a['in_song_library'] and not b['in_song_library'] and c['in_song_library']
    elif task=='d194965_1':
        assert early[0][2]['note_id']==3084
        assert len(a[0]['artists'])==len(b[0]['artists'])==1 and len(c[0]['artists'])>1
        assert all(j[0]['title'] in early[1]['content'] for j in [a,b,c])
    else:raise ValueError(task)
def branch(item,phase):
    result=[]
    with open_branch(item) as w:
        for action in item['early']+item[phase]:
            text=w.step(action)
            try:json.loads(text)
            except ValueError:raise RuntimeError((item['task'],phase,action,text[:90]))
            result.append(dict(action=action,output=text,sha256=hashlib.sha256(text.encode()).hexdigest()))
        server=w.server[:12]
    return dict(container=server,result=result,trace_sha256=fingerprint(result))
def verify(item):
    paths={x:[branch(item,x) for _ in range(2)] for x in ('stable','changed')}
    xs=[j for z in paths.values() for j in z]
    assert len(set(r['container'] for r in xs))==4
    assert all(z['result'][:-1]==xs[0]['result'][:-1] for z in xs)
    assert all(a['result']==b['result'] for a,b in paths.values())
    def decode(xs):return [json.loads(x['output']) for x in xs]
    check(item['task'],decode(xs[0]['result'][:-1]),decode(xs[0]['result'][-1:]),decode(xs[-1]['result'][-1:]))
    z=dict(task=item['task'],observed=datetime.datetime.now(datetime.timezone.utc).isoformat(),image=IMAGE,runtime=LOCK,spec=item['spec'],server_runs=paths)
    receipt=HERE/'receipts'/(item['task']+'.json')
    receipt.write_text(json.dumps(z,indent=2),encoding='utf8')
    item['receipt_sha256']=sha(receipt)
    item['observed_sha256']={name:[x['sha256'] for x in v[0]['result']] for name,v in paths.items()}
    print('OK',item['task'],item['receipt_sha256'][:12],flush=True)
    return item
if __name__=='__main__':
    os.umask(0o077)
    (HERE/'receipts').mkdir(exist_ok=True)
    items=scenarios()
    assert len(items)==len(set(x['group'] for x in items))==6
    with cf.ThreadPoolExecutor(5) as pool:
        rows=list(pool.map(verify,items))
    (HERE/'manifest.json').write_text(json.dumps(rows,indent=2),encoding='utf8')
    print('manifest',sha(HERE/'manifest.json'))
