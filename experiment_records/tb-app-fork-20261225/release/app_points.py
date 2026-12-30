import app_base,app_hard
def build():
    h=app_base.adapter()
    return app_hard.build()+[app_base.point(t,h) for t in app_base.POINTS if t not in app_hard.POINTS]
def run(pt,*args):
    return (app_hard if pt['task'] in app_hard.POINTS else app_base).run(pt,*args)
