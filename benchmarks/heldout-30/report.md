## Per-task results

| # | Task (`instance_id`) | Difficulty | opus | thetarelay |
|---:|---|---|---|---|
| 1 | `psf__requests-1724` | <15 min fix | FAIL $0.144 48s 14t | FAIL $0.073 31s 8t (25%L) |
| 2 | `pytest-dev__pytest-7521` | <15 min fix | PASS $0.067 45s 6t | PASS $0.065 52s 10t (40%L) |
| 3 | `django__django-11433` | <15 min fix | PASS $0.082 53s 8t | PASS $0.067 28s 7t (0%L) |
| 4 | `sympy__sympy-15875` | <15 min fix | PASS $0.073 60s 6t | PASS $0.049 42s 6t (50%L) |
| 5 | `scikit-learn__scikit-learn-14983` | <15 min fix | PASS $0.065 44s 4t | PASS $0.044 22s 4t (25%L) |
| 6 | `sphinx-doc__sphinx-9591` | <15 min fix | PASS $0.068 49s 6t | PASS $0.035 30s 6t (33%L) |
| 7 | `astropy__astropy-14995` | <15 min fix | PASS $0.082 56s 4t | PASS $0.080 49s 7t (43%L) |
| 8 | `pydata__xarray-6461` | <15 min fix | PASS $0.056 51s 6t | PASS $0.033 28s 5t (40%L) |
| 9 | `pylint-dev__pylint-4970` | <15 min fix | PASS $0.091 54s 10t | PASS $0.125 58s 13t (23%L) |
| 10 | `matplotlib__matplotlib-21568` | 15 min - 1 hour | PASS $0.114 71s 8t | PASS $0.058 29s 4t (25%L) |
| 11 | `pytest-dev__pytest-7571` | 15 min - 1 hour | PASS $0.074 43s 6t | PASS $0.073 28s 8t (25%L) |
| 12 | `django__django-11206` | 15 min - 1 hour | PASS $0.104 54s 8t | PASS $0.068 34s 8t (25%L) |
| 13 | `sympy__sympy-15976` | 15 min - 1 hour | PASS $0.124 52s 6t | PASS $0.091 32s 7t (29%L) |
| 14 | `scikit-learn__scikit-learn-13124` | 15 min - 1 hour | PASS $0.115 64s 8t | PASS $0.069 38s 5t (20%L) |
| 15 | `sphinx-doc__sphinx-10466` | 15 min - 1 hour | PASS $0.077 57s 7t | PASS $0.028 20s 4t (25%L) |
| 16 | `astropy__astropy-7671` | 15 min - 1 hour | PASS $0.073 43s 5t | PASS $0.052 29s 6t (50%L) |
| 17 | `pydata__xarray-7229` | 15 min - 1 hour | FAIL $0.246 130s 15t | FAIL $0.219 100s 13t (15%L) |
| 18 | `pylint-dev__pylint-7080` | 15 min - 1 hour | PASS $0.305 100s 13t | PASS $0.372 128s 16t (0%L) |
| 19 | `matplotlib__matplotlib-20826` | 15 min - 1 hour | PASS $0.185 131s 10t | PASS $0.141 226s 8t (12%L) |
| 20 | `pytest-dev__pytest-7236` | 15 min - 1 hour | PASS $0.114 56s 8t | PASS $0.107 51s 14t (50%L) |
| 21 | `django__django-11149` | 15 min - 1 hour | PASS $0.138 82s 8t | PASS $0.128 67s 10t (20%L) |
| 22 | `sympy__sympy-16597` | 1-4 hours | FAIL $0.202 1222s 10t | FAIL $0.091 239s 10t (40%L) |
| 23 | `sphinx-doc__sphinx-9461` | 1-4 hours | PASS $0.391 562s 23t | PASS $0.245 94s 14t (21%L) |
| 24 | `django__django-15957` | 1-4 hours | PASS $0.353 124s 16t | PASS $0.177 61s 10t (20%L) |
| 25 | `sympy__sympy-12489` | 1-4 hours | PASS $0.142 91s 9t | PASS $0.105 81s 10t (60%L) |
| 26 | `django__django-10554` | 1-4 hours | PASS $0.253 106s 12t | FAIL $0.118 72s 11t (36%L) |
| 27 | `sympy__sympy-14248` | 1-4 hours | PASS $0.313 145s 17t | PASS $0.209 150s 17t (41%L) |
| 28 | `django__django-11885` | 1-4 hours | PASS $0.229 114s 10t | PASS $0.213 74s 10t (10%L) |
| 29 | `django__django-11400` | 1-4 hours | PASS $0.207 115s 13t | PASS $0.153 60s 9t (22%L) |
| 30 | `django__django-12325` | 1-4 hours | PASS $0.163 98s 12t | PASS $0.119 52s 10t (10%L) |

## Aggregate summary

| Arm | Tasks | Resolved | Total $ | Mean $/task (95% CI) | Mean s/task (95% CI) | Median s | Turns | Lite % | Cache hit % | Judge ms |
|---|---:|---|---:|---|---|---:|---:|---:|---:|---:|
| `opus` | 30 | 27/30 (90.0% [74.4, 96.5]) | $4.65 | $0.155 [0.123, 0.189] | 130.5s [71.3, 225.8] | 61.5s | 9.6 | 0.0% | 86.8% | — |
| `thetarelay` | 30 | 26/30 (86.7% [70.3, 94.7]) | $3.41 | $0.114 [0.089, 0.142] | 66.7s [49.2, 87.8] | 51.2s | 9.0 | 27.4% | 78.8% | 0 |

## By difficulty

| Difficulty | opus | thetarelay |
|---|---|---|
| <15 min fix | 8/9, $0.081/t, 51s/t | 8/9, $0.064/t, 38s/t |
| 15 min - 1 hour | 11/12, $0.139/t, 73s/t | 11/12, $0.117/t, 65s/t |
| 1-4 hours | 8/9, $0.250/t, 286s/t | 7/9, $0.159/t, 98s/t |

## Paired differences (95% CI)

- **`thetarelay` vs `opus`** (30 paired tasks): resolved -3.3 pp [-14.7, +6.4]; cost -0.041 $/task (-26.7%) [-0.060, -0.024]; time -63.8 s/task [-145.0, -12.0]
