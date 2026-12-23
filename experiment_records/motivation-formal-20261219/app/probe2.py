from adapter import *
from concurrent.futures import ThreadPoolExecutor
def run(t):
 with open_branch({'task':t+'_1'}) as w:
  def q(name,f='',**a):
   x=w.step(canon(dict(api=name,fields=f.split(),args=a)))
   try:return json.loads(x)
   except Exception:return x[:200]
  def pages(name,f,n=4,**a):return [q(name,f,page_index=i,page_limit=5,**a) for i in range(n)]
  if t=='cef9191':
   r=pages('spotify.show_following_artists','artist_id follower_count')
  if t=='59fae45':
   lists=q('spotify.show_playlist_library','title playlist_id song_ids',page_limit=5,page_index=0)
   r=[(l,[q('spotify.show_song','genre',song_id=n) for n in l['song_ids'][:5]]) for l in lists[:3]]
  if t=='6f4b9a5':
   r=[q('simple_note.search_notes','note_id title pinned',query='liked songs',page_index=0,page_limit=5,**a) for a in ({},{'dont_reorder_pinned':True},{'pinned':True},{'pinned':False})]
  if t=='d194965':
   r=q('simple_note.show_note','content title',note_id=3084)
  if t=='fd1f8fa':
   r=[q('spotify.show_song_queue','song_id position'),pages('spotify.show_liked_songs','song_id'),*[q('spotify.show_song_privates','song_id is_liked',song_id=i) for i in (19,26,103)]]
  if t=='552869a':
   r=[q('venmo.show_transactions','description amount created_at',query=word,page_index=0,page_limit=5) for word in ('phone','bill','phone bill','mobile')]
  if t=='986aa4e':
   r=[q('todoist.show_projects','name project_id num_tasks',page_index=0,page_limit=5),q('todoist.show_tasks',project_id=280),w.goal]
  if t=='3aa1a22':
   r=pages('phone.search_text_messages','text_message_id sender sent_at',3,query='splitwise')
  if t=='652485c':
   r=[pages('spotify.show_liked_songs','song_id',3),pages('spotify.show_song_library','song_id',3),pages('spotify.show_album_library','album_id song_ids',2)]
  print(t,canon(r)[:1310],flush=True)
if __name__=='__main__':
 with ThreadPoolExecutor(4) as ex:list(ex.map(run,['cef9191','59fae45','6f4b9a5','fd1f8fa','d194965','552869a','986aa4e','3aa1a22','652485c']))

