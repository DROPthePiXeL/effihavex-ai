# EffiHavex AI — Master Specification

## 1. Product Vision
EffiHavex AI is a universal, modular, local-first intelligent home management and optimization platform integrated with Home Assistant. It covers electricity, heating/cooling, water/DHW, gas/fuels, indoor comfort, IAQ, lighting, appliances, battery storage, EVs, building thermal behavior, equipment maintenance, operating costs, automation, and predictive planning.

## 2. Core Capabilities
- **Multi-domain & Cross-Domain Optimization:** Coordinate electrical, thermal, hydraulic, lighting, blinds, occupancy, weather, tariffs, comfort, and equipment longevity jointly.
- **Arbitrary Home Configurations:** Support homes without PV, battery, heat pump, EV, or 3D models; progressively unlock features as configuration and data quality grow.
- **Local-First Edge Operation:** Designed for Intel N100-class Home Assistant hosts without mandatory cloud AI dependencies.

## 3. Global Engineering Invariants
1. No hardcoded reference-home equipment or national tariff rules.
2. No silent demonstration-data fallback in live mode.
3. No fabricated measurements, confidence scores, or savings.
4. No duplicated resource accounting or financial savings.
5. No unauthorized actuator execution or unsupported hardware commands.
6. No future-data leakage during historical evaluation/backtesting.
7. Never treat correlation as causation or simulation as hardware qualification.
8. Never assume solver feasibility guarantees physical correctness.
