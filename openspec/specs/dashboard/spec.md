# dashboard Specification

## Purpose
Serve a local web dashboard at `GET /dashboard` (and JSON at `GET /dashboard/data`) so a user
can view routing totals, reported costs, estimated savings, token and cache use, `P(easy)`
against the threshold, routing reasons, step groups, latency, errors and fallbacks, models and
conversation hashes while the proxy runs.

## Requirements

### Requirement: Totals only

`GET /dashboard` and `GET /dashboard/data` SHALL return aggregated counts, totals,
distributions and conversation hashes only. They SHALL NOT expose prompts, replies,
`triage_hint` values or shadow call `target` text, even when `THETARELAY_TURN_LOG_TEXT=true`.

#### Scenario: Turn log contains triage hints and shadow targets

- **WHEN** the turn log has lines with `triage_hint` and non-null shadow `target` strings
- **THEN** `GET /dashboard` and `GET /dashboard/data` contain neither the hints nor the targets

#### Scenario: Conversations shown by hash

- **WHEN** the dashboard lists conversations from the turn log
- **THEN** each conversation appears by its hash and aggregated metrics only

### Requirement: Range filter

`GET /dashboard/data` SHALL accept a `range` query parameter with values `24h`, `7d`, `30d`
and `all`, and SHALL default to `7d`. Only turn log entries whose `ts` falls within the
selected range SHALL count toward the returned totals.

#### Scenario: Default range is 7 days

- **WHEN** a client requests `GET /dashboard/data` with no `range` parameter
- **THEN** the response uses the `7d` range and leaves out entries older than 7 days

#### Scenario: Explicit 24h range

- **WHEN** a client requests `GET /dashboard/data?range=24h` and the log has entries from 2
  hours ago and 3 days ago
- **THEN** only the entry from 2 hours ago counts in the totals

#### Scenario: All range

- **WHEN** a client requests `GET /dashboard/data?range=all`
- **THEN** all valid entries from the active turn log (including the rotated `.1` file for the
  default log) count in the totals

### Requirement: Saving n/a when frontier cost is missing

The dashboard SHALL count requests that have no reported cost separately. To compute the
estimated saving, it SHALL fetch public frontier prices from OpenRouter as `thetarelay report`
does. When any frontier request in the selected range has no reported cost, the dashboard SHALL
show the estimated saving as `n/a`.

#### Scenario: Frontier calls without reported cost

- **WHEN** the selected range includes frontier requests with `cost_usd: null`
- **THEN** the dashboard counts those requests as having no reported cost and shows the
  estimated saving as `n/a`

#### Scenario: All frontier calls report cost

- **WHEN** every frontier request in the selected range has `cost_usd` set and frontier prices
  are available
- **THEN** the dashboard shows the reported cost and the estimated saving

### Requirement: Log off state

When `THETARELAY_TURN_LOG` is `off` or empty, `GET /dashboard` and `GET /dashboard/data` SHALL
still respond successfully and SHALL show only the counts recorded since the proxy started.

#### Scenario: Dashboard opened with turn log off

- **WHEN** the proxy runs with `THETARELAY_TURN_LOG=off` and handles 3 requests
- **THEN** `GET /dashboard` and `GET /dashboard/data` succeed and show only the counts from
  those 3 requests since start
