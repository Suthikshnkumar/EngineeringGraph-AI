"""A bounded, evidence-linked numerical constraint graph. No Python eval."""
from __future__ import annotations

import ast
import itertools
import math
import re
from dataclasses import dataclass

# Dimensions: mass, length, time, electric current, temperature.
D0 = (0, 0, 0, 0, 0)
@dataclass(frozen=True)
class Q:
    value: float
    dim: tuple = D0

    def __post_init__(self):
        if not math.isfinite(self.value):
            raise ValueError("Non-finite result")

    def add(self, other, sign=1):
        if self.dim != other.dim:
            raise ValueError("Dimension mismatch")
        return Q(self.value + sign * other.value, self.dim)

    def mul(self, other, sign=1):
        value = self.value * other.value if sign == 1 else self.value / other.value
        return Q(value, tuple(a + sign*b for a,b in zip(self.dim,other.dim)))

    def pow(self, p):
        if p.dim != D0 or abs(p.value)>8:
            raise ValueError("Exponent must be dimensionless and bounded")
        dim = tuple(a*p.value for a in self.dim)
        if any(abs(a-round(a))>1e-9 for a in dim):
            raise ValueError("Non-integral physical dimension")
        try:
            return Q(float(self.value ** p.value), tuple(round(a) for a in dim))
        except (TypeError, OverflowError) as e:
            raise ValueError("Invalid power") from e

UNITS = {
    "kg": Q(1,(1,0,0,0,0)), "g": Q(.001,(1,0,0,0,0)),
    "lb": Q(.45359237,(1,0,0,0,0)), "m": Q(1,(0,1,0,0,0)),
    "mm": Q(.001,(0,1,0,0,0)), "cm": Q(.01,(0,1,0,0,0)),
    "km": Q(1000,(0,1,0,0,0)), "inch": Q(.0254,(0,1,0,0,0)),
    "ft": Q(.3048,(0,1,0,0,0)), "s": Q(1,(0,0,1,0,0)),
    "min": Q(60,(0,0,1,0,0)), "h": Q(3600,(0,0,1,0,0)),
    "A":Q(1,(0,0,0,1,0)), "mA":Q(.001,(0,0,0,1,0)),
    "K":Q(1,(0,0,0,0,1)), "delta_degC":Q(1,(0,0,0,0,1)),
    "N":Q(1,(1,1,-2,0,0)), "kN":Q(1000,(1,1,-2,0,0)),
    "lbf":Q(4.4482216152605,(1,1,-2,0,0)), "kip":Q(4448.2216152605,(1,1,-2,0,0)),
    "Pa":Q(1,(1,-1,-2,0,0)), "kPa":Q(1000,(1,-1,-2,0,0)),
    "MPa":Q(1e6,(1,-1,-2,0,0)), "GPa":Q(1e9,(1,-1,-2,0,0)),
    "psi":Q(6894.757293168,(1,-1,-2,0,0)), "ksi":Q(6894757.293168,(1,-1,-2,0,0)),
    "J":Q(1,(1,2,-2,0,0)), "kJ":Q(1000,(1,2,-2,0,0)),
    "W":Q(1,(1,2,-3,0,0)), "kW":Q(1000,(1,2,-3,0,0)),
    "MW":Q(1e6,(1,2,-3,0,0)), "V":Q(1,(1,2,-3,-1,0)),
    "kV":Q(1000,(1,2,-3,-1,0)), "ohm":Q(1,(1,2,-3,-2,0)),
    "mohm":Q(.001,(1,2,-3,-2,0)), "Hz":Q(1,(0,0,-1,0,0)),
    "L":Q(.001,(0,3,0,0,0)), "gal_us":Q(.003785411784,(0,3,0,0,0)),
    "cfm":Q(.3048**3/60,(0,3,-1,0,0)), "gpm":Q(.003785411784/60,(0,3,-1,0,0)),
    "pct":Q(.01), "rad":Q(1), "deg":Q(math.pi/180),"dimensionless":Q(1),
    "pi":Q(math.pi),
}
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")

def parsed(expression):
    if not isinstance(expression,str) or len(expression)>1200:
        raise ValueError("Expression must be text of at most 1200 characters")
    tree = ast.parse(expression.replace("^","**"),mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 128:
        raise ValueError("Expression too complex")
    return tree.body

def compute(node, env):
    if isinstance(node,ast.Constant) and type(node.value) in (int,float):
        return Q(float(node.value))
    if isinstance(node,ast.Name):
        if node.id not in env:
            raise ValueError(f"Unknown quantity: {node.id}")
        return env[node.id]
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
        val=compute(node.operand,env)
        return Q(-val.value if isinstance(node.op,ast.USub) else val.value,val.dim)
    if isinstance(node,ast.BinOp):
        a,b=compute(node.left,env),compute(node.right,env)
        if isinstance(node.op,ast.Add): return a.add(b)
        if isinstance(node.op,ast.Sub): return a.add(b,-1)
        if isinstance(node.op,ast.Mult): return a.mul(b)
        if isinstance(node.op,ast.Div): return a.mul(b,-1)
        if isinstance(node.op,ast.Pow): return a.pow(b)
    if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and not node.keywords:
        if node.func.id in ("abs","sqrt") and len(node.args)==1:
            a=compute(node.args[0],env)
            return Q(abs(a.value),a.dim) if node.func.id=="abs" else a.pow(Q(.5))
        if node.func.id in ("min","max") and 1<=len(node.args)<=12:
            args=[compute(n,env) for n in node.args]
            if any(a.dim!=args[0].dim for a in args):
                raise ValueError("Dimension mismatch")
            return (min if node.func.id=="min" else max)(args,key=lambda q:q.value)
    raise ValueError("Unsupported expression; use arithmetic, names, abs, sqrt, min, max")

def value(value,unit):
    return Q(float(value)).mul(compute(parsed(unit or "1"),UNITS))

class Graph:
    def __init__(self):
        self.variables={}
        self.constraints={}

    def set_variable(self,name,value_,unit,evidence):
        if not NAME.fullmatch(name) or name in UNITS:
            raise ValueError("Invalid or reserved variable name")
        if not evidence.strip():
            raise ValueError("Source or design assumption required")
        if name not in self.variables and len(self.variables)>=250:
            raise ValueError("Variable limit reached")
        if len(unit)>80 or len(evidence)>1000: raise ValueError("Unit/evidence too long")
        q=value(value_,unit)
        self.variables[name]={"value":float(value_),"unit":unit,"evidence":evidence,"q":q}
        return {"name":name,"si_value":q.value,"dimension":q.dim}

    def add_constraint(self,id,lhs,op,rhs,hard,evidence,description):
        if not NAME.fullmatch(id) or op not in ("<=",">=","==","<",">","external"):
            raise ValueError("Invalid constraint ID or operator")
        if id not in self.constraints and len(self.constraints)>=300:
            raise ValueError("Constraint limit reached")
        if not evidence.strip() or len(evidence)>1000 or len(description)>1000:
            raise ValueError("A bounded source reference/description is required")
        deps=[]
        if op!="external":
            deps=sorted({n.id for e in (lhs,rhs) for n in ast.walk(parsed(e))
                         if isinstance(n,ast.Name) and n.id not in UNITS and n.id not in ("sqrt","abs","min","max")})
        if id in self.constraints:
            raise ValueError("Constraint IDs are immutable; use a new ID for a correction")
        self.constraints[id]={"lhs":lhs,"op":op,"rhs":rhs,"hard":bool(hard),"evidence":evidence,
                              "description":description,"dependencies":deps}
        return self.check_one(id)

    def env(self,overrides=None):
        vals={name:v["q"] for name,v in self.variables.items()}
        if overrides:
            for name,val in overrides.items():
                if name not in self.variables: raise ValueError(f"Unknown variable {name}")
                vals[name]=value(val,self.variables[name]["unit"])
        return {**UNITS,**vals}

    def check_one(self,id,env=None):
        c=self.constraints[id]
        if c["op"]=="external":
            return {"id":id,"hard":c["hard"],"status":"unknown","reason":"Requires external engineering verification"}
        try:
            env=env if env is not None else self.env()
            a,b=compute(parsed(c["lhs"]),env),compute(parsed(c["rhs"]),env)
            if a.dim!=b.dim: raise ValueError("Dimension mismatch")
            ops={"<=":lambda x,y:x<=y,">=":lambda x,y:x>=y,"<":lambda x,y:x<y,">":lambda x,y:x>y,
                 "==":lambda x,y:math.isclose(x,y,rel_tol=1e-9,abs_tol=0)}
            return {"id":id,"hard":c["hard"],"status":"pass" if ops[c["op"]](a.value,b.value) else "fail",
                    "lhs_si":a.value,"rhs_si":b.value,"dimension":a.dim,"dependencies":c["dependencies"]}
        except (ValueError,ArithmeticError,SyntaxError,TypeError) as e:
            return {"id":id,"hard":c["hard"],"status":"unknown","reason":str(e)[:300]}

    def check(self,env=None):
        rows=[self.check_one(id,env) for id in self.constraints]
        hard=[r for r in rows if r["hard"]]
        return {"registered_hard_gate":bool(hard) and all(r["status"]=="pass" for r in hard),
                "counts":{s:sum(r["status"]==s for r in rows) for s in ("pass","fail","unknown")},
                "checks":rows,"scope":"Checks only declared numerical requirements; not engineering certification."}

    def snapshot(self):
        return {"variables":{k:{x:y for x,y in v.items() if x!="q"} for k,v in self.variables.items()},
                "constraints":self.constraints,"verification":self.check()}

    def optimize(self, candidates, objective):
        if not isinstance(candidates,dict) or not candidates or len(candidates)>8:
            raise ValueError("Supply 1–8 finite discrete candidate-variable lists")
        if any(not isinstance(v,list) or not v for v in candidates.values()):
            raise ValueError("Each candidate list must be nonempty")
        n=math.prod(len(v) for v in candidates.values())
        if n>5000: raise ValueError("At most 5000 candidate combinations")
        obj=parsed(objective)
        best=None; feasible=0
        for values in itertools.product(*candidates.values()):
            overrides=dict(zip(candidates,values))
            try:
                env=self.env(overrides)
                if not self.check(env)["registered_hard_gate"]: continue
                score=compute(obj,env).value
            except (ValueError,ArithmeticError,SyntaxError,TypeError):
                continue
            feasible+=1
            if best is None or score<best["objective_si"]:
                best={"values":overrides,"objective_si":score}
        return {"evaluated":n,"feasible_registered":feasible,"best":best,
                "note":"Candidate values are not applied. Revalidate actual engineering artifacts before acceptance."}
