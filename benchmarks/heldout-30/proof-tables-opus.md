# ThetaRelay Turn-Log Summary

Analyzed **288** turns.

## 1. Tier, Token & Prompt Cache Summary

| Tier | Requests | Input | Cached | Cache Write | Output | Cache Hit | Reported Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| `frontier` | 288 | 2,191,738 | 1,902,092 | 289,010 | 119,943 | 86.8% | n/a |
| **Total** | **288** | **2,191,738** | **1,902,092** | **289,010** | **119,943** | **86.8%** | **n/a** |

## 2. Step-Group Breakdown (Where Your Budget Goes)

| Highest Step Group | Turns | Share of Turns | Handled by Lite | Reported Cost |
|---|---:|---:|---:|---:|
| `read` | 90 | 31.2% | 0.0% | n/a |
| `run` | 23 | 8.0% | 0.0% | n/a |
| `write` | 135 | 46.9% | 0.0% | n/a |
| `irreversible` | 11 | 3.8% | 0.0% | n/a |
| `text_only` | 29 | 10.1% | 0.0% | n/a |

## 3. Latency Summary

| Metric | Samples | Median | P95 |
|---|---:|---:|---:|
| Upstream `frontier` (`upstream_ms`) | 288 | 3233 ms | 9824 ms |

## 4. Guardrails, Triage & Escalations

| Signal | Count |
|---|---:|
| Triage handed off to lite (`triage_verdict=easy`) | 0 |
| Triage with frontier instruction (`triage_hint`) | 0 |
| Triage handled by frontier (`triage_verdict=did_step`) | 0 |
| Stop-check confirmed done (`stop_verdict=done`) | 0 |
| Stop-check rescued premature stop (`stop_verdict=continued`) | 0 |
| Lite reply discarded by guard (`guarded_step_groups`) | 0 |
| Guard reason `lite_irreversible` | 0 |
| Guard reason `lite_wrote` | 0 |
| Guard reason `lite_malformed` | 0 |
| Failure stay-on-frontier (`recent_failure`) | 0 |
| Oversized escalation (`too_large_for_lite`) | 0 |
| Lite upstream failure fallback (`lite_failed`) | 0 |
