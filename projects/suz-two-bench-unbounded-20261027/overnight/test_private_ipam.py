import unittest
from private_ipam import choose_subnet
class Allocation(unittest.TestCase):
 def test_32_nonoverlapping_networks_bypass_default_pool(self):
  occupied=['172.17.0.0/16','192.168.0.0/16'];allocated=[]
  for _ in range(32):
   net=choose_subnet(occupied);self.assertTrue(all(not net.overlaps(old) for old in allocated));self.assertGreaterEqual(net.num_addresses-2,8);allocated.append(net);occupied.append(str(net))
 def test_respects_existing_private_ranges(self):
  self.assertEqual(str(choose_subnet(['10.253.0.0/24'])),'10.253.1.0/28')
 def test_exhaustion_is_explicit(self):
  with self.assertRaises(RuntimeError):choose_subnet(['10.253.0.0/16'])
if __name__=='__main__':unittest.main()
