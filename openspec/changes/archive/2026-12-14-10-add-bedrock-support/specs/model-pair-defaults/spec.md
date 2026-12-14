## MODIFIED Requirements

### Requirement: Default mode by frontier model

When `THETARELAY_ROUTE_MODE` is not set, the system SHALL use `judge` for frontier models whose
name starts with `openai/` or `openai.` or contains `.openai.` or `/openai.`, and `hybrid` for
all other frontier models.

#### Scenario: OpenAI frontier model

- **WHEN** `THETARELAY_FRONTIER_MODEL=openai/gpt-6.1-terra` and no route mode is set
- **THEN** the route mode is `judge`

#### Scenario: Bedrock OpenAI frontier model

- **WHEN** `THETARELAY_FRONTIER_MODEL=us.openai.gpt-6.1-terra` and no route mode is set
- **THEN** the route mode is `judge`

#### Scenario: Other frontier model

- **WHEN** `THETARELAY_FRONTIER_MODEL=anthropic/claude-opus-5.5` and no route mode is set
- **THEN** the route mode is `hybrid`

#### Scenario: Empty route mode

- **WHEN** `THETARELAY_FRONTIER_MODEL=openai/gpt-6.1-terra` and `THETARELAY_ROUTE_MODE=` (empty)
- **THEN** the route mode is `judge`

#### Scenario: Explicit mode wins

- **WHEN** `THETARELAY_FRONTIER_MODEL=openai/gpt-6.1-terra` and `THETARELAY_ROUTE_MODE=hybrid`
- **THEN** the route mode is `hybrid`
