# Member 2 test suite

Run from the dataset/project root:

```bash
python -m unittest discover -s tests/member2 -v
```

`test_detector.py` checks all six deterministic incident rules against the test-only oracle metrics. `test_human_review.py` uses temporary output files to check pending-by-default proposals, explicit approval and rejection, duplicate-review prevention, audit fields, and the Member 4 approval gate. It does not write a real approval into the shared reports.
