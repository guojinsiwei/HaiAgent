"""Official setup text matching and click use one immutable UI-element list."""
import time
def install():
 from android_world.env import actuation,json_action
 if getattr(actuation,'_suz_stable_setup_click',False):return
 def click(element_text,env,case_sensitive=False):
  deadline=time.monotonic()+10
  while time.monotonic()<deadline:
   elements=env.get_ui_elements()
   index,distance=actuation._find_target_element(elements,element_text,case_sensitive)
   if index>=0 and distance<=1:
    return actuation.execute_adb_action(json_action.JSONAction(action_type='click',index=index),elements,(0,0),env)
   time.sleep(.5)
  raise ValueError('Target text "'+element_text+'" not found.')
 actuation.find_and_click_element=click;actuation._suz_stable_setup_click=True
