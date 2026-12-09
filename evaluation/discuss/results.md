# Discussion benchmark: results

71 questions over 5 datasets (evaluation/discuss/questions.jsonl). A run answers each question once.

No answer: the reply has no readable `ANSWER:` line; in brackets, how many of those stopped at the token budget before answering.

| Run | Answered | Right | No answer | Easy | Medium | Hard |
| --- | --- | --- | --- | --- | --- | --- |
| agent | 71/71 | 0/71 (0%) | 71 | 0/20 (0%) | 0/35 (0%) | 0/16 (0%) |
| llm_nvidia_nemotron-3.5-super-vl_free | 71/71 | 67/71 (94%) | 3 (3 cut off) | 20/20 (100%) | 34/35 (97%) | 13/16 (81%) |
| oracle | 71/71 | 71/71 (100%) | 0 | 20/20 (100%) | 35/35 (100%) | 16/16 (100%) |

## Per dataset

| | agent | llm_nvidia_nemotron-3.5-super-vl_free | oracle |
| --- | --- | --- | --- |
| basel | 0/19 (0%) | 18/19 (95%) | 19/19 (100%) |
| cafe | 0/15 (0%) | 15/15 (100%) | 15/15 (100%) |
| cpih | 0/10 (0%) | 10/10 (100%) | 10/10 (100%) |
| trade | 0/15 (0%) | 13/15 (87%) | 15/15 (100%) |
| wti | 0/12 (0%) | 11/12 (92%) | 12/12 (100%) |

## Per kind of question

| | agent | llm_nvidia_nemotron-3.5-super-vl_free | oracle |
| --- | --- | --- | --- |
| biggest_change | 0/6 (0%) | 5/6 (83%) | 6/6 (100%) |
| compare | 0/8 (0%) | 8/8 (100%) | 8/8 (100%) |
| count_records | 0/2 (0%) | 2/2 (100%) | 2/2 (100%) |
| count_threshold | 0/8 (0%) | 8/8 (100%) | 8/8 (100%) |
| extreme_time | 0/10 (0%) | 10/10 (100%) | 10/10 (100%) |
| first_activity | 0/1 (0%) | 1/1 (100%) | 1/1 (100%) |
| lookup | 0/10 (0%) | 10/10 (100%) | 10/10 (100%) |
| pct_change | 0/6 (0%) | 5/6 (83%) | 6/6 (100%) |
| period_stat | 0/10 (0%) | 10/10 (100%) | 10/10 (100%) |
| rank_record | 0/4 (0%) | 3/4 (75%) | 4/4 (100%) |
| seasonal | 0/6 (0%) | 5/6 (83%) | 6/6 (100%) |
