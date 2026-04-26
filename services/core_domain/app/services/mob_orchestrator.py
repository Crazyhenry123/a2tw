"""MOB Orchestration Engine — execute multi-agent topologies.

Supports 4 topology types:
  - serial_pipeline: agents execute in order, output N → input N+1
  - parallel: all agents execute concurrently, results aggregated
  - supervisor_executor: supervisor decomposes, delegates, reviews
  - custom: DAG from topology_config JSONB
"""

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class MOBOrchestrator:
    """Entry point for MOB execution."""

    def __init__(self, session: AsyncSession):
        self._session = session

    async def execute(self, mob_id: str, user_id: str, task_input: dict) -> dict:
        """Execute a MOB with the given task input. Returns execution result."""
        # 1. Load MOB config
        mob = await self._load_mob(mob_id)
        if not mob:
            raise ValueError(f"MOB {mob_id} not found")

        # 2. Load members (ordered)
        members = await self._load_members(mob_id)
        if not members:
            raise ValueError(f"MOB {mob_id} has no members")

        # 3. Load harness config
        harness = await self._load_harness(mob_id)

        # 4. Create execution record
        execution_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        await self._session.execute(text(
            "INSERT INTO mobs.mob_executions"
            " (id, mob_id, user_id, task_input, status, total_steps, started_at)"
            " VALUES (:id, :mid, :uid, CAST(:input AS jsonb), 'running', :total, :now)"
        ), {
            "id": execution_id, "mid": mob_id, "uid": user_id,
            "input": json.dumps(task_input), "total": len(members), "now": now,
        })
        await self._session.commit()

        # 5. Dispatch to topology executor
        topology = mob.get("topology_type", "serial_pipeline")
        try:
            if topology == "serial_pipeline":
                result = await self._execute_serial(execution_id, mob, members, harness, task_input)
            elif topology == "parallel":
                result = await self._execute_parallel(execution_id, mob, members, harness, task_input)
            elif topology == "supervisor_executor":
                result = await self._execute_supervisor(execution_id, mob, members, harness, task_input)
            else:
                result = await self._execute_serial(execution_id, mob, members, harness, task_input)

            # Mark completed
            await self._update_execution(execution_id, "completed", result=result)
            return {
                "execution_id": execution_id,
                "mob_id": mob_id,
                "status": "completed",
                "result": result,
            }
        except Exception as e:
            logger.error("MOB execution %s failed: %s", execution_id, e)
            await self._update_execution(execution_id, "failed", error=str(e))
            return {
                "execution_id": execution_id,
                "mob_id": mob_id,
                "status": "failed",
                "error": str(e),
            }

    async def list_executions(self, mob_id: str, offset: int = 0, limit: int = 50) -> tuple[list[dict], int]:
        """List executions for a MOB, ordered by most recent first."""
        count_result = await self._session.execute(text(
            "SELECT COUNT(*) FROM mobs.mob_executions WHERE mob_id = :mid"
        ), {"mid": mob_id})
        total = count_result.scalar() or 0

        result = await self._session.execute(text(
            "SELECT * FROM mobs.mob_executions WHERE mob_id = :mid"
            " ORDER BY started_at DESC NULLS LAST"
            " OFFSET :off LIMIT :lim"
        ), {"mid": mob_id, "off": offset, "lim": limit})

        items = []
        for row in result.mappings():
            items.append({
                "id": str(row["id"]),
                "mob_id": str(row["mob_id"]),
                "status": row["status"],
                "task_input": row["task_input"],
                "result": row["result"],
                "error": row.get("error"),
                "steps_completed": row["steps_completed"],
                "total_steps": row["total_steps"],
                "started_at": row["started_at"].isoformat() if row["started_at"] else None,
                "completed_at": row["completed_at"].isoformat() if row.get("completed_at") else None,
            })
        return items, total

    async def get_execution(self, execution_id: str) -> dict | None:
        """Get execution status with steps."""
        result = await self._session.execute(text(
            "SELECT * FROM mobs.mob_executions WHERE id = :id"
        ), {"id": execution_id})
        row = result.mappings().first()
        if not row:
            return None

        steps_result = await self._session.execute(text(
            "SELECT * FROM mobs.mob_execution_steps WHERE execution_id = :eid ORDER BY step_number"
        ), {"eid": execution_id})
        steps = [self._step_to_dict(s) for s in steps_result.mappings()]

        return {
            "id": str(row["id"]),
            "mob_id": str(row["mob_id"]),
            "status": row["status"],
            "task_input": row["task_input"],
            "result": row["result"],
            "error": row.get("error"),
            "steps_completed": row["steps_completed"],
            "total_steps": row["total_steps"],
            "steps": steps,
            "started_at": row["started_at"].isoformat() if row["started_at"] else None,
            "completed_at": row["completed_at"].isoformat() if row.get("completed_at") else None,
        }

    async def cancel_execution(self, execution_id: str) -> bool:
        """Cancel a running execution."""
        result = await self._session.execute(text(
            "UPDATE mobs.mob_executions SET status = 'cancelled', completed_at = :now"
            " WHERE id = :id AND status = 'running'"
        ), {"id": execution_id, "now": datetime.now(timezone.utc)})
        await self._session.commit()
        return result.rowcount > 0

    # ── Topology Executors ─────────────────────────────────────────────

    async def _execute_serial(self, execution_id, mob, members, harness, task_input) -> dict:
        """Serial pipeline: run agents in order, pipe output to next input."""
        current_input = task_input
        consecutive_errors = 0
        max_errors = harness.get("max_consecutive_errors", 5) if harness else 5
        results = []

        for step_num, member in enumerate(members, 1):
            agent = member
            step_id = str(uuid.uuid4())
            start_time = time.monotonic()

            # Record step start
            await self._create_step(
                step_id, execution_id, agent["agent_id"],
                agent.get("name", ""), step_num, agent.get("role_in_mob"),
                current_input,
            )

            try:
                # Simulate agent execution (in real system, this calls the agent runtime)
                output = await self._invoke_agent(agent, current_input)
                latency = int((time.monotonic() - start_time) * 1000)

                await self._complete_step(step_id, output, latency)
                await self._update_execution_progress(execution_id, step_num)

                results.append({
                    "agent_id": agent["agent_id"],
                    "agent_name": agent.get("name", ""),
                    "step": step_num,
                    "output": output,
                })

                # Pipe output to next agent's input
                current_input = {"previous_output": output, "original_task": task_input}
                consecutive_errors = 0

            except Exception as e:
                latency = int((time.monotonic() - start_time) * 1000)
                consecutive_errors += 1
                await self._fail_step(step_id, str(e), latency)

                # Check retry strategy
                if consecutive_errors >= max_errors:
                    raise RuntimeError(
                        f"Max consecutive errors ({max_errors}) reached at step {step_num}: {e}"
                    )

                # Apply retry from harness
                retry_strategy = harness.get("retry_strategy", {}) if harness else {}
                max_retries = retry_strategy.get("max_retries", 1)

                retried = False
                for retry in range(max_retries):
                    try:
                        output = await self._invoke_agent(agent, current_input)
                        await self._complete_step(step_id, output, latency)
                        await self._update_execution_progress(execution_id, step_num)
                        results.append({
                            "agent_id": agent["agent_id"],
                            "agent_name": agent.get("name", ""),
                            "step": step_num,
                            "output": output,
                            "retried": retry + 1,
                        })
                        current_input = {"previous_output": output, "original_task": task_input}
                        consecutive_errors = 0
                        retried = True
                        break
                    except Exception:
                        continue

                if not retried:
                    # Skip this agent and continue with error marker
                    results.append({
                        "agent_id": agent["agent_id"],
                        "agent_name": agent.get("name", ""),
                        "step": step_num,
                        "error": str(e),
                    })

        return {"topology": "serial_pipeline", "steps": results, "final_output": results[-1] if results else None}

    async def _execute_parallel(self, execution_id, mob, members, harness, task_input) -> dict:
        """Parallel: run all agents concurrently, aggregate results."""
        deadlock_timeout = (harness.get("deadlock_timeout_ms", 60000) / 1000.0) if harness else 60.0

        async def run_agent(step_num, member):
            step_id = str(uuid.uuid4())
            start_time = time.monotonic()
            await self._create_step(
                step_id, execution_id, member["agent_id"],
                member.get("name", ""), step_num, member.get("role_in_mob"),
                task_input,
            )
            try:
                output = await self._invoke_agent(member, task_input)
                latency = int((time.monotonic() - start_time) * 1000)
                await self._complete_step(step_id, output, latency)
                await self._update_execution_progress(execution_id, step_num)
                return {"agent_id": member["agent_id"], "step": step_num, "output": output}
            except Exception as e:
                latency = int((time.monotonic() - start_time) * 1000)
                await self._fail_step(step_id, str(e), latency)
                return {"agent_id": member["agent_id"], "step": step_num, "error": str(e)}

        tasks = [run_agent(i + 1, m) for i, m in enumerate(members)]
        try:
            results = await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=deadlock_timeout)
        except asyncio.TimeoutError:
            raise RuntimeError(f"Parallel execution timed out after {deadlock_timeout}s")

        # Handle results that are exceptions
        processed = []
        for r in results:
            if isinstance(r, Exception):
                processed.append({"error": str(r)})
            else:
                processed.append(r)

        return {"topology": "parallel", "results": processed}

    async def _execute_supervisor(self, execution_id, mob, members, harness, task_input) -> dict:
        """Supervisor-executor: supervisor delegates, executors work, supervisor reviews."""
        # Find supervisor (role_in_mob = 'supervisor') and executors
        supervisor = None
        executors = []
        for m in members:
            if m.get("role_in_mob") == "supervisor":
                supervisor = m
            else:
                executors.append(m)

        if not supervisor:
            # Fallback: first member is supervisor
            supervisor = members[0]
            executors = members[1:]

        if not executors:
            raise ValueError("Supervisor topology requires at least one executor")

        # Step 1: Supervisor decomposes the task
        step_id = str(uuid.uuid4())
        start_time = time.monotonic()
        await self._create_step(
            step_id, execution_id, supervisor["agent_id"],
            supervisor.get("name", ""), 1, "supervisor",
            {"phase": "decompose", **task_input},
        )

        decomposition = await self._invoke_agent(supervisor, {
            "role": "supervisor",
            "instruction": "Decompose this task into subtasks for your team.",
            "task": task_input,
            "team_members": [{"id": e["agent_id"], "name": e.get("name", ""), "role": e.get("role_in_mob", "executor")} for e in executors],
        })
        latency = int((time.monotonic() - start_time) * 1000)
        await self._complete_step(step_id, decomposition, latency)
        await self._update_execution_progress(execution_id, 1)

        # Step 2: Executors work on subtasks (parallel)
        executor_results = []
        for i, executor in enumerate(executors):
            step_id = str(uuid.uuid4())
            start_time = time.monotonic()
            await self._create_step(
                step_id, execution_id, executor["agent_id"],
                executor.get("name", ""), i + 2, executor.get("role_in_mob", "executor"),
                {"phase": "execute", "supervisor_plan": decomposition, "original_task": task_input},
            )
            try:
                output = await self._invoke_agent(executor, {
                    "role": "executor",
                    "task": task_input,
                    "supervisor_plan": decomposition,
                })
                latency = int((time.monotonic() - start_time) * 1000)
                await self._complete_step(step_id, output, latency)
                executor_results.append({"agent_id": executor["agent_id"], "output": output})
            except Exception as e:
                latency = int((time.monotonic() - start_time) * 1000)
                await self._fail_step(step_id, str(e), latency)
                executor_results.append({"agent_id": executor["agent_id"], "error": str(e)})
            await self._update_execution_progress(execution_id, i + 2)

        # Step 3: Supervisor reviews
        review_step_num = len(executors) + 2
        step_id = str(uuid.uuid4())
        start_time = time.monotonic()
        await self._create_step(
            step_id, execution_id, supervisor["agent_id"],
            supervisor.get("name", ""), review_step_num, "supervisor",
            {"phase": "review", "executor_results": executor_results},
        )

        final_review = await self._invoke_agent(supervisor, {
            "role": "supervisor",
            "instruction": "Review the results from your team and produce the final output.",
            "original_task": task_input,
            "executor_results": executor_results,
        })
        latency = int((time.monotonic() - start_time) * 1000)
        await self._complete_step(step_id, final_review, latency)
        await self._update_execution_progress(execution_id, review_step_num)

        return {
            "topology": "supervisor_executor",
            "decomposition": decomposition,
            "executor_results": executor_results,
            "final_review": final_review,
        }

    # ── Agent Invocation ───────────────────────────────────────────────

    async def _invoke_agent(self, agent: dict, task_input: dict) -> dict:
        """Invoke a single agent with task input.

        For Phase 1: returns a structured response simulating agent execution.
        In production: this will call the system_generator service or AgentCore runtime.
        """
        # Phase 1: structured placeholder that captures the request
        return {
            "agent_id": agent["agent_id"],
            "agent_name": agent.get("name", ""),
            "model_id": agent.get("model_id", ""),
            "status": "completed",
            "response": f"Agent {agent.get('name', agent['agent_id'])} processed the task.",
            "input_summary": str(task_input)[:200],
        }

    # ── Data Loading ───────────────────────────────────────────────────

    async def _load_mob(self, mob_id: str) -> dict | None:
        result = await self._session.execute(text(
            "SELECT id, name, topology_type, topology_config, status"
            " FROM mobs.mobs WHERE id = :mid"
        ), {"mid": mob_id})
        row = result.mappings().first()
        if not row:
            return None
        return {
            "id": str(row["id"]), "name": row["name"],
            "topology_type": row["topology_type"],
            "topology_config": row["topology_config"],
            "status": row["status"],
        }

    async def _load_members(self, mob_id: str) -> list[dict]:
        result = await self._session.execute(text(
            "SELECT mm.agent_id, mm.role_in_mob, mm.execution_order,"
            "       a.name, a.model_id, a.system_prompt"
            " FROM mobs.mob_members mm"
            " JOIN agents.agents a ON a.id = mm.agent_id"
            " WHERE mm.mob_id = :mid"
            " ORDER BY mm.execution_order NULLS LAST, a.name"
        ), {"mid": mob_id})
        return [
            {
                "agent_id": str(r["agent_id"]),
                "role_in_mob": r.get("role_in_mob"),
                "execution_order": r.get("execution_order"),
                "name": r.get("name", ""),
                "model_id": r.get("model_id", ""),
                "system_prompt": r.get("system_prompt", ""),
            }
            for r in result.mappings()
        ]

    async def _load_harness(self, mob_id: str) -> dict | None:
        result = await self._session.execute(text(
            "SELECT output_validation_rules, retry_strategy, human_review_trigger,"
            "       max_consecutive_errors, escalation_strategy, communication_format,"
            "       deadlock_timeout_ms"
            " FROM mobs.mob_harnesses WHERE mob_id = :mid"
        ), {"mid": mob_id})
        row = result.mappings().first()
        if not row:
            return None
        return dict(row)

    # ── Step Persistence ───────────────────────────────────────────────

    async def _create_step(self, step_id, execution_id, agent_id, agent_name, step_number, role, input_data):
        await self._session.execute(text(
            "INSERT INTO mobs.mob_execution_steps"
            " (id, execution_id, agent_id, agent_name, step_number, role_in_mob, input, status, started_at)"
            " VALUES (:id, :eid, :aid, :name, :step, :role, CAST(:input AS jsonb), 'running', :now)"
        ), {
            "id": step_id, "eid": execution_id, "aid": agent_id,
            "name": agent_name, "step": step_number, "role": role,
            "input": json.dumps(input_data) if input_data else "{}",
            "now": datetime.now(timezone.utc),
        })
        await self._session.commit()

    async def _complete_step(self, step_id, output, latency_ms):
        await self._session.execute(text(
            "UPDATE mobs.mob_execution_steps"
            " SET status = 'completed', output = CAST(:output AS jsonb),"
            "     latency_ms = :lat, completed_at = :now"
            " WHERE id = :id"
        ), {
            "id": step_id, "output": json.dumps(output) if output else "{}",
            "lat": latency_ms, "now": datetime.now(timezone.utc),
        })
        await self._session.commit()

    async def _fail_step(self, step_id, error, latency_ms):
        await self._session.execute(text(
            "UPDATE mobs.mob_execution_steps"
            " SET status = 'failed', error = :err, latency_ms = :lat, completed_at = :now"
            " WHERE id = :id"
        ), {"id": step_id, "err": error, "lat": latency_ms, "now": datetime.now(timezone.utc)})
        await self._session.commit()

    async def _update_execution(self, execution_id, status, result=None, error=None):
        params: dict[str, Any] = {
            "id": execution_id, "status": status, "now": datetime.now(timezone.utc),
        }
        set_parts = ["status = :status", "completed_at = :now"]
        if result is not None:
            params["result"] = json.dumps(result)
            set_parts.append("result = CAST(:result AS jsonb)")
        if error is not None:
            params["error"] = error
            set_parts.append("error = :error")

        await self._session.execute(text(
            f"UPDATE mobs.mob_executions SET {', '.join(set_parts)} WHERE id = :id"
        ), params)
        await self._session.commit()

    async def _update_execution_progress(self, execution_id, steps_completed):
        await self._session.execute(text(
            "UPDATE mobs.mob_executions SET steps_completed = :steps WHERE id = :id"
        ), {"id": execution_id, "steps": steps_completed})
        await self._session.commit()

    def _step_to_dict(self, row) -> dict:
        return {
            "id": str(row["id"]),
            "agent_id": str(row["agent_id"]),
            "agent_name": row.get("agent_name", ""),
            "step_number": row["step_number"],
            "role_in_mob": row.get("role_in_mob"),
            "status": row["status"],
            "input": row.get("input"),
            "output": row.get("output"),
            "error": row.get("error"),
            "tokens_used": row.get("tokens_used"),
            "latency_ms": row.get("latency_ms"),
            "started_at": row["started_at"].isoformat() if row.get("started_at") else None,
            "completed_at": row["completed_at"].isoformat() if row.get("completed_at") else None,
        }
