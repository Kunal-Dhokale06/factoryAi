import React, { Component, useMemo, useRef } from "react";
import type { ComponentRef, ErrorInfo, ReactNode } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Html, OrbitControls } from "@react-three/drei";
import type { Group, Mesh } from "three";
import { AlertTriangle, Maximize2, RotateCcw, ZoomIn, ZoomOut } from "lucide-react";
import type { DigitalTwinMachineState } from "../types/factory";

interface DigitalTwin3DSceneProps {
  machines: DigitalTwinMachineState[];
  selectedMachineId: string | null;
  statusFilter: "all" | "healthy" | "warning" | "critical" | "offline";
  onSelectMachine: (machineId: string) => void;
}

const STATUS_HEX: Record<string, string> = {
  healthy: "#10b981",
  warning: "#f59e0b",
  critical: "#ef4444",
  offline: "#64748b",
};

function hasWebGLSupport(): boolean {
  try {
    const canvas = document.createElement("canvas");
    return !!(
      window.WebGLRenderingContext &&
      (canvas.getContext("webgl2") || canvas.getContext("webgl") || canvas.getContext("experimental-webgl"))
    );
  } catch {
    return false;
  }
}

interface ErrorBoundaryProps {
  fallback: ReactNode;
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage: string;
}

class CanvasErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false, errorMessage: "" };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { hasError: true, errorMessage: error?.message || "WebGL 3D renderer error" };
  }

  componentDidCatch(error: Error, _info: ErrorInfo): void {
    console.error("DigitalTwin3DScene error:", error);
  }

  render(): ReactNode {
    if (this.state.hasError) {
      return (
        <div className="p-4 space-y-3">
          <div className="rounded border border-rose-500/40 bg-rose-950/25 px-3 py-2 text-xs text-rose-200 flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-rose-400 shrink-0" />
            <span>3D WebGL scene fallback active: {this.state.errorMessage}</span>
          </div>
          {this.props.fallback}
        </div>
      );
    }
    return this.props.children;
  }
}

const Fallback2DFloor: React.FC<{
  machines: DigitalTwinMachineState[];
  selectedMachineId: string | null;
  onSelectMachine: (id: string) => void;
}> = ({ machines, selectedMachineId, onSelectMachine }) => (
  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 p-4">
    {machines.map((m) => {
      const visual = m.pose?.visual_state || "healthy";
      const color = STATUS_HEX[visual] || STATUS_HEX.healthy;
      const selected = selectedMachineId === m.machine_id;
      return (
        <button
          key={m.machine_id}
          type="button"
          onClick={() => onSelectMachine(m.machine_id)}
          className={`rounded-lg border p-3 text-left bg-[#0B0F14] transition-colors ${
            selected ? "border-cyan-400" : "border-[#1F2733] hover:border-[#2B3647]"
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="font-mono text-xs font-bold text-cyan-300">{m.machine_id}</span>
            <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: color }} />
          </div>
          <p className="mt-1 text-xs font-semibold text-slate-100">{m.name}</p>
          <p className="mt-1 font-mono text-[11px] text-slate-400">
            Health {m.health_score.toFixed(1)}% · {visual.toUpperCase()}
          </p>
        </button>
      );
    })}
  </div>
);

interface MachineNodeProps {
  machine: DigitalTwinMachineState;
  selected: boolean;
  dimmed: boolean;
  onSelect: (id: string) => void;
}

const MachineAssembly3D: React.FC<MachineNodeProps> = ({
  machine,
  selected,
  dimmed,
  onSelect,
}) => {
  const animRef = useRef<Mesh>(null);
  const armRef = useRef<Group>(null);
  const beaconRef = useRef<Mesh>(null);

  const visual = machine.pose?.visual_state || "healthy";
  const color = STATUS_HEX[visual] || STATUS_HEX.healthy;
  const isRunning = machine.operating_status === "running" && visual !== "offline";
  const isCritical = visual === "critical";
  const [px, py, pz] = machine.pose?.position ?? [0, 0, 0];
  const dims = machine.pose?.dimensions ?? [2, 2, 2];
  const zoneRadius = machine.pose?.safety_zone_radius ?? 2.1;

  useFrame((state, delta) => {
    const t = state.clock.elapsedTime;
    if (beaconRef.current) {
      const pulse = isCritical ? 1.0 + Math.sin(t * 5.0) * 0.2 : 1.0;
      beaconRef.current.scale.setScalar(pulse);
    }
    if (!isRunning) return;

    if (machine.machine_type === "cnc_cutting_machine" && animRef.current) {
      animRef.current.rotation.y += delta * 6.0;
    } else if (machine.machine_type === "hydraulic_press" && animRef.current) {
      animRef.current.position.y = 1.45 + Math.sin(t * 2.2) * 0.25;
    } else if (machine.machine_type === "robotic_arm" && armRef.current) {
      armRef.current.rotation.y = Math.sin(t * 1.4) * 0.55;
    } else if (machine.machine_type === "conveyor_system" && animRef.current) {
      animRef.current.position.x = ((t * 0.9) % 2.4) - 1.2;
    } else if (machine.machine_type === "assembly_machine" && animRef.current) {
      animRef.current.position.y = 1.35 + Math.sin(t * 3.0) * 0.14;
    }
  });

  const bodyOpacity = dimmed ? 0.32 : 1.0;
  const firstAnomaly = machine.active_anomalies?.[0];
  const primaryReading = useMemo(() => {
    const entries = Object.entries(machine.latest_readings || {});
    if (entries.length === 0) return null;
    if (firstAnomaly && machine.latest_readings[firstAnomaly.sensor_name] !== undefined) {
      return [firstAnomaly.sensor_name, machine.latest_readings[firstAnomaly.sensor_name]] as const;
    }
    return entries[0];
  }, [machine.latest_readings, firstAnomaly]);

  return (
    <group
      position={[px, py, pz]}
      onClick={(e) => {
        e.stopPropagation();
        onSelect(machine.machine_id);
      }}
      onPointerOver={(e) => {
        e.stopPropagation();
        document.body.style.cursor = "pointer";
      }}
      onPointerOut={() => {
        document.body.style.cursor = "auto";
      }}
    >
      {/* Safety Zone Ring */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.015, 0]}>
        <ringGeometry args={[zoneRadius - 0.12, zoneRadius, 36]} />
        <meshBasicMaterial
          color={selected ? "#22d3ee" : color}
          transparent
          opacity={selected ? 0.9 : isCritical ? 0.78 : dimmed ? 0.16 : 0.42}
        />
      </mesh>

      {/* Monitoring Point Sensor Node */}
      <mesh position={[0, 0.25, dims[2] / 2 + 0.45]}>
        <sphereGeometry args={[0.11, 12, 12]} />
        <meshStandardMaterial color="#22d3ee" emissive="#0891b2" emissiveIntensity={0.6} />
      </mesh>

      {/* Distinct Industrial Geometry by Machine Type (low-poly for Intel integrated GPU) */}
      {machine.machine_type === "cnc_cutting_machine" && (
        <group>
          <mesh position={[0, 0.95, 0]}>
            <boxGeometry args={[2.3, 1.9, 1.8]} />
            <meshStandardMaterial color="#273244" metalness={0.35} roughness={0.55} transparent opacity={bodyOpacity} />
          </mesh>
          <mesh position={[0, 1.05, 0.92]}>
            <boxGeometry args={[1.3, 0.9, 0.06]} />
            <meshStandardMaterial color="#0ea5e9" transparent opacity={dimmed ? 0.15 : 0.35} />
          </mesh>
          <mesh ref={animRef} position={[0, 1.35, 0.15]}>
            <cylinderGeometry args={[0.18, 0.18, 0.7, 12]} />
            <meshStandardMaterial color="#94a3b8" metalness={0.6} roughness={0.3} />
          </mesh>
        </group>
      )}

      {machine.machine_type === "hydraulic_press" && (
        <group>
          <mesh position={[0, 0.3, 0]}>
            <boxGeometry args={[2.1, 0.6, 1.8]} />
            <meshStandardMaterial color="#232d3d" metalness={0.4} roughness={0.5} transparent opacity={bodyOpacity} />
          </mesh>
          <mesh position={[-0.75, 1.45, 0]}>
            <boxGeometry args={[0.32, 2.2, 1.2]} />
            <meshStandardMaterial color="#334155" transparent opacity={bodyOpacity} />
          </mesh>
          <mesh position={[0.75, 1.45, 0]}>
            <boxGeometry args={[0.32, 2.2, 1.2]} />
            <meshStandardMaterial color="#334155" transparent opacity={bodyOpacity} />
          </mesh>
          <mesh position={[0, 2.55, 0]}>
            <boxGeometry args={[2.0, 0.45, 1.4]} />
            <meshStandardMaterial color="#1e293b" transparent opacity={bodyOpacity} />
          </mesh>
          <mesh ref={animRef} position={[0, 1.45, 0]}>
            <boxGeometry args={[1.05, 0.55, 0.95]} />
            <meshStandardMaterial color="#f59e0b" metalness={0.45} roughness={0.4} transparent opacity={bodyOpacity} />
          </mesh>
        </group>
      )}

      {machine.machine_type === "robotic_arm" && (
        <group>
          <mesh position={[0, 0.3, 0]}>
            <cylinderGeometry args={[0.7, 0.85, 0.6, 16]} />
            <meshStandardMaterial color="#263142" transparent opacity={bodyOpacity} />
          </mesh>
          <group ref={armRef} position={[0, 0.6, 0]}>
            <mesh position={[0, 0.65, 0]}>
              <boxGeometry args={[0.42, 1.3, 0.42]} />
              <meshStandardMaterial color="#ea580c" transparent opacity={bodyOpacity} />
            </mesh>
            <mesh position={[0.48, 1.25, 0]} rotation={[0, 0, -0.5]}>
              <boxGeometry args={[0.3, 1.15, 0.3]} />
              <meshStandardMaterial color="#fb923c" transparent opacity={bodyOpacity} />
            </mesh>
            <mesh position={[0.92, 1.55, 0]}>
              <boxGeometry args={[0.28, 0.28, 0.35]} />
              <meshStandardMaterial color="#94a3b8" transparent opacity={bodyOpacity} />
            </mesh>
          </group>
        </group>
      )}

      {machine.machine_type === "conveyor_system" && (
        <group>
          <mesh position={[0, 0.72, 0]}>
            <boxGeometry args={[3.2, 0.28, 1.25]} />
            <meshStandardMaterial color="#1f2937" transparent opacity={bodyOpacity} />
          </mesh>
          <mesh position={[-1.2, 0.35, 0]}>
            <boxGeometry args={[0.22, 0.7, 1.0]} />
            <meshStandardMaterial color="#334155" transparent opacity={bodyOpacity} />
          </mesh>
          <mesh position={[1.2, 0.35, 0]}>
            <boxGeometry args={[0.22, 0.7, 1.0]} />
            <meshStandardMaterial color="#334155" transparent opacity={bodyOpacity} />
          </mesh>
          <mesh ref={animRef} position={[0, 1.02, 0]}>
            <boxGeometry args={[0.46, 0.34, 0.46]} />
            <meshStandardMaterial color="#06b6d4" transparent opacity={bodyOpacity} />
          </mesh>
        </group>
      )}

      {machine.machine_type === "assembly_machine" && (
        <group>
          <mesh position={[0, 0.4, 0]}>
            <boxGeometry args={[2.3, 0.8, 1.8]} />
            <meshStandardMaterial color="#232d3d" transparent opacity={bodyOpacity} />
          </mesh>
          <mesh position={[-0.95, 1.45, 0]}>
            <boxGeometry args={[0.22, 1.4, 0.28]} />
            <meshStandardMaterial color="#475569" transparent opacity={bodyOpacity} />
          </mesh>
          <mesh position={[0.95, 1.45, 0]}>
            <boxGeometry args={[0.22, 1.4, 0.28]} />
            <meshStandardMaterial color="#475569" transparent opacity={bodyOpacity} />
          </mesh>
          <mesh position={[0, 2.15, 0]}>
            <boxGeometry args={[2.2, 0.32, 0.55]} />
            <meshStandardMaterial color="#334155" transparent opacity={bodyOpacity} />
          </mesh>
          <mesh ref={animRef} position={[0, 1.35, 0]}>
            <boxGeometry args={[0.65, 0.5, 0.55]} />
            <meshStandardMaterial color="#38bdf8" transparent opacity={bodyOpacity} />
          </mesh>
        </group>
      )}

      {/* Status Beacon */}
      <mesh ref={beaconRef} position={[0, dims[1] + 0.45, 0]}>
        <sphereGeometry args={[0.2, 14, 14]} />
        <meshStandardMaterial
          color={color}
          emissive={color}
          emissiveIntensity={isCritical ? 1.5 : 0.9}
        />
      </mesh>

      {/* Lightweight Floating HUD Callout */}
      <Html position={[0, dims[1] + 1.05, 0]} center distanceFactor={16}>
        <div
          onClick={() => onSelect(machine.machine_id)}
          className={`cursor-pointer select-none rounded border px-2 py-1 text-[10px] shadow-lg backdrop-blur-sm whitespace-nowrap transition-all ${
            isCritical
              ? "border-rose-500 bg-rose-950/90 text-rose-100"
              : selected
                ? "border-cyan-400 bg-[#0E131A]/95 text-cyan-200"
                : "border-[#2B3647] bg-[#0E131A]/85 text-slate-200"
          }`}
        >
          <div className="flex items-center gap-1.5 font-mono font-semibold">
            <span
              className="inline-block h-2 w-2 rounded-full"
              style={{ backgroundColor: color }}
            />
            <span>{machine.machine_id}</span>
            <span className="text-slate-400">{machine.health_score.toFixed(0)}%</span>
          </div>
          {isCritical && primaryReading && (
            <div className="mt-0.5 text-[9px] font-mono text-rose-200">
              {primaryReading[0]}: {primaryReading[1].toFixed(1)}
              {firstAnomaly ? ` · ${firstAnomaly.severity.toUpperCase()}` : ""}
            </div>
          )}
        </div>
      </Html>
    </group>
  );
};

export const DigitalTwin3DScene: React.FC<DigitalTwin3DSceneProps> = ({
  machines,
  selectedMachineId,
  statusFilter,
  onSelectMachine,
}) => {
  const controlsRef = useRef<ComponentRef<typeof OrbitControls>>(null);
  const webglReady = useMemo(() => hasWebGLSupport(), []);

  const handleResetCamera = () => {
    const ctrl = controlsRef.current;
    if (!ctrl) return;
    ctrl.object.position.set(0, 9.5, 14.5);
    ctrl.target.set(0, 0.8, 0);
    ctrl.update();
  };

  const handleZoom = (factor: number) => {
    const ctrl = controlsRef.current;
    if (!ctrl) return;
    const cam = ctrl.object;
    const offset = cam.position.clone().sub(ctrl.target);
    offset.multiplyScalar(factor);
    const len = offset.length();
    if (len >= 5 && len <= 30) {
      cam.position.copy(ctrl.target).add(offset);
      ctrl.update();
    }
  };

  const fallbackView = (
    <Fallback2DFloor
      machines={machines}
      selectedMachineId={selectedMachineId}
      onSelectMachine={onSelectMachine}
    />
  );

  if (!webglReady) {
    return (
      <div className="rounded-lg border border-[#1F2733] bg-[#080C11] p-4 space-y-3">
        <div className="rounded border border-amber-500/40 bg-amber-950/25 px-3 py-2 text-xs text-amber-200">
          WebGL context unavailable in this browser; displaying interactive 2D floor topology fallback.
        </div>
        {fallbackView}
      </div>
    );
  }

  return (
    <div className="relative h-[420px] lg:h-full w-full min-h-[340px] rounded-lg border border-[#1F2733] bg-[#080C11] overflow-hidden">
      {/* Camera Toolbar */}
      <div className="absolute top-3 right-3 z-20 flex items-center gap-1.5 rounded-md border border-[#2B3647] bg-[#0E131A]/90 p-1 backdrop-blur-sm">
        <button
          type="button"
          onClick={() => handleZoom(0.82)}
          className="rounded p-1.5 text-slate-300 hover:bg-[#171D26] hover:text-cyan-300"
          title="Zoom In"
          aria-label="Zoom In"
        >
          <ZoomIn className="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          onClick={() => handleZoom(1.22)}
          className="rounded p-1.5 text-slate-300 hover:bg-[#171D26] hover:text-cyan-300"
          title="Zoom Out"
          aria-label="Zoom Out"
        >
          <ZoomOut className="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          onClick={handleResetCamera}
          className="inline-flex items-center gap-1 rounded px-2 py-1 text-[11px] font-medium text-slate-200 hover:bg-[#171D26] hover:text-cyan-300"
          title="Reset Camera"
        >
          <RotateCcw className="h-3 w-3" />
          Reset Camera
        </button>
      </div>

      {/* Hardware Profile Badge */}
      <div className="absolute bottom-3 left-3 z-20 flex items-center gap-2 rounded border border-[#2B3647] bg-[#0E131A]/90 px-2.5 py-1 text-[10px] font-mono text-slate-300">
        <Maximize2 className="h-3 w-3 text-cyan-400" />
        <span>Drag: Rotate · Scroll: Zoom · Click Machine: Inspect · WebGL Integrated-GPU Profile</span>
      </div>

      <CanvasErrorBoundary fallback={fallbackView}>
        <Canvas
          dpr={[1, 1.5]}
          shadows={false}
          gl={{ antialias: true, powerPreference: "default" }}
          camera={{ position: [0, 9.5, 14.5], fov: 42, near: 0.1, far: 100 }}
        >
          <color attach="background" args={["#080c11"]} />
          <ambientLight intensity={0.85} />
          <hemisphereLight args={["#cbd5e1", "#0f172a", 0.55]} />
          <directionalLight position={[10, 16, 10]} intensity={1.15} />

          {/* Production Floor */}
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.01, 0]}>
            <planeGeometry args={[26, 14]} />
            <meshStandardMaterial color="#0e141c" roughness={0.9} metalness={0.1} />
          </mesh>

          {/* Conveyor Line Floor Spine */}
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.005, 0]}>
            <planeGeometry args={[21, 0.4]} />
            <meshBasicMaterial color="#0e7490" transparent opacity={0.35} />
          </mesh>

          {/* Lightweight native Three.js floor grid */}
          <gridHelper args={[26, 26, "#2b3647", "#18212c"]} position={[0, 0.002, 0]} />

          {machines.map((machine) => {
            const visual = machine.pose?.visual_state || "healthy";
            const dimmed = statusFilter !== "all" && visual !== statusFilter;
            return (
              <MachineAssembly3D
                key={machine.machine_id}
                machine={machine}
                selected={selectedMachineId === machine.machine_id}
                dimmed={dimmed}
                onSelect={onSelectMachine}
              />
            );
          })}

          <OrbitControls
            ref={controlsRef}
            target={[0, 0.8, 0]}
            enableDamping
            dampingFactor={0.08}
            minDistance={5}
            maxDistance={28}
            maxPolarAngle={Math.PI / 2 - 0.06}
          />
        </Canvas>
      </CanvasErrorBoundary>
    </div>
  );
};
