import unittest
from sampling_selection import select_cases

def row(name,kind,changed=False,eligible=True):
    return {'case':{'case_id':name,'kind':kind},'input_changed':changed,'eligible':eligible}

class SelectionTests(unittest.TestCase):
    def test_late_exposure_is_kept_with_normal_control_and_failure(self):
        result=select_cases([row('early1','normal'),row('early2','normal'),row('failed','failure'),row('later-vlc','normal',True)])
        self.assertTrue(result['ready'])
        self.assertEqual([c['case_id'] for c in result['cases']],['later-vlc','early1','failed'])
    def test_unexposed_and_unaccepted_are_not_coverage(self):
        self.assertFalse(select_cases([row('n','normal'),row('f','failure'),row('rejected','normal',True,False)])['ready'])
    def test_both_categories_are_required(self):
        self.assertFalse(select_cases([row('n','normal',True)])['ready'])
    def test_at_most_two_per_category(self):
        result=select_cases([row(str(i),'normal' if i%2 else 'failure',True) for i in range(10)])
        self.assertTrue(result['ready']);self.assertEqual(len(result['cases']),4)

if __name__=='__main__':unittest.main()
