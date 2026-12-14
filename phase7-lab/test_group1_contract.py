import unittest
from group1_contract import parse_destination,provider_negative,destination_header,delete_observation
W,H=1170,2532
HEADER='level\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n'
def line(n,top,text,conf=95):
 return ''.join(f'5\t1\t1\t{n}\t{60+i*110}\t{top}\t100\t30\t{conf}\t{word}\n' for i,word in enumerate(text.split()))
class ContractTests(unittest.TestCase):
 def test_valid_local_listing_and_empty(self):
  for text in ('No Items','No Files','Fitness','On My iPhone is Empty'):
   d=parse_destination(HEADER+line(1,370,'On My iPhone')+line(2,1200,text),W,H)
   self.assertTrue(d['passed'])
 def test_reject_browse_transient_and_error(self):
  for raw in ('',HEADER,HEADER+line(1,370,'Browse')+line(2,820,'On My iPhone'),HEADER+line(1,370,'On My iPhone'),HEADER+line(1,370,'On My iPhone')+line(2,1200,'Fitness')+line(3,1300,'Content Unavailable'),HEADER+line(1,370,'On My iPhone',20)+line(2,1200,'Fitness'),HEADER+line(1,-1,'On My iPhone')+line(2,1200,'Fitness')):
   self.assertFalse(parse_destination(raw,W,H)['passed'])
 def test_loading_is_not_empty_listing(self):
  raw=HEADER+line(1,370,'On My iPhone')+line(2,1200,'On My iPhone is Empty')+line(3,1400,'LOADING')
  self.assertFalse(parse_destination(raw,W,H)['passed'])
 def test_each_delete_requires_new_frame_and_expected_state(self):
  for i,state in enumerate((None,'a','')):
   self.assertTrue(delete_observation(i,10,9,state,2.0))
   self.assertFalse(delete_observation(i,9,9,state,2.0))
   self.assertFalse(delete_observation(i,10,9,state,.05))
   self.assertFalse(delete_observation(i,10,9,'abc',2.0))
  self.assertFalse(delete_observation(1,10,9,'',2.0))
  self.assertFalse(delete_observation(2,10,9,'a',2.0))
  self.assertFalse(delete_observation(3,10,9,'',2.0))
 def test_provider_strict_negative(self):
  s='group1-provider-callback=1 domain=NSFileProviderErrorDomain code=-2001 count=-1\ngroup1-provider-unregistered-caller=1\ngroup1-provider-finished=0\n'
  self.assertTrue(provider_negative(s))
  for bad in ('',s.replace('-2001','-2002'),s.replace('count=-1','count=0'),s.replace('NSFileProviderErrorDomain','other'),s+'group1-provider-finished=1\n',s+s,s+'group1-failed=x code=1\n',s.replace('group1-provider-unregistered-caller=1\n','')):
   self.assertFalse(provider_negative(bad))
 def test_blank_or_invalid_header(self):
  self.assertIsNone(destination_header((1,1,1,b'1234','x')))
  self.assertIsNone(destination_header((W,H,1,b'\xff'*(W*H*4),'x')))
if __name__=='__main__':unittest.main()
