"""Run an installed rendering helper using the already installed Chrome."""
import runpy,sys
from playwright.sync_api import BrowserType
original=BrowserType.launch
def launch(self,*args,**kwargs):
 if self.name=='chromium':kwargs.setdefault('channel','chrome')
 return original(self,*args,**kwargs)
BrowserType.launch=launch
script=sys.argv[1];sys.argv=sys.argv[1:];runpy.run_path(script,run_name='__main__')
