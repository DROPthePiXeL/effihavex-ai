# Performance Budget (Intel N100-Class Edge Host)

- **Design constraint:** Run locally alongside Home Assistant without requiring a dedicated GPU or cloud AI.
- **Resource Governor:** Configurable caps for CPU %, RAM MB, storage GB, max training duration, concurrent jobs, and inference frequency.
- **Priority Tiers:**
  1. Safety & Control Gateway, telemetry ingestion, actuator execution
  2. Live UI state updates & dashboards
  3. Scheduled optimization & forecasting (off HA event loop)
  4. Adaptive learning, backtesting, and What-If simulations (async, cancellable, cached)
- **3D Rendering:** Client-side WebGL with adaptive LOD, lazy loading, and functional 2D fallback.
