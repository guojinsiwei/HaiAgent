from adapter import *
from concurrent.futures import ThreadPoolExecutor
def run(t):
 with open_branch({'task':t+'_1'}) as w:
  def q(name,f='',**a):
   x=w.step(canon(dict(api=name,fields=f.split(),args=a)))
   try:return json.loads(x)
   except Exception:return x[:200]
  if t=='552869a':
   r=[q('venmo.show_transactions','description amount created_at',query='phone bill',page_index=j,page_limit=2) for j in (0,1,2,3)]
  if t=='3aa1a22':
   r=[q('phone.search_text_messages','sent_at text_message_id',query='splitwise',page_index=j,page_limit=1) for j in (0,1,2)]
  if t=='d194965':
   r=[q('spotify.search_songs','song_id title artists',query=word,page_index=0,page_limit=2) for word in ('The Ghosts of Our Past','The Fading Light of Memory','Fleeting Touch','Bleeding Sun','Bitter Haze')]
  if t=='fd1f8fa':
   r=[q('spotify.show_song_privates','liked',song_id=i) for i in (19,26,109)]
  if t=='6f4b9a5':
   r=[q('simple_note.search_notes','note_id title pinned',query='liked songs',page_index=j,page_limit=1) for j in (0,1,2)]
  if t=='652485c':
   r=[q('spotify.show_song_privates','liked in_song_library',song_id=i) for i in (3,5,23)]
  if t=='cef9191':
   r=[q('spotify.show_following_artists','artist_id name follower_count',page_index=j,page_limit=1) for j in (0,1,2)]
  print(t,canon(r)[:1210],flush=True)
if __name__=='__main__':
 with ThreadPoolExecutor(4) as ex:list(ex.map(run,['552869a','3aa1a22','d194965','fd1f8fa','6f4b9a5','652485c','cef9191']))

