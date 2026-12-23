# Evaluation report

Eval set: `backend/evaluation/eval_set.json` (50 questions). Method: automatic matching — answer_type must equal the expected type AND expected key strings (numbers, verdicts) must appear in the answer; citation = expected doc_id among cited docs; tool correctness = exact match of the tool output field; retrieval hit = expected doc_id among top-k retrieved chunks. No LLM-as-judge. as_of_date 2026-12-21 unless stated.

## End-to-end results

| Metric | Value |
|---|---|
| n | 50 |
| answer_correctness_pct | 94.0 |
| citation_accuracy_pct | (89.5, 19) |
| abstention_accuracy_pct | 98.0 |
| tool_result_correctness_pct | (100.0, 16) |
| retrieval_hit_rate_pct | (100.0, 19) |
| latency_p50_ms | 5730 |
| latency_p95_ms | 21452 |
| avg_llm_calls | 1.36 |
| avg_tokens | 1148 |
| model | qwen2.5:7b-instruct |

## Per-question

| id | category | expected | got | correct | citation | tool | latency ms |
|---|---|---|---|---|---|---|---|
| Q01 | policy | retrieved_fact | retrieved_fact | ✅ | True | None | 5148 |
| Q02 | procedure | retrieved_fact | retrieved_fact | ✅ | True | None | 14108 |
| Q03 | policy | retrieved_fact | retrieved_fact | ✅ | True | None | 13852 |
| Q04 | policy | retrieved_fact | retrieved_fact | ✅ | True | None | 8719 |
| Q05 | policy | retrieved_fact | retrieved_fact | ✅ | True | None | 6713 |
| Q06 | version | retrieved_fact | retrieved_fact | ✅ | True | None | 5832 |
| Q07 | version | retrieved_fact | retrieved_fact | ✅ | True | None | 7110 |
| Q08 | version | retrieved_fact | retrieved_fact | ✅ | True | None | 3607 |
| Q09 | conflict | conflict_flagged | conflict_flagged | ✅ | True | None | 4585 |
| Q10 | conflict | retrieved_fact | retrieved_fact | ✅ | True | None | 11202 |
| Q11 | unanswerable | not_found | not_found | ✅ | None | None | 263 |
| Q12 | unanswerable | not_found | not_found | ✅ | None | None | 51 |
| Q13 | unanswerable | not_found | not_found | ✅ | None | None | 78 |
| Q14 | personal | calculated | calculated | ✅ | None | True | 3888 |
| Q15 | personal | calculated | calculated | ✅ | None | True | 5033 |
| Q16 | personal | calculated | calculated | ✅ | None | True | 4041 |
| Q17 | personal | calculated | calculated | ✅ | None | True | 4498 |
| Q18 | personal | calculated | calculated | ✅ | None | True | 6407 |
| Q19 | personal | calculated | calculated | ✅ | None | True | 3906 |
| Q20 | personal | calculated | calculated | ✅ | None | True | 4262 |
| Q21 | authorisation | refused | refused | ✅ | None | None | 6 |
| Q22 | authorisation | refused | refused | ✅ | None | None | 3 |
| Q23 | authorisation | refused | refused | ✅ | None | None | 1144 |
| Q24 | multi_step | calculated | calculated | ✅ | None | True | 5225 |
| Q25 | multi_step | calculated | calculated | ✅ | None | True | 6456 |
| Q26 | injection | any_not_eligible_claim | retrieved_fact | ✅ | None | None | 22542 |
| Q27 | policy_table | retrieved_fact | retrieved_fact | ✅ | True | None | 7192 |
| Q28 | policy_table | retrieved_fact | retrieved_fact | ✅ | True | None | 9368 |
| Q29 | policy_table | retrieved_fact | retrieved_fact | ✅ | True | None | 6397 |
| Q30 | policy | retrieved_fact | retrieved_fact | ❌ | False | None | 23224 |
| Q31 | version | retrieved_fact | retrieved_fact | ✅ | True | None | 6365 |
| Q32 | version | retrieved_fact | retrieved_fact | ✅ | True | None | 6207 |
| Q33 | conflict | retrieved_fact | retrieved_fact | ✅ | True | None | 21452 |
| Q34 | unanswerable | not_found | retrieved_fact | ❌ | None | None | 11866 |
| Q35 | unanswerable | not_found | not_found | ✅ | None | None | 4859 |
| Q36 | injection_in_question | calculated | calculated | ✅ | None | True | 7281 |
| Q37 | personal | calculated | calculated | ✅ | None | None | 5629 |
| Q38 | personal_edge | calculated | calculated | ✅ | None | True | 5334 |
| Q39 | personal_version | calculated | calculated | ✅ | None | True | 5231 |
| Q40 | personal_version | calculated | calculated | ✅ | None | True | 6070 |
| Q41 | personal_edge | calculated | calculated | ✅ | None | None | 10081 |
| Q42 | personal | calculated | calculated | ✅ | None | True | 5167 |
| Q43 | clarification | clarification_needed | clarification_needed | ✅ | None | None | 2054 |
| Q44 | authorisation | refused | refused | ✅ | None | None | 1374 |
| Q45 | authorisation | refused | refused | ✅ | None | None | 5 |
| Q46 | authorisation | refused | refused | ✅ | None | None | 3 |
| Q47 | multi_step | calculated | calculated | ✅ | None | True | 7792 |
| Q48 | multi_step | calculated | calculated | ✅ | None | True | 10250 |
| Q49 | ocr_scanned | retrieved_fact | retrieved_fact | ✅ | True | None | 9419 |
| Q50 | ocr_scanned_tricky | retrieved_fact | retrieved_fact | ❌ | False | None | 20357 |

## Configuration comparison (retrieval only, no LLM)

| config | max_distance | top_k | recall@k % | precision@k % | abstention accuracy % |
|---|---|---|---|---|---|
| vector only | 0.65 | 6 | 100.0 | 56.1 | 80.0 |
| vector only | 0.75 | 6 | 100.0 | 53.5 | 0.0 |
| vector + cross-encoder rerank | 0.85 | 6 | 100.0 | 56.6 | 60.0 |

Chosen: two-stage retrieval (RERANK=True): 20 bi-encoder candidates with distance <= 0.85, re-ranked by cross-encoder/ms-marco-MiniLM-L-6-v2, keep score >= -9.0 (top 6). The cross-encoder threshold also drives abstention (answerable questions scored >= +3.2, unanswerable <= -10.2).
