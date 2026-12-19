# FactoryMind AI — Hybrid OpenUSD + Browser 3D Digital Twin

## Architecture Overview

Because this development workstation uses **Intel integrated graphics** (no NVIDIA RTX GPU), FactoryMind AI implements a **hardware-respectful hybrid 3D Digital Twin architecture**:

1. **OpenUSD Scene Layer (`omniverse/`)**:
   - Uses official Python OpenUSD bindings (`usd-core`, `pxr.Usd`, `pxr.UsdGeom`, `pxr.UsdLux`, `pxr.Sdf`) — no Omniverse RTX GPU runtime required.
   - Generates Omniverse-compatible ASCII `.usda` assets (`omniverse/assets/machine_assemblies.usda`) and the factory stage (`omniverse/scenes/factory_main.usda`).
   - Synchronizes machine telemetry, visual beacon colors, predictive risk attributes, and workflow state via `backend/app/digital_twin/`.

2. **Browser 3D WebGL Viewer (`frontend/src/components/DigitalTwin3DScene.tsx` & `frontend/src/pages/DigitalTwinPage.tsx`)**:
   - Uses **React Three Fiber + Three.js + `@react-three/drei`** running in lightweight WebGL tuned for integrated graphics (`dpr={[1, 1.5]}`, low-poly industrial assemblies, bounded lighting, no heavy post-processing shaders).
   - Receives real-time updates from the existing backend REST endpoints (`/api/digital-twin/*`) and WebSocket stream (`/ws/factory`).

3. **Safety & Authority Boundary**:
   - The digital twin is strictly a **visualization and synchronization layer**.
   - It never sends physical equipment commands, never bypasses Decision-Making rules, and never overrides Human-in-the-Loop approval gates.

---

## OpenUSD Scene Structure (`omniverse/scenes/factory_main.usda`)

```text
/Factory
├── /Environment
│   ├── /ProductionFloor
│   └── /KeyLight
├── /ProductionLine
│   ├── /CNC_M101             (machine_id: M-101, Geometry ref + StatusBeacon)
│   ├── /HydraulicPress_M102  (machine_id: M-102, Geometry ref + StatusBeacon)
│   ├── /RoboticArm_M103      (machine_id: M-103, Geometry ref + StatusBeacon)
│   ├── /Conveyor_M104        (machine_id: M-104, Geometry ref + StatusBeacon)
│   └── /AssemblyMachine_M105 (machine_id: M-105, Geometry ref + StatusBeacon)
├── /SafetyZones
│   └── /Zone_M101 .. /Zone_M105
└── /MonitoringPoints
    └── /SensorNode_M101 .. /SensorNode_M105
```

Custom USD attributes stored on each machine prim (`factorymind:*`):
- `factorymind:machineId`, `factorymind:machineName`, `factorymind:machineType`
- `factorymind:backendPrimPath` (1:1 mapping to `factory_machines.usd_prim_path`)
- `factorymind:operatingStatus`, `factorymind:healthStatus`, `factorymind:healthScore`, `factorymind:visualState`
- `factorymind:sensor:*` (actual backend sensor values)
- `factorymind:riskScore`, `factorymind:riskLevel`, `factorymind:workflowState`

---

## Dependencies & Commands

### Backend OpenUSD (`usd-core`)
```bash
python -m pip install usd-core
```

Generate and validate OpenUSD assets and stage:
```bash
python omniverse/scripts/create_factory_scene.py
```

Sync live FastAPI telemetry into the OpenUSD `.usda` layer:
```bash
python omniverse/scripts/update_machine_state.py --api-base http://localhost:8000/api
```

### Browser 3D Viewer
```bash
cd frontend
npm install
npm run dev
```
Open **Digital Twin** in the FactoryMind AI sidebar.

### Opening in NVIDIA Omniverse (When RTX Hardware Is Available)
1. Install **NVIDIA Omniverse Launcher** and **USD Composer** on an RTX-capable workstation.
2. Open `omniverse/scenes/factory_main.usda` directly in USD Composer (relative reference `../assets/machine_assemblies.usda` resolves automatically).
3. Run `POST /api/digital-twin/sync` or `omniverse/scripts/update_machine_state.py` to mutate `factory_main.usda` attributes and reload the stage layer.

---

## Real-Time Synchronization Flow

1. Initial load fetches `GET /api/digital-twin/status`, `GET /api/digital-twin/scene`, and `GET /api/digital-twin/machines`.
2. WebSocket `/ws/factory` streams `sensor_readings`, `machine_status_changed`, `factory_event`, `monitoring_finding`, `predictive_assessment`, `operational_decision`, `workflow_*`, and `digital_twin_sync` frames.
3. Visual states update reactively without reloading the 3D scene:
   - **Healthy**: Green beacon (`#10b981`)
   - **Warning**: Amber beacon (`#f59e0b`)
   - **Critical**: Red beacon + highlighted safety ring + floating alert callout (`#ef4444`)
   - **Offline**: Grey beacon (`#64748b`)

---

## Implementation Status Matrix

| Component | Classification | Notes |
|---|---|---|
| OpenUSD `.usda` generation & validation (`usd-core`) | **Implemented & tested** | Validated via `pxr.Usd.Stage.Open` in pytest and CLI |
| Backend Digital Twin APIs (`/api/digital-twin/*`) | **Implemented & tested** | Connected to PostgreSQL & `/ws/factory` |
| React Three Fiber + Three.js 3D WebGL viewer | **Implemented & tested** | Optimized for Intel integrated graphics |
| Machine telemetry & agent state sync | **Simulated (backend simulator + deterministic rules)** | Uses Phase 2–6 backend state, no physical PLC |
| Live NVIDIA Omniverse Kit / USD Composer streaming | **Requires NVIDIA Omniverse installation** | Not installed on Intel integrated GPU laptop |
| NVIDIA Isaac Sim physics cell | **Pending external configuration** | Requires RTX GPU + Isaac Sim runtime |
