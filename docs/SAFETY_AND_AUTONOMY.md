# Safety and Autonomy Specification

## 1. Autonomy Levels
- `L0` — Monitoring only (default for all newly discovered devices)
- `L1` — Advisory & recommendations
- `L2` — User-approved execution
- `L3` — Bounded autonomous execution within approved constraints
- `L4` — Adaptive autonomous execution within approved constraints

## 2. Mandatory Safety & Control Gateway
Every manual control, visual automation, and AI decision passes through:
1. Autonomy ACL & user exclusion check
2. Hardware capability & manufacturer limit check
3. Data freshness & validity check (stale-data rejection)
4. Conflict arbitration & rate limiting
5. Execution timeout, acknowledgement verification, audit log, and safe fallback
6. Global emergency pause & write-lock for Simulation / Backtest / Shadow modes
