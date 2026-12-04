# Non-request false-positive rates (test)

> Over-inference (spec 007 FR25): the share of gold non-requests in which the system detects a request.
> Seed means over runs that share one population (= pooled rate); descriptive, no interval: the score files hold counts, not per-example outcomes. fp_rate_min/max are the seed range.
> unsupported_rate: non-requests given a request category or any slot. Source: stage2 score files (conditions.<c>.request_detection); sources_sha256 hashes their sorted SHA-256s.

| system | line | condition | router_trained_on | runs | n_nonrequests | false_positive_rate | fp_rate_min | fp_rate_max | unsupported_rate | detection_precision | detection_recall | sources_sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| qwen2.5-7b-instruct | test_time | none | untrained | 1 | 2140 | 0.035 | 0.035 | 0.035 | 0.035 | 0.991 | 0.965 | bd3963aa875c |
| qwen2.5-7b-instruct | test_time | one | untrained | 1 | 2140 | 0.056 | 0.056 | 0.056 | 0.056 | 0.986 | 0.973 | bd3963aa875c |
| qwen2.5-7b-instruct | test_time | full | untrained | 1 | 2140 | 0.110 | 0.110 | 0.110 | 0.110 | 0.972 | 0.986 | bd3963aa875c |
| qwen2.5-7b-instruct | test_time | mismatched | untrained | 1 | 2100 | 0.119 | 0.119 | 0.119 | 0.119 | 0.969 | 0.932 | bd3963aa875c |
| qwen2.5-7b-instruct | test_time | mismatched_one | untrained | 1 | 2100 | 0.049 | 0.049 | 0.049 | 0.049 | 0.987 | 0.905 | bd3963aa875c |
| hybrid | matched | none | none | 5 | 2140 | 0.034 | 0.031 | 0.036 | 0.034 | 0.991 | 0.985 | b2c72bbbf8f2 |
| hybrid | matched | one | one | 5 | 2140 | 0.029 | 0.027 | 0.033 | 0.029 | 0.992 | 0.990 | 7724f602ec47 |
| hybrid | matched | full | full | 5 | 2140 | 0.029 | 0.026 | 0.031 | 0.029 | 0.993 | 0.990 | 0f5a26357d18 |
| hybrid | matched | mismatched | full | 5 | 2100 | 0.035 | 0.032 | 0.038 | 0.035 | 0.991 | 0.976 | 0f5a26357d18 |
| hybrid | matched | mismatched_one | full | 5 | 2100 | 0.044 | 0.040 | 0.047 | 0.044 | 0.989 | 0.981 | 0f5a26357d18 |
| hybrid | test_time | none | full | 5 | 2140 | 0.328 | 0.039 | 0.830 | 0.328 | 0.928 | 0.987 | 0f5a26357d18 |
| hybrid | test_time | one | full | 5 | 2140 | 0.035 | 0.033 | 0.038 | 0.035 | 0.991 | 0.990 | 0f5a26357d18 |
| hybrid | test_time | full | full | 5 | 2140 | 0.029 | 0.026 | 0.031 | 0.029 | 0.993 | 0.990 | 0f5a26357d18 |
| hybrid | test_time | mismatched | full | 5 | 2100 | 0.035 | 0.032 | 0.038 | 0.035 | 0.991 | 0.976 | 0f5a26357d18 |
| hybrid | test_time | mismatched_one | full | 5 | 2100 | 0.044 | 0.040 | 0.047 | 0.044 | 0.989 | 0.981 | 0f5a26357d18 |
