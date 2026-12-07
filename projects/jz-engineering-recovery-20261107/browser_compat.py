"""Literal key-name normalization at the Playwright boundary."""
import re

def key_name(key):
    return '+'.join(part.upper() if re.fullmatch(r'f(?:[1-9]|1[0-9]|2[0-4])',part,re.I) else part for part in key.split('+'))

def install():
    from playwright.sync_api import Keyboard
    if getattr(Keyboard.press,'jz_engineering_compat',False):return
    raw=Keyboard.press
    def press(self,key,*args,**kwargs):return raw(self,key_name(key),*args,**kwargs)
    press.jz_engineering_compat=True
    Keyboard.press=press
