# FactoryMind AI — Predictive Risk Calculation Technical Audit & Explanation

This document explains the exact implementation of how **FactoryMind AI** computes machine failure risk in the **Predictive Intelligence Agent**, based strictly on the current backend source code.

---

## 1. High-Level Architecture & Execution Flow

The Predictive Intelligence Agent does **not** use a trained machine-learning model. It uses a **transparent, deterministic, weighted heuristic risk model** (`scoring_methodology = "deterministic_weighted_risk_model"` in `backend/app/agents/predictive_agent.py`) that combines:
1. Live machine snapshot & sensor thresholds (`FactoryMachine`)
2. Historical time-series readings (`SensorReading`)
3. Active and recent anomalies detected by the Monitoring Agent (`MonitoringFinding`)
4. Temporal & compound failure patterns (`detect_failure_patterns`)

### End-to-End Data Flow

```mermaid
flowchart TD
    A[Smart Factory Simulator / Telemetry] -->|Persists readings & machine state| B[(PostgreSQL: factory_machines & sensor_readings)]
    A -->|In-memory batch stream| C[Monitoring Agent]
    C -->|Threshold rules & severity| D[(PostgreSQL: monitoring_findings)]
    C -->|Publishes anomaly_detected / anomaly_escalated| E[AgentMessage Bus]
    E -->|Event-driven asyncio.Queue| F[Predictive Intelligence Agent]
    G["REST API: GET /api/agents/predictive/machines/{id}/risk"] --> F
    B -->|24h & 60m SensorReading history + sensor_config| F
    D -->|24h MonitoringFinding records| F
    F --> H[1. compute_sensor_indicators: avg, min/max, std_dev, OLS slope, trend]
    H --> I[2. detect_failure_patterns: 7 temporal & compound rules]
    I --> J[3. calculate_predictive_risk: 5 weighted components, 0..100]
    J --> K[4. Classify risk_level & infer failure_category + recommendation]
    K --> L[(PostgreSQL: predictive_assessments, failure_patterns, maintenance_recommendations)]
    K -->|Publishes predictive_risk_assessed| M[Decision-Making Agent & WebSocket]
```

> **Note on NVIDIA Nemotron (`explain_risk_with_ai`)**: In `backend/app/agents/predictive_agent.py` (lines `1123–1148`), optional NVIDIA Nemotron reasoning is strictly **advisory narrative synthesis** after risk scoring. It does **not** alter `failure_risk_score`, `risk_level`, or `score_breakdown`.

---

## 2. Source Code References

| Component | File Path | Key Symbols / Lines |
|---|---|---|
| Risk weights, windows & pattern thresholds | `backend/app/agents/predictive_config.py` | `PredictiveWindowsConfig` (L10–18), `PredictiveRiskWeightsConfig` (L22–38), `PatternThresholdsConfig` (L41–52), `PredictiveAgentConfig` (L72–149) |
| Predictive indicator, pattern & risk engine | `backend/app/agents/predictive_agent.py` | `compute_sensor_indicators` (L308–400), `detect_failure_patterns` (L402–642), `calculate_predictive_risk` (L644–741), `_infer_failure_category` (L743–789), `analyze_machine` (L791–1121) |
| Monitoring Agent threshold & confidence logic | `backend/app/agents/monitoring_agent.py`, `backend/app/agents/monitoring_config.py` | `detect_anomalies_for_snapshot` (L231–292), `_evaluate_single_sensor` (L294–404), `calculate_rule_confidence` (L406–420), `evaluate_reading_batch` (L422–625) |
| Machine definitions & sensor bounds | `backend/app/services/simulator/machine_configs.py` | `DEFAULT_FACTORY_MACHINES` (L60–297) |
| Simulator deterministic health score (separate!) | `backend/app/services/simulator/health.py` | `calculate_machine_health` (L65–124) |
| Database ORM models | `backend/app/models/factory.py`, `backend/app/models/predictive.py` | `FactoryMachine`, `SensorReading`, `PredictiveAssessment`, `FailurePattern`, `MaintenanceRecommendation` |
| FastAPI endpoints | `backend/app/api/routes/predictive.py` | `/machines/{machine_id}/risk` (L116–150), `/assessments` (L68–88), `/recommendations` (L153–173) |

---

## 3. Input Parameters Confirmed From Code

Below is every parameter checked in `predictive_agent.py` and whether it actually influences `failure_risk_score`:

| Parameter | Used in Risk Score? | Exactly How It Is Used |
|---|---|---|
| **Temperature** (`temperature` / `motor_temperature`) | **Yes** | Checked in `current_deviation` (`normal_min` / `normal_max` excursion) and in `gradual_temperature_increase` / `hydraulic_thermal_degradation` patterns (`historical_trend`). |
| **Vibration** (`vibration`) | **Yes** | Checked in `current_deviation` and in `increasing_vibration_trend` pattern. |
| **Hydraulic pressure** (`hydraulic_pressure`) | **Yes** | Checked in `current_deviation` and in `repeated_hydraulic_pressure_drops` & `hydraulic_thermal_degradation` patterns. |
| **Motor load** (`motor_load`) | **Yes** | Checked in `current_deviation` and in `repeated_motor_overload` pattern. |
| **Conveyor speed** (`conveyor_speed`) | **Yes** | Checked in `current_deviation` and in `unstable_conveyor_speed` pattern (via `std_dev` and coefficient of variation `cv`). |
| **Spindle RPM** (`rpm`) | **Partially (Deviation only)** | Evaluated in `current_deviation` against `normal_min`/`normal_max`, **no dedicated failure pattern** rule in `detect_failure_patterns`. |
| **Historical readings** (`SensorReading`) | **Yes** | Fetched over `24h` (`long_cutoff`), filtered to analysis window (`60m` default, `w_min` configurable `5–1440m`) to compute OLS slope (`rate_of_change_per_min`), `avg`, `min`, `max`, `std_dev`, and trend classification. |
| **Rate of change** (`rate_of_change_per_min`) | **Yes (via Patterns)** | Computed via Ordinary Least Squares (OLS) linear regression over time (minutes). Triggers temporal patterns (`temp >= +0.08/min`, `vib >= +0.025/min`, `pressure <= -0.35/min`), adding points to `historical_trend`. |
| **Anomaly frequency** (`MonitoringFinding`) | **Yes** | Counts number of findings in the past 24 hours (`len(findings)`) and cumulative `occurrence_count` across them -> `anomaly_frequency` component (`0–20` pts). |
| **Anomaly duration** | **Yes** | Sums `(resolved_at or now) - detection_timestamp` in minutes across all 24h `MonitoringFinding` rows (min `0.25` min per finding) -> `abnormal_duration` component (`0–15` pts). |
| **Monitoring Agent findings** | **Yes** | Influences 4 components: active finding severity floor in `current_deviation`, pattern triggers in `historical_trend`, `len(findings)`/`occurrence_count` in `anomaly_frequency`, and time span in `abnormal_duration`. |
| **Machine `operating_status`** | **Yes** | Passed from `FactoryMachine.operating_status` (`running`, `idle`, `offline`, `breakdown`) -> `operating_state` component (`0–10` pts). |
| **Simulator `FactoryMachine.health_score`** | **No** | **Not passed** into `calculate_predictive_risk()`. Simulator health (`0–100`, where `100` is healthy) is computed independently in `backend/app/services/simulator/health.py`. Note: `calculate_predictive_risk` handles `"critical"`/`"warning"` strings if passed as `operating_status`, though `engine.py` stores `"running"`, `"idle"`, `"offline"`, or `"breakdown"` in `FactoryMachine.operating_status` and puts `"healthy"/"warning"/"critical"/"offline"` in `health_status`. |

---

## 4. Exact Risk Calculation Formula (`0–100`)

Defined in `PredictiveIntelligenceAgent.calculate_predictive_risk()` (`backend/app/agents/predictive_agent.py`, lines `644–741`) using weights from `PredictiveRiskWeightsConfig` (`predictive_config.py`, lines `22–38`):

$$\text{Risk Score} = \text{round}\Big(\min\big(100.0,\; \max(0.0,\; S_{\text{dev}} + S_{\text{trend}} + S_{\text{freq}} + S_{\text{dur}} + S_{\text{state}})\big),\; 2\Big)$$

Notice there are **five additive point components** whose maximum caps sum directly to **100.0 points** (`30 + 25 + 20 + 15 + 10 = 100`). No extra global division/normalization step is applied after summing because each sub-component is individually bounded to its weight budget.

### Component 1: Current Sensor Deviations (`S_dev`, max `30.0` points)

For each configured sensor $s$ present in `indicators`:
1. Compute sensor normal span: $\text{span}_s = \max(\text{normal\_max}_s - \text{normal\_min}_s,\; 1.0)$.
2. Compute out-of-range excursion ratio (0 if inside $[\text{normal\_min}_s, \text{normal\_max}_s]$):
   - If $\text{val}_s > \text{normal\_max}_s$:
     $$\text{ratio}_s = \min\left(\frac{\text{val}_s - \text{normal\_max}_s}{\text{span}_s \times 0.8},\; 1.0\right)$$
   - If $\text{val}_s < \text{normal\_min}_s$:
     $$\text{ratio}_s = \min\left(\frac{\text{normal\_min}_s - \text{val}_s}{\text{span}_s \times 0.8},\; 1.0\right)$$
3. Take the **worst single sensor** excursion:
   $$S_{\text{excursion}} = \max_{s} \big(\text{ratio}_s \times 30.0\big)$$
4. Apply a severity floor from currently **`active`** `MonitoringFinding` rows:
   - Any active `"critical"` finding $\implies$ floor $= 30.0 \times 0.90 = \mathbf{27.0}$
   - Else any active `"high"` finding $\implies$ floor $= 30.0 \times 0.65 = \mathbf{19.5}$
   - Else any active `"warning"` finding $\implies$ floor $= 30.0 \times 0.35 = \mathbf{10.5}$
   - Else floor $= 0.0$
5. Final component value:
   $$S_{\text{dev}} = \max(S_{\text{excursion}},\; \text{floor})$$

### Component 2: Historical Trends & Failure Patterns (`S_trend`, max `25.0` points)

First, `compute_sensor_indicators()` fits an OLS line $y = a + b \cdot t$ (with $t$ in minutes since the first sample in the window) for each sensor:
$$b = \frac{\sum (t_i - \bar{t})(y_i - \bar{y})}{\sum (t_i - \bar{t})^2}$$

Then `detect_failure_patterns()` checks 7 deterministic pattern rules:
1. `gradual_temperature_increase`: `temp_rising_slope_per_min >= 0.08` (and current > normal midpoint) OR (`current > normal_max` and trend == `"increasing"`).
2. `increasing_vibration_trend`: `vibration_rising_slope_per_min >= 0.025` (and max > `0.85 * normal_max`) OR (`current > normal_max` and vibration findings $\ge 1$).
3. `repeated_hydraulic_pressure_drops`: `pressure_falling_slope_per_min <= -0.35` OR pressure findings $\ge 2$ OR (`current < normal_min` and `min < normal_min`).
4. `repeated_motor_overload`: motor load findings $\ge 2$ OR `historical_avg >= 0.85 * normal_max` OR (`current > normal_max` and load findings $\ge 1$).
5. `unstable_conveyor_speed`: `std_dev >= 1.5` OR `cv >= 0.08` OR speed findings $\ge 2$.
6. `recurring_machine_shutdowns`: `unexpected_shutdown` findings $\ge 2$ OR window samples in `"offline"`/`"breakdown"` $\ge 2$ (always `"critical"` signal).
7. `hydraulic_thermal_degradation`: compound rule when both `repeated_hydraulic_pressure_drops` AND `gradual_temperature_increase` trigger simultaneously (always `"critical"` signal).

Points assigned per detected pattern:
- `"critical"` signal $\implies \mathbf{+12.0}$ pts
- `"high"` signal $\implies \mathbf{+8.0}$ pts
- `"medium"` / other $\implies \mathbf{+5.0}$ pts

$$S_{\text{trend}} = \min\left(\sum_{p \in \text{patterns}} \text{pts}(p),\; 25.0\right)$$

### Component 3: Repeated Anomaly Frequency (`S_freq`, max `20.0` points)

Over all `MonitoringFinding` rows for the machine in the past **24 hours** (`long_window_minutes = 1440`):
- Let $N = \text{len}(\text{findings})$ (distinct finding records).
- Let $O = \sum_{f} \max(f.\text{occurrence\_count},\; 1)$ (total observed tick occurrences across those findings).

$$S_{\text{freq}} = \min\Big((N \times 4.5) + \max(O - N,\; 0) \times 1.0,\; 20.0\Big)$$

### Component 4: Duration of Abnormal Conditions (`S_dur`, max `15.0` points)

Accumulates active/historical duration across all 24h `MonitoringFinding` rows:
$$D_{\text{min}} = \sum_{f \in \text{findings}} \max\left(\frac{(\text{resolved\_at}_f \text{ or } \text{now}) - \text{detection\_timestamp}_f}{60},\; 0.25\right)$$

$$S_{\text{dur}} = \min\left(\frac{D_{\text{min}}}{30.0} \times 15.0,\; 15.0\right)$$
*(Reaches the full `15.0` point cap at `30.0` cumulative abnormal minutes.)*

### Component 5: Machine Operating State (`S_state`, max `10.0` points)

Based on `operating_status.lower()` from `FactoryMachine.operating_status`:
- `"breakdown"` or `"offline"` $\implies \mathbf{10.0}$ pts
- `"critical"` $\implies 10.0 \times 0.85 = \mathbf{8.5}$ pts
- `"warning"` $\implies 10.0 \times 0.50 = \mathbf{5.0}$ pts
- `"idle"` $\implies 10.0 \times 0.10 = \mathbf{1.0}$ pt
- `"running"` / anything else $\implies \mathbf{0.0}$ pts

---

## 5. Risk Category Thresholds

Defined in `PredictiveRiskWeightsConfig` (`predictive_config.py` lines `32–34`) and evaluated in `calculate_predictive_risk()` (`predictive_agent.py` lines `725–732`):

| Risk Category (`risk_level`) | Numerical Score Boundary | Recommendation Priority | Suggested Urgency |
|---|---|---|---|
| **Critical** | `score >= 80.0` (`80.00 – 100.00`) | `urgent` | `immediate_dispatch` |
| **High** | `55.0 <= score < 80.0` (`55.00 – 79.99`) | `high` | `within_current_shift` |
| **Medium** | `25.0 <= score < 55.0` (`25.00 – 54.99`) | `medium` | `within_24_hours` |
| **Low** | `score < 25.0` (`0.00 – 24.99`) | `low` | `next_scheduled_pm` |

---

## 6. Step-by-Step Worked Numerical Example (`M-102: Hydraulic Press`)

### Step 1: Configured Machine Thresholds (`machine_configs.py`)
For **M-102 (`Hydraulic Press`)**:
- `temperature` (°C): `normal_min = 40.0`, `normal_max = 68.0` ($\text{span} = 28.0$), `warning_high = 76.0`, `critical_high = 88.0`
- `hydraulic_pressure` (bar): `normal_min = 160.0`, `normal_max = 210.0` ($\text{span} = 50.0$), `warning_low = 135.0`, `critical_low = 110.0`
- `vibration` (mm/s): `normal_min = 0.6`, `normal_max = 3.0` ($\text{span} = 2.4$), `warning_high = 4.8`, `critical_high = 7.2`

Assume `operating_status = "running"`.

### Step 2: Input Historical Readings (6 samples over last 10 minutes, every 2 min)
At $t = [0, 2, 4, 6, 8, 10]$ minutes:
- `temperature`: `[60.0, 65.0, 70.0, 75.0, 80.0, 85.0]` °C $\rightarrow$ current = `85.0 °C`
  - $\text{avg} = 72.5\text{ °C}$, $\text{min} = 60.0$, $\text{max} = 85.0$
  - OLS slope $= \frac{175.0}{70.0} = \mathbf{+2.5000\text{ °C/min}}$ ($\ge 0.224$ $\rightarrow$ `recent_trend = "increasing"`)
- `hydraulic_pressure`: `[185.0, 172.0, 159.0, 146.0, 133.0, 120.0]` bar $\rightarrow$ current = `120.0 bar`
  - $\text{avg} = 152.5\text{ bar}$, $\text{min} = 120.0$, $\text{max} = 185.0$
  - OLS slope $= \mathbf{-6.5000\text{ bar/min}}$ ($\le -0.40$ $\rightarrow$ `recent_trend = "decreasing"`)
- `vibration`: `[1.6, 1.6, 1.6, 1.6, 1.6, 1.6]` mm/s $\rightarrow$ current = `1.6 mm/s`
  - OLS slope $= 0.0000\text{ mm/s/min}$, `recent_trend = "stable"`
- Total samples = `6` ($\ge 5$ `min_samples_for_sufficient`) $\rightarrow$ `data_sufficiency = "sufficient"`.

### Step 3: Detected Monitoring Agent Findings
1. `high_temperature` (`status = "active"`, `severity = "high"` since $76.0 \le 85.0 < 88.0$), `occurrence_count = 3`, detected `8.0` minutes ago.
2. `low_hydraulic_pressure` (`status = "active"`, `severity = "high"` since $110.0 < 120.0 \le 135.0$), `occurrence_count = 4`, detected `6.0` minutes ago.

### Step 4: Detected Failure Patterns (`detect_failure_patterns`)
1. `gradual_temperature_increase`: slope $+2.5 \ge 0.08$ and $85.0 > 54.0$ $\rightarrow$ `severity_signal = "high"` ($85.0 \ge 76.0$).
2. `repeated_hydraulic_pressure_drops`: slope $-6.5 \le -0.35$ and $120.0 < 160.0$ $\rightarrow$ `severity_signal = "high"` ($120.0 \le 135.0$).
3. `hydraulic_thermal_degradation`: compound rule (both #1 and #2 present) $\rightarrow$ `severity_signal = "critical"`.

### Step 5: Component Risk Score Calculations
1. **Current Deviation (`S_dev`)**:
   - `temperature`: $\min\big((85.0 - 68.0)/(28.0 \times 0.8), 1.0\big) \times 30 = \min(0.7589, 1.0) \times 30 = 22.77$
   - `hydraulic_pressure`: $\min\big((160.0 - 120.0)/(50.0 \times 0.8), 1.0\big) \times 30 = \min(1.0, 1.0) \times 30 = 30.00$
   - `vibration`: inside $[0.6, 3.0] \implies 0.00$
   - Active finding severity floor (`"high"`): $30.0 \times 0.65 = 19.50$
   - $S_{\text{dev}} = \max(30.00, 19.50) = \mathbf{30.00}$
2. **Historical Trend (`S_trend`)**:
   - `8.0` (`high`) + `8.0` (`high`) + `12.0` (`critical`) = `28.0`
   - Clamped to cap: $\min(28.0, 25.0) = \mathbf{25.00}$
3. **Anomaly Frequency (`S_freq`)**:
   - $N = 2$ findings, $O = 3 + 4 = 7$ occurrences
   - $S_{\text{freq}} = \min((2 \times 4.5) + (7 - 2) \times 1.0, 20.0) = \min(9.0 + 5.0, 20.0) = \mathbf{14.00}$
4. **Abnormal Duration (`S_dur`)**:
   - $D_{\text{min}} = 8.0 + 6.0 = 14.0\text{ min}$
   - $S_{\text{dur}} = \min\left(\frac{14.0}{30.0} \times 15.0, 15.0\right) = \mathbf{7.00}$
5. **Operating State (`S_state`)**:
   - `operating_status = "running"` $\implies \mathbf{0.00}$

### Step 6: Final Score, Risk Category & Maintenance Recommendation
- **Final Score**: $30.00 + 25.00 + 14.00 + 7.00 + 0.00 = \mathbf{76.00 / 100}$
- **Risk Category**: `55.0 <= 76.00 < 80.0` $\implies$ **`high`**
- **Failure Category**: `hydraulic_system_failure` (because `hydraulic_thermal_degradation` has top precedence in `_infer_failure_category`)
- **Maintenance Recommendation**: `"Inspect hydraulic fluid reservoir level, pump pressure regulation valve, seals, and cooling circuit."` (`priority = "high"`, `suggested_inspection_urgency = "within_current_shift"`).

---

## 7. Monitoring Agent vs. Predictive Intelligence Agent

| Dimension | Monitoring Agent (`monitoring_agent.py`) | Predictive Intelligence Agent (`predictive_agent.py`) |
|---|---|---|
| **Primary Role** | Real-time single-snapshot threshold watchdog | Time-window trend, pattern & composite risk scorer |
| **How it detects issues** | Compares each incoming sensor reading against `normal_min/max`, `warning`, and `critical` limits; checks `offline`/`breakdown` | Computes OLS slopes, `std_dev`, min/max/avg over `60m` (and `24h` findings) to detect 7 temporal/compound patterns |
| **Deduplication** | Keeps one active `MonitoringFinding` per `(machine_id, sensor_name, anomaly_type)` and increments `occurrence_count`; resolves when normal | Uses `input_fingerprint` (SHA-256) and `material_score_delta >= 3.0` to avoid duplicate `PredictiveAssessment` records |
| **Dependency on each other** | Independent of Predictive Agent | Subscribes to Monitoring `AgentMessage` events (`anomaly_detected` / `anomaly_escalated`) **and** can evaluate any machine on demand via `GET /api/agents/predictive/machines/{id}/risk` **even without active Monitoring findings** |
| **Missing / insufficient historical data** | Not needed — evaluates single snapshot immediately | Handled gracefully (`analyze_machine` & `compute_sensor_indicators`): if `< 3` samples, sets `data_sufficiency = "insufficient"`, `recent_trend = "insufficient_data"`, `slope = 0.0`, and scores primarily from `latest_readings`, findings, and `operating_status`. |

---

## 8. Known Engineering Limitations

1. **Deterministic Rules, Not Machine Learning**: The model uses fixed hand-tuned weights (`30 / 25 / 20 / 15 / 10`) and rule thresholds (`predictive_config.py`). It has **not** been trained or validated on real industrial run-to-failure datasets (such as NASA C-MAPSS or PHM data).
2. **Not a Statistical Failure Probability**: A score of `76.00` does **not** mean "76% chance of failure within X hours." It is a bounded `0–100` heuristic severity index.
3. **Uniform Weights Across Machine Types**: All five machines (`CNC`, `Hydraulic Press`, `Robotic Arm`, `Conveyor`, `Assembly`) share identical `PredictiveRiskWeightsConfig` and `PatternThresholdsConfig` values. Machine differences come only from each machine's `sensor_config` limits and sensor set.
4. **False Positive Risks**:
   - In `analyze_machine()`, `MonitoringFinding` rows are fetched over the **24-hour (`long_window_minutes = 1440`)** window regardless of whether they are already `resolved`! Resolved findings still contribute to `anomaly_frequency` ($S_{\text{freq}}$) and `abnormal_duration` ($S_{\text{dur}}$) for up to 24 hours, keeping a recovered machine's score elevated.
   - `abnormal_duration` sums individual finding durations linearly without merging overlapping intervals (two simultaneous faults running for 15 minutes yield $15 + 15 = 30$ minutes, hitting the `15.0`-pt cap twice as fast).
5. **False Negative / Coverage Gaps**:
   - `rpm` on `M-101` has **no** dedicated pattern rule in `detect_failure_patterns`, so rising/erratic RPM alone will not contribute pattern points to $S_{\text{trend}}$.
   - Because `FactoryMachine.operating_status` in `engine.py` stays `"running"` during threshold faults (while `health_status` changes to `"warning"`/`"critical"`), the `"warning"` (`5.0` pts) and `"critical"` (`8.5` pts) branches of `S_state` in `calculate_predictive_risk()` rarely trigger unless a caller passes `"warning"`/`"critical"` directly or triggers `"breakdown"`/`"offline"`.
   - `std_dev >= 1.5` in `conveyor_speed` instability uses an absolute threshold tuned for `m/min`, which would require tuning for units at other scales.
