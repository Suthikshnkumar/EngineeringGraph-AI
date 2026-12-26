import unittest
from engineeringgraph.graph import Graph,compute,parsed,UNITS

class GraphTests(unittest.TestCase):
    def setUp(self):
        self.g=Graph()
        self.g.set_variable("load",12,"kN","sheet 1")
        self.g.set_variable("capacity",15000,"N","catalog 2")
        self.g.add_constraint("capacity_check","load","<=","capacity",True,"criterion A","capacity requirement")

    def test_unit_conversion(self):
        self.assertTrue(self.g.check()["registered_hard_gate"])
        self.g.set_variable("load",20,"kN","sheet 1, revised")
        self.assertFalse(self.g.check()["registered_hard_gate"])
        self.assertEqual(self.g.check()["checks"][0]["status"],"fail")

    def test_dimensions(self):
        self.g.add_constraint("bad","load","<=","3*m",True,"example","dimension mismatch")
        self.assertEqual(self.g.check_one("bad")["status"],"unknown")
        self.assertFalse(self.g.check()["registered_hard_gate"])

    def test_external_unresolved(self):
        self.g.add_constraint("clash","0","external","0",True,"drawing","needs geometric verification")
        self.assertEqual(self.g.check_one("clash")["status"],"unknown")
        self.assertIsNone(self.g.optimize({"capacity":[12000,15000]},"capacity")["best"])

    def test_optimization(self):
        result=self.g.optimize({"capacity":[10000,12000,15000]},"capacity")
        self.assertEqual(result["feasible_registered"],2)
        self.assertEqual(result["best"]["values"],{"capacity":12000})
        self.assertEqual(self.g.variables["capacity"]["value"],15000) # not automatically applied

    def test_safe_parser(self):
        with self.assertRaises(ValueError): compute(parsed("__import__('os').system('echo bad')"),UNITS)
        with self.assertRaises(ValueError): compute(parsed("1*m + 1*s"),UNITS)
        with self.assertRaises(ValueError): compute(parsed("sqrt(m)"),UNITS)
        self.assertAlmostEqual(compute(parsed("sqrt(4*m^2)"),UNITS).value,2)
        self.assertFalse(Graph().check()["registered_hard_gate"])

    def test_immutable_constraint(self):
        with self.assertRaises(ValueError): self.g.add_constraint("capacity_check","0","<=","1",True,"x","y")

if __name__=="__main__": unittest.main()
