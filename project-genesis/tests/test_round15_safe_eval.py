import sys, tempfile, os, unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from genesis_engine.core import GvlError, RenderContext
from genesis_engine.safe_expr import evaluate_expression, ExpressionError, MAX_NODES
class SafeExpressionR15(unittest.TestCase):
    def setUp(self): self.c=RenderContext({'gvl':'1.1','canvas':{'width':32,'height':16}},32,16,0)
    def test_numeric_whitelist_works(self):
        a=np.asarray(self.c.eval('np.clip(np.exp(-abs(x-5)/3), 0, 1)')); self.assertEqual(a.shape,(16,32)); self.assertLess(float(a.max()),1.0001)
        self.assertTrue(np.array_equal(np.asarray(self.c.eval('np.minimum.reduce([x+1, x+2])')), self.c.env['x']+1))
        self.assertAlmostEqual(float(self.c.eval('1 > 0 ? 10 : 20')),10)
    def test_rejects_code_attribute_import_lambda_comprehension(self):
        bad=["__import__('os').system('true')", 'x.__class__', 'np.load("x")', 'lambda: 1', '[z for z in [1,2]]', 'open("x")', 'np.random.rand()', 'np.pi.__class__', 'x if 1 else 2 and (lambda:0)()', "eval('1')", 'exec("1")', 'getattr(np, "load")']
        for e in bad:
            with self.assertRaises((GvlError,ExpressionError),msg=e): self.c.eval(e)
    def test_rejects_resource_abuse_without_eval(self):
        for e in ['10 ** 9999', 'abs('*70+'x'+')'*70, '1+'*2500+'1', '['+','.join(['1']*2100)+']']:
            with self.assertRaises((GvlError,ExpressionError),msg=e[:40]): self.c.eval(e)
        with self.assertRaises((GvlError,ExpressionError)): self.c.eval('1'*12001)
        marker=os.path.join(tempfile.gettempdir(),'genesis_r15_safe_eval_marker')
        try: os.remove(marker)
        except FileNotFoundError: pass
        with self.assertRaises(GvlError): self.c.eval("1 ? __import__('os').system('touch "+marker+"') : 0")
        self.assertFalse(os.path.exists(marker))
if __name__=='__main__': unittest.main()
