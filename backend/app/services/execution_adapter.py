"""Safe simulated Execution Adapter for FactoryMind AI Phase 6.

SAFETY GUARANTEE:
This adapter operates strictly in 'simulation' mode by default. It NEVER
connects to physical industrial equipment, NEVER sends PLC/OPC-UA/Modbus
commands, and NEVER mutates real or simulated machine operational hardware.
All actions produce auditable simulated execution payloads only.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, Optional
from uuid import uuid4

from app.core.exceptions import DomainValidationError

logger = logging.getLogger(__name__)

SUPPORTED_SIMULATED_ACTIONS = frozenset(
    {
        "create_maintenance_ticket",
        "notify_maintenance_team",
        "request_machine_inspection",
        "schedule_preventive_maintenance",
        "simulate_machine_shutdown",
        "simulate_machine_isolation",
    }
)


@dataclass(frozen=True)
class AdapterExecutionResult:
    """Structured result returned by SimulatedExecutionAdapter."""

    action_name: str
    execution_mode: str
    success: bool
    result: Optional[Dict[str, Any]]
    error_details: Optional[str] = None


class TransientExecutionError(RuntimeError):
    """Raised when a simulated action encounters a transient retryable fault."""


class SimulatedExecutionAdapter:
    """Safe, configurable execution adapter defaulting strictly to simulation mode."""

    def __init__(
        self,
        execution_mode: str = "simulation",
        timeout_seconds: float = 10.0,
        custom_handler: Optional[
            Callable[[str, str, Dict[str, Any]], Awaitable[Dict[str, Any]]]
        ] = None,
    ) -> None:
        if execution_mode != "simulation":
            raise DomainValidationError(
                "UNSUPPORTED_EXECUTION_MODE",
                f"Execution mode '{execution_mode}' is blocked; only 'simulation' mode is permitted.",
                {"requested_mode": execution_mode, "allowed_modes": ["simulation"]},
            )
        self._execution_mode = execution_mode
        self._timeout_seconds = timeout_seconds
        self._custom_handler = custom_handler

    @property
    def execution_mode(self) -> str:
        return self._execution_mode

    @property
    def timeout_seconds(self) -> float:
        return self._timeout_seconds

    async def execute_action(
        self,
        action_name: str,
        machine_id: str,
        parameters: Dict[str, Any],
    ) -> AdapterExecutionResult:
        """Execute one supported action safely inside simulation mode with timeout enforcement."""
        if action_name not in SUPPORTED_SIMULATED_ACTIONS:
            return AdapterExecutionResult(
                action_name=action_name,
                execution_mode=self._execution_mode,
                success=False,
                result=None,
                error_details=f"Unsupported action '{action_name}'.",
            )

        try:
            payload = await asyncio.wait_for(
                self._dispatch_simulated(action_name, machine_id, parameters),
                timeout=self._timeout_seconds,
            )
            return AdapterExecutionResult(
                action_name=action_name,
                execution_mode=self._execution_mode,
                success=True,
                result=payload,
            )
        except asyncio.TimeoutError:
            err = f"Simulated action '{action_name}' timed out after {self._timeout_seconds}s."
            logger.error(err)
            return AdapterExecutionResult(
                action_name=action_name,
                execution_mode=self._execution_mode,
                success=False,
                result=None,
                error_details=err,
            )
        except TransientExecutionError:
            raise
        except Exception as exc:
            err = f"Execution adapter error for '{action_name}': {exc}"
            logger.exception(err)
            return AdapterExecutionResult(
                action_name=action_name,
                execution_mode=self._execution_mode,
                success=False,
                result=None,
                error_details=err,
            )

    async def _dispatch_simulated(
        self,
        action_name: str,
        machine_id: str,
        parameters: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Run purely simulated action handlers without touching physical equipment."""
        if self._custom_handler is not None:
            return await self._custom_handler(action_name, machine_id, parameters)

        now_iso = datetime.now(timezone.utc).isoformat()
        short_ref = str(uuid4()).split("-")[0].upper()

        if action_name == "create_maintenance_ticket":
            return {
                "simulated": True,
                "ticket_id": f"SIM-TKT-{short_ref}",
                "machine_id": machine_id,
                "priority": parameters.get("priority", "high"),
                "summary": parameters.get("summary", "Simulated maintenance ticket"),
                "created_at": now_iso,
            }
        if action_name == "notify_maintenance_team":
            return {
                "simulated": True,
                "notification_id": f"SIM-NOTIF-{short_ref}",
                "machine_id": machine_id,
                "channel": "simulated_dispatch_board",
                "message": parameters.get("message", f"Attention required on {machine_id}"),
                "sent_at": now_iso,
            }
        if action_name == "request_machine_inspection":
            return {
                "simulated": True,
                "inspection_id": f"SIM-INSP-{short_ref}",
                "machine_id": machine_id,
                "inspection_scope": parameters.get("scope", "mechanical_and_thermal"),
                "requested_at": now_iso,
            }
        if action_name == "schedule_preventive_maintenance":
            return {
                "simulated": True,
                "schedule_id": f"SIM-PM-{short_ref}",
                "machine_id": machine_id,
                "window": parameters.get("window", "next_available_maintenance_slot"),
                "scheduled_at": now_iso,
            }
        if action_name == "simulate_machine_shutdown":
            return {
                "simulated": True,
                "physical_command_sent": False,
                "simulation_action_id": f"SIM-STOP-{short_ref}",
                "machine_id": machine_id,
                "note": (
                    f"Simulated controlled shutdown recorded for {machine_id}; "
                    f"no real equipment command was transmitted."
                ),
                "recorded_at": now_iso,
            }
        if action_name == "simulate_machine_isolation":
            return {
                "simulated": True,
                "physical_command_sent": False,
                "simulation_action_id": f"SIM-ISO-{short_ref}",
                "machine_id": machine_id,
                "note": (
                    f"Simulated equipment isolation recorded for {machine_id}; "
                    f"no real equipment command was transmitted."
                ),
                "recorded_at": now_iso,
            }

        raise ValueError(f"Unhandled action: {action_name}")
