# FactoryMind AI — 3D Digital Twin (Omniverse + OpenUSD + Optional Isaac Sim)

> **Status**: Phase 1 Scaffolding Only. Implemented in Phase 5 per `architecture/digital_twin_architecture.md`.

## Planned Layout
- `usd/`: OpenUSD factory floor stage (`.usda`) and machine asset hierarchy (`/Factory/Lines/*`).
- `omniverse_bridge/`: Out-of-process Python bridge subscribing to `/ws/twin` and updating OpenUSD prim attributes (`factorymind:*`).
- `isaac_sim/`: Optional NVIDIA Isaac Sim standalone `SimulationApp` extension for robotic material handling (`ROBOT-ARM-01`).
