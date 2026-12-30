import tb_hard,tb_mid,tb_early,path_tb
def build():
    hard=tb_hard.build()
    mid=next(p for p in tb_mid.build() if p['task']=='log-summary-date-ranges')
    early=tb_early.point(*tb_early.POINTS[0])
    return hard+[mid,dict(early,benchmark='tb21')]
def run(pt,*args):
    if pt['task']=='raman-fitting':return path_tb.run(pt,*args)
    return (tb_hard if pt['task'] in tb_hard.RESTORE else tb_mid).run(pt,*args)
