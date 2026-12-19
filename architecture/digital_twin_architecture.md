# FactoryMind AI — 3D Digital Twin Architecture (Omniverse + OpenUSD + Isaac Sim)

## 1. Design Goal

The 3D Digital Twin mirrors the physical/simulated smart factory in **NVIDIA Omniverse** using **OpenUSD (Universal Scene Description)** so operators and engineers can inspect machine spatial relationships, real-time thermal/vibration health overlays, active maintenance alerts, and optional robotic material-handling cells in 3D—driven directly by FactoryMind AI's backend state and Execution Agent commands.

---

## 2. Digital Twin Architecture & Bidirectional Sync

```mermaid
flowchart LR
    subgraph Backend["FactoryMind Backend (FastAPI + Agents)"]
        SIM["Sensor Simulator"]
        EX["Execution & Orchestration Agent"]
        WS_TWIN["WebSocket Hub (/ws/twin)"]
        API_TWIN["Twin REST API (/api/v1/twin/*)"]
    end

    subgraph Bridge["digital_twin/omniverse_bridge"]
        CLIENT["Async WebSocket Twin Client"]
        MAPPER["Telemetry-to-USD Attribute Mapper"]
        USD_WRITER["pxr.Usd / Omniverse Kit Stage Mutator"]
    end

    subgraph Omniverse["NVIDIA Omniverse Runtime"]
        STAGE["OpenUSD Factory Stage (.usda / .usd)\n/Factory/Lines/LINE_A/*"]
        KIT["Omniverse Kit / USD Composer Renderer"]
        ISAAC["Optional: NVIDIA Isaac Sim\n(AMR & Pick-and-Place Physics)"]
    end

    SIM -->|Telemetry Deltas| WS_TWIN
    EX -->|Visual Alerts & Setpoint Changes| WS_TWIN
    WS_TWIN <-->|JSON State Deltas & Acks| CLIENT
    API_TWIN -->|Snapshot Sync| CLIENT
    CLIENT --> MAPPER --> USD_WRITER --> STAGE
    STAGE <--> KIT
    ISAAC -. optional robotic cells & sensor feedback .-> STAGE
    ISAAC -. optional physics telemetry .-> API_TWIN
```

---

## 3. OpenUSD Factory Scene Hierarchy

Every physical/simulated asset in PostgreSQL `machines.usd_prim_path` maps 1:1 to a deterministic prim path in the OpenUSD stage (`digital_twin/usd/factory_floor.usda`):

```text
/Factory
├── /Environment
│   ├── /FloorPlane
│   ├── /Lighting
│   └── /SafetyZones
└── /Lines
    ├── /LINE_A
    │   ├── /CNC_MILL_01          (machine_id: CNC-MILL-01)
    │   │   ├── /Geometry
    │   │   ├── /SpindleAssembly  (animated RPM + thermal/vibration shader attr)
    │   │   └── /StatusBeacon     (emissive color: GREEN | AMBER | RED | BLUE)
    │   ├── /PRESS_HYD_02         (machine_id: PRESS-HYD-02)
    │   │   ├── /Geometry
    │   │   ├── /HydraulicRam     (stroke animation + pressure shader attr)
    │   │   └── /StatusBeacon
    │   └── /CONVEYOR_01          (machine_id: CONVEYOR-01)
    └── /LINE_B
        └── /ROBOT_ARM_01         (machine_id: ROBOT-ARM-01 — optional Isaac Sim articulation)
```

### Custom OpenUSD Attributes (`factorymind:*` namespace)

Each machine prim carries custom typed USD attributes updated by the Omniverse Bridge:

| USD Attribute | Type | Source | Visual / Simulation Effect |
|---|---|---|---|
| `factorymind:machineState` | `string` | `machines.current_state` | Drives beacon color (`RUNNING`=green, `WARNING`=amber, `FAULT`=red, `MAINTENANCE`=blue) |
| `factorymind:temperatureC` | `float` | `SensorReading.temperature_c` | Drives thermal overlay / shader tint intensity on housing prim |
| `factorymind:vibrationMmS` | `float` | `SensorReading.vibration_mm_s` | Drives subtle procedural vibration displacement or alert pulse frequency |
| `factorymind:spindleRpm` | `float` | `SensorReading.spindle_rpm` | Animates spindle rotation rate in USD / Kit timeline |
| `factorymind:activeWorkflowId` | `string` | `workflow_runs.id` | Links 3D inspection tooltip to active FactoryMind workflow |
| `factorymind:alertSeverity` | `string` | `AnomalyReport.severity` | Triggers pulsing warning halo on affected sub-assembly prim |

---

## 4. Omniverse Bridge Service (`digital_twin/omniverse_bridge/`)

### Why Out-of-Process Bridge?
NVIDIA Omniverse Kit / `pxr` (OpenUSD Python bindings) requires specific Python runtimes and GPU/Kit context that should not be tightly coupled into the FastAPI web server process.

### Operating Modes
1. **Standalone OpenUSD Mode (Headless / File-Synced)**: Uses `pxr.Usd` (from `usd-core` or Omniverse Python) to mutate an `.usda`/`.usd` stage or live layer on disk so any connected Omniverse USD Composer / Kit viewer reloads live layer deltas.
2. **Omniverse Kit Extension / Live Sync Mode**: Runs inside Omniverse Kit or connects via Omniverse Nucleus/Live Sync, receiving WebSocket `twin.state_delta` messages from `/ws/twin` and mutating stage prims on each Kit update tick.
3. **Degraded / Twin-Offline Mode**: If no Omniverse bridge is connected, the FastAPI backend logs `twin_sync_status="bridge_disconnected"` honestly and continues full agentic orchestration without blocking.

---

## 5. Optional NVIDIA Isaac Sim Robotics Extension (`digital_twin/isaac_sim/`)

For Phase 5/6 extension into physical robotics:
- **Use Case**: Simulating an Autonomous Mobile Robot (AMR) or 6-DOF robotic arm (`ROBOT-ARM-01` in `/Factory/Lines/LINE_B`) that responds to **Execution & Orchestration Agent** commands (e.g., pausing part loading onto a faulting CNC machine or rerouting WIP totes to a healthy line).
- **Integration Pattern**:
  - Standalone `SimulationApp` loop reads `ArticulationView` joint positions/efforts/contact forces and streams normalized `SensorReading` frames into `POST /api/v1/telemetry/ingest`.
  - Listens to `/ws/twin` for `ExecutionAgent` robotic task dispatches (e.g., `HALT_CELL_FEED`, `REROUTE_AMR_TO_STATION`).
  - Completely optional: core FactoryMind AI functions cleanly using the Python `SensorSimulator` even on machines without Isaac Sim GPU hardware.
