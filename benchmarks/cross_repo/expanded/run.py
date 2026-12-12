"""Run from Releasegate root with python3 benchmarks/cross_repo/expanded/run.py.
Only executes reviewed, hash-checked fixtures locally. No arbitrary PR inputs.
"""
import ast, hashlib, json, random, sys, tempfile, urllib.request
from pathlib import Path
from unittest.mock import patch

HASH = {
    "source0": "33902e316ef7f4f7e1c686767a124a98b7ac4c7562ae921aa40d5b1a10066a00",
    "source1": "bd1807a44a36133bfc4f84af17d521f55b8ead78bf0c139fe60d1a87426162dc",
    "source2": "3ea0140f4e5d96f0d4f730a799cb780cc793db59c5c74bbcefc83dd319b287e1",
    "scripts/adversarial_verify.py": "a89e1b6d0596fb88239b1287e4267915d6633af96c1c8cb964b62801c154d472",
    "scripts/dynamic_target.py": "900a4f2843e84b183b09739bf3ba06e5ea50f105d0476e7ac90a9ca1b8224cc7",
    "scripts/targets.py": "9a64455ed7d29957517e90f02261213b0adf92e06067b98ac2e891a3797c848e",
    "scripts/validate_repair.py": "4f4f842f128dab78dcd2bdb6cc6ba1e4caf56c9ddabea87cd7d9ed64d4dace14",
    "source3": "d266a2d0f73a6d9deb413f17d6acfcffc384c2ca046026ff4677fc63c093d42c",
    "source5": "6a325b679893f21cac07af8be7136ef19904bad603c30b74d3ed09917e9215e1",
    "source4": "59f306445e9f8880b70f1ff7a67525ccb1e08098f288f4562e89db3da9548371"
}
SEED = 4267
# upstream path, symbol, argument domains, incident, counterexample, smoke,
# independent oracle, original expression, defect, partial repair
CASES = [
    ("python/cpython/v3.12.0/Lib/calendar.py", "isleap",
     [("year", 1600, 2400)], [1900], [2000], [2024],
     "def isleap(year):\n    return year % 400 in set(range(0, 400, 4)) - {100, 200, 300}",
     "year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)",
     "year % 4 == 0", "year % 4 == 0 and year % 100 != 0"),
    ("mahmoud/boltons/24.0.0/boltons/mathutils.py", "clamp",
     [("x",-100,100), ("lower",-20,-1), ("upper",1,20)],
     [30,-5,5], [-30,-5,5], [1,-5,5],
     "def clamp(x, lower, upper):\n    return sorted([x, lower, upper])[1]",
     "min(max(x, lower), upper)", "x", "min(x, upper)"),
    ("django/django/5.1/django/utils/http.py", "int_to_base36",
     [("i",0,100000)], [36], [1296], [7],
     "def int_to_base36(i):\n    digits = '0123456789abcdefghijklmnopqrstuvwxyz'\n    def encode(n):\n        return (encode(n//36) if n>=36 else '') + digits[n%36]\n    return encode(i)",
     "return b36", "return b36[-1:]", "return b36[-2:]"),
    ("pytorch/pytorch/v2.5.1/torch/_inductor/runtime/runtime_utils.py", "ceildiv",
     [("numer",-512,512),("denom",1,32)], [7,3], [-7,3], [12,4],
     "def ceildiv(numer, denom):\n    q,r = divmod(numer,denom)\n    return q + int(bool(r))",
     "-(numer // -denom)", "numer // denom",
     "(numer + denom - 1) // denom if numer >= 0 else numer // denom"),
    ("tensorflow/tensorflow/v2.15.0/tensorflow/python/keras/utils/conv_utils.py", "conv_output_length",
     [("input_length",32,128),("filter_size",2,6),("padding",["same","causal","full","valid"],None),
      ("stride",1,4),("dilation",1,4)],
     [32,3,"valid",1,2], [32,3,"full",1,2], [32,3,"same",1,1],
     "def conv_output_length(input_length, filter_size, padding, stride, dilation):\n    extent = (filter_size-1)*dilation\n    return len(range(0,input_length + {'full':extent,'valid':-extent}.get(padding,0),stride))",
     "filter_size + (filter_size - 1) * (dilation - 1)", "filter_size",
     "filter_size + (filter_size - 1) * (dilation - 1) if padding == 'valid' else filter_size"),
    ("huggingface/transformers/v4.46.3/src/transformers/models/mobilenet_v2/modeling_mobilenet_v2.py", "make_divisible",
     [("value",1,256),("divisor",[4,8,16],None),("min_value",[16,32,64],None)],
     [9,8,32], [18,8,16], [64,8,16],
     "def make_divisible(value, divisor, min_value):\n    nearest = min(range(0,289,divisor),key=lambda n:(abs(n-value),-n))\n    n = max(nearest,min_value)\n    return n + divisor if 10*n < 9*value else n",
     "max(min_value, int(value + divisor / 2) // divisor * divisor)\n    # Make sure that round down does not go down by more than 10%.\n    if new_value < 0.9 * value:\n        new_value += divisor",
     "max(divisor, int(value + divisor / 2) // divisor * divisor)",
     "max(min_value, int(value + divisor / 2) // divisor * divisor)"),
]


def checked(name, url=None):
    path = Path(name)
    if path.exists():
        data = path.read_bytes()
    elif url:
        with urllib.request.urlopen("https://raw.githubusercontent.com/" + url, timeout=30) as response:
            data = response.read()
    else:
        raise FileNotFoundError(name)
    if hashlib.sha256(data).hexdigest() != HASH[name]:
        raise ValueError("Source changed: " + name)
    return data.decode()


def trial(root, index, case, variant):
    from scripts.dynamic_target import ConfigTarget
    from scripts.validate_repair import validate
    from scripts.adversarial_verify import attack, verdict
    url, fn, args, incident, edge, smoke, oracle, expr, bug, partial = case
    src = checked(f"source{index}", url)
    node, = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == fn]
    original = "from __future__ import annotations\n" + ast.get_source_segment(src, node) + "\n"
    if original.count(expr) != 1:
        raise ValueError(fn)
    (root/"oracle.py").write_text(oracle)
    namespace = {}
    exec(oracle, namespace)
    def example(row):
        return dict(inputs=row, expected=namespace[fn](*row))
    target = ConfigTarget(dict(id=fn, title=fn, file="subject.py", function=fn,
        params=[dict(name=k, type="int", min=a, max=b) if b is not None else dict(name=k,type="choice",values=a) for k,a,b in args],
        reference=dict(file="oracle.py"), incident=example(incident),
        contracts=[example(edge),example(smoke)]), root)
    def test(row):
        return (f"import unittest\nfrom subject import {fn}\nclass Test(unittest.TestCase):\n"
                f"    def test_value(self):\n        self.assertEqual({fn}({str(row)[1:-1]}), {example(row)['expected']!r})\n")
    base, candidate = root/"base", root/"candidate"
    for path, replacement in [(base,bug),(candidate,expr if variant=="restore" else partial)]:
        (path/"tests").mkdir(parents=True)
        (path/"subject.py").write_text(original.replace(expr,replacement))
        (path/"tests/test_smoke.py").write_text(test(smoke))
    reg = candidate/"tests/regressions"
    reg.mkdir()
    (reg/"test_incident.py").write_text(test(incident))
    # Seed only this isolated benchmark process. Production uses SystemRandom.
    with patch.object(random, "SystemRandom", return_value=random.Random(SEED)):
        gate = validate(base,candidate,"local",target)
    adv = attack(candidate,"local",SEED,target)
    decision = verdict(gate,adv)[0]
    print(fn, variant, decision, flush=True)
    if (gate["before"]["exit_code"] != 1 or "FAIL:" not in gate["before"]["stderr"]
        or any(gate[k]["exit_code"] for k in ("after","existing_tests","contracts"))
        or not gate["incident_assertion_present"] or not adv["attacks"]
        or gate["passed"] != (variant=="restore")
        or decision != ("eligible_for_human_review" if variant=="restore" else "reject")):
        raise RuntimeError((gate,adv))
    return dict(function=fn, candidate=variant, incident_pass=True, smoke_pass=True,
                property_cases=gate["property_cases"], gate=gate["passed"],
                adversarial=adv["passed"], decision=decision)


if __name__ == "__main__":
    for name in HASH:
        if name.startswith("scripts/"):
            checked(name)
    sys.path.insert(0,str(Path.cwd()))
    results = []
    for idx, case in enumerate(CASES):
        for version in ("restore","partial"):
            with tempfile.TemporaryDirectory() as tmp:
                results.append(trial(Path(tmp),idx,case,version))
    print(json.dumps(dict(seed=SEED,results=results),indent=2))
