# ADR-004 S2 operating commitments and causal replay

Implemented for offline development.

The S2 MILP combines existing electrical constraints and tariff terms with
exact affine transitions for one thermal zone and a mixed DHW tank.
Two exclusive destination indicators represent space and water heating.
Switching between those modes keeps the compressor running. Start and stop
limits use elapsed UTC time and account for compressor history from before
the horizon. A declared device outage can interrupt minimum runtime.
A new voluntary start or stop must complete its dwell within the
modeled horizon unless its runtime ends with a declared outage.

The validator recomputes AC and battery flows, then replays each interval
with the S2 simulator. It checks thermal bounds at sampled endpoints,
final temperature and energy bands, and tracks unintended shedding
or curtailment. The optimizer returns an empty schedule when a timed-out
incumbent exceeds its configured gap or fails engineering checks.

The S2 formulation can omit a grid direction binary when the import
price strictly exceeds the export credit. Netting opposing flows
preserves AC balance, lowers cost and cannot raise the demand peak.
The independent validator still checks all grid direction pairs,
including proposals that ended at a solver limit.

The S1 replay constructs each planning horizon from the configuration
revision and forecasts and tariffs available at that boundary. It uses
the carried battery state and realized tariff-period demand peak. It
simulates only the first validated action and makes a fresh decision
at the next boundary. Missing data, solver failure and invalid proposals
select an idle battery action. Actual import and export use the tighter
of declared and realized capacity. PV curtailment gives priority to local
loads when realized generation differs.

Each replay is one complete declared billing window. The final tariff
settles realized grid energy independently of the information used for
planning. The replay scores unmet load and terminal reserve shortfall
alongside billing and battery throughput.

The 1R1C model, constant COP, perfect mixing and interval sampling define
the synthetic verification boundary. [MPC reference](https://sites.engineering.ucsb.edu/~jbraw/mpc/)
