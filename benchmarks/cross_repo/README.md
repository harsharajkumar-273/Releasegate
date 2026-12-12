**[Latest six-repository benchmark](expanded/README.md)** · Includes PyTorch, TensorFlow and Hugging Face Transformers. The original three-repository study follows.

# Can a patch pass the incident test and still be wrong?

In this controlled benchmark, all six candidates passed the incident test and a smoke test. Releasegate rejected the three incomplete repairs and marked the three restored implementations eligible for human review. No changes were merged.

| Upstream function | Incident fixed by both candidates | What the partial repair still gets wrong |
| --- | --- | --- |
| [CPython isleap](https://github.com/python/cpython/blob/v3.12.0/Lib/calendar.py) | 1900 is not a leap year | Rejects 2000, which is divisible by 400 |
| [Boltons clamp](https://github.com/mahmoud/boltons/blob/24.0.0/boltons/mathutils.py) | 30 clamps to 5 in [−5, 5] | Leaves −30 below the lower bound |
| [Django int_to_base36](https://github.com/django/django/blob/5.1/django/utils/http.py) | 36 encodes as "10" | Truncates 1296 to "00" instead of "100" |

## Reproduce

Use a clean checkout and CPython 3.14.6. No third-party Python packages are required. Network access to raw.githubusercontent.com is needed to retrieve source files.

```sh
git clone https://github.com/harsharajkumar-273/Releasegate.git
cd Releasegate
git checkout 6cb9f5fc6dbe46e788fa72b8e44f6cceef0538b6
python3 benchmarks/cross_repo/run.py > first.txt &&
python3 benchmarks/cross_repo/run.py > second.txt &&
diff -u first.txt second.txt && cat first.txt
```

The [runner](run.py) checks SHA-256 digests for the four verifier modules and three upstream files. For offline runs place exact upstream files at the checkout root as source0, source1 and source2 in table order. The recorded runs used this option with GitHub blob IDs checked against upstream. An unexpected result exits nonzero.

## Method and limits

Each fixture extracts one pure function from a tagged release, injects a synthetic defect, then compares a restoration with a deliberately incomplete repair. The runner requires an assertion failure on the defective baseline and a passing incident test on each candidate. It runs Releasegate's differential gate with two explicit examples and 128 sampled inputs per candidate, using a separately written oracle. It also runs the adversarial verifier and combines both decisions. Seed 4267 controls sampling only inside this benchmark. Both local runs produced byte-identical output.

These are small, hand-designed function tests with known counterexamples. They do not measure performance on arbitrary pull requests, whole upstream test suites, AI-generated repairs or production traffic. The upstream releases are the correct controls. No upstream defect is alleged. Only run these reviewed fixtures locally. This does not exercise Docker isolation, the hosted service or GitHub status publication.

## Recorded output

```text
isleap restore eligible_for_human_review
isleap partial reject
clamp restore eligible_for_human_review
clamp partial reject
int_to_base36 restore eligible_for_human_review
int_to_base36 partial reject
{
  "seed": 4267,
  "results": [
    {
      "function": "isleap",
      "candidate": "restore",
      "incident_pass": true,
      "smoke_pass": true,
      "property_cases": 130,
      "gate": true,
      "adversarial": true,
      "decision": "eligible_for_human_review"
    },
    {
      "function": "isleap",
      "candidate": "partial",
      "incident_pass": true,
      "smoke_pass": true,
      "property_cases": 130,
      "gate": false,
      "adversarial": false,
      "decision": "reject"
    },
    {
      "function": "clamp",
      "candidate": "restore",
      "incident_pass": true,
      "smoke_pass": true,
      "property_cases": 130,
      "gate": true,
      "adversarial": true,
      "decision": "eligible_for_human_review"
    },
    {
      "function": "clamp",
      "candidate": "partial",
      "incident_pass": true,
      "smoke_pass": true,
      "property_cases": 130,
      "gate": false,
      "adversarial": false,
      "decision": "reject"
    },
    {
      "function": "int_to_base36",
      "candidate": "restore",
      "incident_pass": true,
      "smoke_pass": true,
      "property_cases": 130,
      "gate": true,
      "adversarial": true,
      "decision": "eligible_for_human_review"
    },
    {
      "function": "int_to_base36",
      "candidate": "partial",
      "incident_pass": true,
      "smoke_pass": true,
      "property_cases": 130,
      "gate": false,
      "adversarial": false,
      "decision": "reject"
    }
  ]
}
```
