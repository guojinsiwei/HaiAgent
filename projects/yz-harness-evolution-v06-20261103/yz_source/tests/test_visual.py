import base64
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from PIL import Image
from python.visual import diagnostic_crops,image_metrics
from python.actions import click_points
from python.offline_demo import run

def image(color='white'):
    output=io.BytesIO();Image.new('RGB',(560,560),color).save(output,format='PNG');return output.getvalue()

class VisualTests(unittest.TestCase):
    def test_crop_contains_source_coordinates_and_raw_frame_provenance(self):
        raw=image();url='data:image/png;base64,'+base64.b64encode(raw).decode()
        images=[{'id':'F0','dataUrl':url},{'id':'F1','dataUrl':url}]
        crops=diagnostic_crops(images,{'E1':{'frame_ids':['F0','F1'],'action':{'points':[{'x':.5,'y':.5}]}}})
        self.assertEqual(len(crops),2)
        self.assertEqual(crops[0]['metadata']['box'],[.4,.4,.6,.6])
        self.assertEqual(crops[1]['metadata']['source_frame'],'F1')
        self.assertEqual(crops[0]['metadata']['source_sha256'],hashlib.sha256(raw).hexdigest())
        self.assertEqual(raw,image())
        self.assertEqual(click_points(['pyautogui.click(280, 140)'],(560,560))[0]['x'],.5)

    def test_pixel_metrics_do_not_claim_progress(self):
        metrics=image_metrics(image(),image())
        self.assertEqual(metrics['mean_absolute_difference'],0)
        self.assertEqual(metrics['changed_pixel_fraction'],0)
        self.assertNotIn('progress',metrics)
        self.assertGreater(image_metrics(image('black'),image())['mean_absolute_difference'],.99)

    def test_legacy_flags_cannot_enable_overlay_and_planner_retains_raw_crops(self):
        with tempfile.TemporaryDirectory() as folder:
            result=run(Path(folder)/'demo')
            self.assertEqual(result['visual_warnings'],0)
            self.assertEqual(len(result['overlay_files']),0)
            derived=Path(folder)/'demo'/'derived-views'
            self.assertEqual(len(list(derived.glob('planner-*.png'))),2)
            self.assertEqual(len(list(derived.glob('advisor-*.png'))),0)
            self.assertEqual(result['converter_updates'],4)
            self.assertEqual(result['semantic_transition_records'],3)
            self.assertEqual(set(result['role_counts']),{'planner','solver','monitor','converter','critic'})
            self.assertEqual(len(list(derived.glob('critic-*.png'))),0)

if __name__=='__main__':unittest.main()
