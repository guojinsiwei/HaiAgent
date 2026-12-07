"""Idempotent official Clipper permission setup and read-only grading recovery."""
import time
def ensure_permissions(controller):
 from android_world.env import adb_utils,tools
 adb_utils.launch_app('clipper',controller)
 tool=tools.AndroidToolController(env=controller)
 for _ in range(4):
  elements=controller.get_ui_elements()
  labels={getattr(x,'text',None) for x in elements}
  if 'Continue' in labels:tool.click_element('Continue');time.sleep(2);continue
  if 'OK' in labels:tool.click_element('OK');time.sleep(2);continue
  return
 raise RuntimeError('Clipper permission setup did not settle; no model call allowed')
def install():
 from android_world.env import adb_utils
 if getattr(adb_utils,'_suz_clipper_read_recovery',False):return
 original=adb_utils.get_clipboard_contents
 def read(controller):
  try:return original(controller)
  except RuntimeError as error:
   if 'Clipper app must be in the foreground' not in str(error):raise
   # Only foreground/permission changes, never clipboard writes or invented values.
   ensure_permissions(controller);return original(controller)
 adb_utils.get_clipboard_contents=read;adb_utils._suz_clipper_read_recovery=True
