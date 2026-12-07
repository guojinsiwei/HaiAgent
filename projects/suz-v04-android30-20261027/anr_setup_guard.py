"""Dismiss only Android's system ANR Wait dialog during official initialization."""
import re,xml.etree.ElementTree as ET
def wait_button(xml):
 root=ET.fromstring(xml)
 nodes=list(root.iter('node'))
 if not any(n.get('resource-id')=='android:id/alertTitle' and n.get('package')=='android' and n.get('text') in {"Process system isn't responding","System UI isn't responding"} for n in nodes):return None
 for n in nodes:
  if n.get('resource-id')=='android:id/aerr_wait' and n.get('package')=='android':
   values=list(map(int,re.findall(r'\d+',n.get('bounds',''))))
   if len(values)==4:return ((values[0]+values[2])//2,(values[1]+values[3])//2)
 return None
def dismiss(controller):
 from ui_capture import fresh_xml
 from android_world.env import adb_utils
 point=wait_button(fresh_xml())
 if point is None:return False
 adb_utils.tap_screen(*point,controller)
 return True
