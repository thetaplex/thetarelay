# ThetaRelay Turn-Log Summary

Analyzed **270** turns.

## 1. Tier, Token & Prompt Cache Summary

| Tier | Requests | Input | Cached | Cache Write | Output | Cache Hit | Reported Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| `frontier` | 196 | 1,399,189 | 1,238,402 | 136,447 | 82,961 | 88.5% | n/a |
| `lite` | 74 | 548,287 | 297,113 | 239,653 | 29,160 | 54.2% | n/a |
| **Total** | **270** | **1,947,476** | **1,535,515** | **376,100** | **112,121** | **78.8%** | **n/a** |

## 2. Step-Group Breakdown (Where Your Budget Goes)

| Highest Step Group | Turns | Share of Turns | Handled by Lite | Reported Cost |
|---|---:|---:|---:|---:|
| `read` | 96 | 35.6% | 8.3% | n/a |
| `run` | 28 | 10.4% | 60.7% | n/a |
| `write` | 114 | 42.2% | 23.7% | n/a |
| `irreversible` | 2 | 0.7% | 0.0% | n/a |
| `text_only` | 30 | 11.1% | 73.3% | n/a |

## 3. Latency Summary

| Metric | Samples | Median | P95 |
|---|---:|---:|---:|
| In-process judge (`judge_ms`) | 238 | 0.01 ms | 0.01 ms |
| Upstream `frontier` (`upstream_ms`) | 196 | 3450 ms | 10976 ms |
| Upstream `lite` (`upstream_ms`) | 74 | 4176 ms | 9656 ms |

## 4. Guardrails, Triage & Escalations

| Signal | Count |
|---|---:|
| Triage handed off to lite (`triage_verdict=easy`) | 58 |
| Triage with frontier instruction (`triage_hint`) | 58 |
| Triage handled by frontier (`triage_verdict=did_step`) | 132 |
| Stop-check confirmed done (`stop_verdict=done`) | 22 |
| Stop-check rescued premature stop (`stop_verdict=continued`) | 1 |
| Lite reply discarded by guard (`guarded_step_groups`) | 1 |
| Guard reason `lite_irreversible` | 1 |
| Guard reason `lite_wrote` | 0 |
| Guard reason `lite_malformed` | 0 |
| Failure stay-on-frontier (`recent_failure`) | 32 |
| Oversized escalation (`too_large_for_lite`) | 0 |
| Lite upstream failure fallback (`lite_failed`) | 0 |
