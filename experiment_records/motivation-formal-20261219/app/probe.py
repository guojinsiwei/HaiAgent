from adapter import *
from concurrent.futures import ThreadPoolExecutor
cases={'cef9191_1':['spotify.show_following_artists'],'59fae45_1':['spotify.show_playlist_library'],'652485c_1':['spotify.show_liked_songs','spotify.show_song_library','spotify.show_album_library'],'6f4b9a5_1':['simple_note.search_notes'],'fd1f8fa_1':['spotify.show_song_queue','spotify.show_liked_songs'],'d194965_1':['simple_note.search_notes'],'552869a_1':['venmo.show_transactions'],'986aa4e_1':['todoist.show_projects'],'3aa1a22_1':['phone.search_text_messages']}
def run(t):
 with open_branch({'task':t}) as w:
  rows=[]
  for name in cases[t]:
   opts={p['name'] for p in doc(name)['parameters']}
   rows.append(w.step(canon(dict(api=name,args={'page_limit':3,'page_index':0} if 'page_index' in opts else {})))[:470])
  print(t,rows,flush=True)
if __name__=='__main__':
 with ThreadPoolExecutor(3) as ex:list(ex.map(run,cases))

