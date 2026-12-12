# Can a patch pass the incident test and still be wrong?

In this controlled benchmark, all 12 candidates passed the incident test and a smoke test. Releasegate rejected the six incomplete repairs and marked the six restored implementations eligible for human review. No changes were merged.

| Upstream function | Incident fixed by both candidates | What the partial repair still gets wrong |
| --- | --- | --- |
| [CPython isleap](https://github.com/python/cpython/blob/v3.12.0/Lib/calendar.py) | 1900 is not a leap year | Rejects 2000, which is divisible by 400 |
| [Boltons clamp](https://github.com/mahmoud/boltons/blob/24.0.0/boltons/mathutils.py) | 30 clamps to 5 in [−5, 5] | Leaves −30 below the lower bound |
| [Django int_to_base36](https://github.com/django/django/blob/5.1/django/utils/http.py) | 36 encodes as "10" | Truncates 1296 to "00" instead of "100" |
| [PyTorch Inductor ceildiv](https://github.com/pytorch/pytorch/blob/v2.5.1/torch/_inductor/runtime/runtime_utils.py) | 7 / 3 rounds up to 3 | −7 / 3 rounds down to −3 instead of up to −2 |
| [TensorFlow conv_output_length](https://github.com/tensorflow/tensorflow/blob/v2.15.0/tensorflow/python/keras/utils/conv_utils.py) | A dilated 3-tap filter on 32 inputs gives 28 valid outputs | Full padding gives 34 instead of 36 at dilation 2 |
| [Hugging Face Transformers make_divisible](https://github.com/huggingface/transformers/blob/v4.46.3/src/transformers/models/mobilenet_v2/modeling_mobilenet_v2.py) | A minimum of 32 channels overrides a request for 9 | Rounds 18 to 16 instead of 24, exceeding MobileNetV2’s 10% reduction limit |

Each run includes **1,560 differential comparisons** (12 × 130, including repeated inputs across candidates). The adversarial checks are separate. These are six synthetic defects, not 1,560 distinct bugs.

## Reproduce

Use a clean checkout and CPython 3.14.6. No third-party Python packages are required. Network access to raw.githubusercontent.com is needed to retrieve source files.

```sh
git clone https://github.com/harsharajkumar-273/Releasegate.git
cd Releasegate
git checkout 61aa9000136f51e40be459ef4504b07e0fa5943d
python3 benchmarks/cross_repo/expanded/run.py > first.txt &&
python3 benchmarks/cross_repo/expanded/run.py > second.txt &&
diff -u first.txt second.txt && cat first.txt
```

The [runner](run.py) checks SHA-256 digests for the four verifier modules and six upstream files. For offline runs place exact upstream files at the checkout root as source0 through source5 in table order. The recorded runs used this option with GitHub blob IDs checked against upstream. An unexpected result exits nonzero.

## Method and limits

The harness defers annotation evaluation to avoid framework imports. Each fixture extracts one pure function from a tagged release, injects a synthetic defect, then compares a restoration with a deliberately incomplete repair. The runner requires an assertion failure on the defective baseline and a passing incident test on each candidate. It runs Releasegate's differential gate with two explicit examples and 128 sampled inputs per candidate, using a separately written oracle. It also runs the adversarial verifier and combines both decisions. Seed 4267 controls sampling only inside this benchmark. Both local runs produced byte-identical output.

These are small, hand-designed function tests with known counterexamples. They do not measure performance on arbitrary pull requests, whole upstream test suites, AI-generated repairs or production traffic. The upstream releases are the correct controls. No upstream defect is alleged. Only run these reviewed fixtures locally. This does not exercise Docker isolation, the hosted service or GitHub status publication.

## Recorded output

```text
isleap restore eligible_for_human_review
isleap partial reject
clamp restore eligible_for_human_review
clamp partial reject
int_to_base36 restore eligible_for_human_review
int_to_base36 partial reject
ceildiv restore eligible_for_human_review
ceildiv partial reject
conv_output_length restore eligible_for_human_review
conv_output_length partial reject
make_divisible restore eligible_for_human_review
make_divisible partial reject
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
    },
    {
      "function": "ceildiv",
      "candidate": "restore",
      "incident_pass": true,
      "smoke_pass": true,
      "property_cases": 130,
      "gate": true,
      "adversarial": true,
      "decision": "eligible_for_human_review"
    },
    {
      "function": "ceildiv",
      "candidate": "partial",
      "incident_pass": true,
      "smoke_pass": true,
      "property_cases": 130,
      "gate": false,
      "adversarial": false,
      "decision": "reject"
    },
    {
      "function": "conv_output_length",
      "candidate": "restore",
      "incident_pass": true,
      "smoke_pass": true,
      "property_cases": 130,
      "gate": true,
      "adversarial": true,
      "decision": "eligible_for_human_review"
    },
    {
      "function": "conv_output_length",
      "candidate": "partial",
      "incident_pass": true,
      "smoke_pass": true,
      "property_cases": 130,
      "gate": false,
      "adversarial": false,
      "decision": "reject"
    },
    {
      "function": "make_divisible",
      "candidate": "restore",
      "incident_pass": true,
      "smoke_pass": true,
      "property_cases": 130,
      "gate": true,
      "adversarial": true,
      "decision": "eligible_for_human_review"
    },
    {
      "function": "make_divisible",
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
