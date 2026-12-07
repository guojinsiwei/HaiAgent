import io,unittest
from types import SimpleNamespace
from PIL import Image
from qemu_frame import capture_frame
class Fake:
    def __init__(self,outputs,command_code=0):self.outputs=list(outputs);self.command_code=command_code;self.commands=[]
    def exec_run(self,args,**kwargs):
        self.commands.append(args)
        if args[0]=='/bin/cat':
            code,value=self.outputs.pop(0) if len(self.outputs)>1 else self.outputs[0]
            return SimpleNamespace(exit_code=code,output=(value,b''))
        return SimpleNamespace(exit_code=self.command_code if args[0]=='/bin/sh' else 0,output=b'')
class Tests(unittest.TestCase):
    def test_missing_and_partial_file_then_valid(self):
        stream=io.BytesIO();Image.new('RGB',(40,30),'white').save(stream,format='PNG');png=stream.getvalue()
        c=Fake([(1,b''),(0,png[:20]),(0,png)])
        self.assertEqual(capture_frame(c,timeout=1,poll_interval=.001),png)
        self.assertEqual(sum(x[0]=='/bin/sh' for x in c.commands),1)
        self.assertEqual(c.commands[-1][0],'/bin/rm')
    def test_timeout_fails_and_cleans(self):
        c=Fake([(1,b'')])
        with self.assertRaisesRegex(RuntimeError,'did not become readable'):capture_frame(c,timeout=0)
        self.assertEqual(c.commands[-1][0],'/bin/rm')
    def test_command_failure_is_not_replayed(self):
        c=Fake([],1)
        with self.assertRaisesRegex(RuntimeError,'command failed'):capture_frame(c)
        self.assertEqual(sum(x[0]=='/bin/sh' for x in c.commands),1)
        self.assertEqual(c.commands[-1][0],'/bin/rm')
    def test_oversized_fails_and_cleans(self):
        c=Fake([(0,b'a'*(16*1024*1024+1))])
        with self.assertRaisesRegex(RuntimeError,'size'):capture_frame(c)
        self.assertEqual(c.commands[-1][0],'/bin/rm')
if __name__=='__main__':unittest.main()
