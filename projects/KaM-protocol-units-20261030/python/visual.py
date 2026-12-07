"""Deterministic screenshot-derived diagnostics.

Raw observations are never modified. Derived images have an explicit provenance
label and are excluded from Monitor/Critic evidence and native OpenCUA history.
"""
import base64
import hashlib
import io
import math
from PIL import Image, ImageChops, ImageStat


def _open(data):
    image=Image.open(io.BytesIO(data));image.load()
    return image.convert('RGB')


def _png(image):
    stream=io.BytesIO();image.save(stream,format='PNG');return stream.getvalue()


def image_metrics(current, previous=None):
    image=_open(current)
    result={'width':image.width,'height':image.height,
            'pixel_sha256':hashlib.sha256(str(image.size).encode()+image.tobytes()).hexdigest(),
            'measure':'RGB thumbnail absolute difference; not semantic progress or SSIM'}
    if previous is not None:
        prior=_open(previous)
        if prior.size==image.size:
            a=prior.resize((128,128),Image.Resampling.BILINEAR)
            b=image.resize((128,128),Image.Resampling.BILINEAR)
            diff=ImageChops.difference(a,b)
            result['mean_absolute_difference']=sum(ImageStat.Stat(diff).mean)/(3*255)
            channels=diff.split()
            maximum=ImageChops.lighter(channels[0],ImageChops.lighter(channels[1],channels[2]))
            result['changed_pixel_fraction']=sum(maximum.histogram()[25:])/(128*128)
    return result


def diagnostic_crops(images, evidence):
    """Two enlarged views of the latest clicked region, with explicit source coordinates."""
    if not evidence:return []
    latest=list(evidence.values())[-1];points=latest.get('action',{}).get('points',[])
    if not points:return []
    point=points[-1];x,y=point['x'],point['y']
    box=[max(0,x-.1),max(0,y-.1),min(1,x+.1),min(1,y+.1)]
    views=[]
    for frame_id in latest['frame_ids']:
        frame=next((f for f in images if f['id']==frame_id),None)
        if frame is None:continue
        raw=base64.b64decode(frame['dataUrl'].split(',',1)[1]);image=_open(raw)
        rect=(int(box[0]*image.width),int(box[1]*image.height),max(int(box[0]*image.width)+1,int(box[2]*image.width)),max(int(box[1]*image.height)+1,int(box[3]*image.height)))
        crop=image.crop(rect);crop.thumbnail((320,320))
        scale=min(2,640/max(crop.size));crop=crop.resize((max(1,int(crop.width*scale)),max(1,int(crop.height*scale))))
        views.append({'bytes':_png(crop),'metadata':{'kind':'diagnostic_crop','source_frame':frame_id,
            'source_sha256':hashlib.sha256(raw).hexdigest(),'box':box,'point':point,
            'semantics':'enlarged raw crop, not a full-screen action coordinate system'}})
    return views
