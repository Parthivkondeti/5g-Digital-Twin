# Project handoff

## Read this first
The full project plan is in `docs/Plan.txt`. Read it before making project changes. It is the source of truth for the 20 phases, technology choices, and scope.

## Project goal
Build a software prototype that forecasts 5G traffic, simulates network behavior, tests resource configurations in a Digital Twin, and recommends a configuration. It will not connect to or control a live telecom network.

## Current progress
We are working on **Phase 3: Build the network model**. I have a Python simulator with static scenarios. We are trying to finish repeatable low-load, daily-peak, and burst patterns, plus congestion and reduced-bandwidth scenarios.

The simulator’s latency is an estimate. “Unserved demand” is a capacity-shortfall estimate, not measured latency or packet loss.

## Fixed ML decision
- Primary traffic forecasting model: **XGBoost regression**
- Baseline for comparison: last-value or seasonal-naive forecast
- Forecast horizon: 15 minutes ahead
- LSTM: optional comparison only, if time permits and it adds value
- Do not replace XGBoost with Random Forest

## Next phases
- Phase 4: Mininet emulation; optional, only if it answers a useful project question
- Phase 5: MySQL data pipeline
- Phase 6: Dataset design and preparation
- Phase 7: Data preprocessing and feature engineering
- Phase 8: Train and evaluate the ML models

## How I want help
I’m learning and want to write most of the code myself. Explain the purpose first, give me small tasks and hints, and review or debug my code. Don’t generate whole files unless I explicitly ask.

## First task
Inspect the existing project files, especially `simulator.py`, before changing anything. Continue Phase 3 using the code that is actually there. Don’t assume proposed replacement code was pasted or run.
