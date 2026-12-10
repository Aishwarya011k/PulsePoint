"""In-process optional prober for lightweight Render deployments."""

import asyncio
import logging
import time
from datetime import UTC, datetime

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import desc

from app.cache import cache_delete_pattern, rolling_window_push
from app.config import settings
from app.database import SessionLocal
from app.models import Check, Incident, IncidentStatus, Target
from app.websocket_manager import manager

logger = logging.getLogger(__name__)


def select_due_targets(session, now: datetime | None = None) -> list[Target]:
    """Return targets whose most recent check is older than their interval."""
    now = now or datetime.now(UTC)
    due: list[Target] = []
    targets = session.query(Target).all()
    for target in targets:
        last_check = (
            session.query(Check)
            .filter(Check.target_id == target.id)
            .order_by(desc(Check.checked_at))
            .first()
        )
        if last_check is None:
            due.append(target)
            continue
        checked_at = last_check.checked_at
        if checked_at.tzinfo is None:
            checked_at = checked_at.replace(tzinfo=UTC)
        if (now - checked_at).total_seconds() >= target.check_interval_seconds:
            due.append(target)
    return due


def transition_incident(
    session,
    target_id: int,
    previous_success: bool,
    new_success: bool,
    now: datetime | None = None,
) -> dict:
    """Apply success/failure incident transitions exactly once."""
    now = now or datetime.now(UTC)
    opened = False
    resolved = False
    open_incident = (
        session.query(Incident)
        .filter(Incident.target_id == target_id, Incident.status == IncidentStatus.OPEN)
        .first()
    )
    if previous_success and not new_success:
        if open_incident is None:
            session.add(
                Incident(
                    target_id=target_id,
                    status=IncidentStatus.OPEN,
                    started_at=now,
                )
            )
            opened = True
    elif not previous_success and new_success and open_incident is not None:
        open_incident.status = IncidentStatus.RESOLVED
        open_incident.resolved_at = now
        resolved = True
    return {"incident_opened": opened, "incident_resolved": resolved}


async def perform_check(url: str, timeout: float, semaphore: asyncio.Semaphore) -> dict:
    """Probe one target without allowing one bad target to stop a cycle."""
    async with semaphore:
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                response = await client.get(url)
            return {
                "status_code": response.status_code,
                "response_time_ms": (time.perf_counter() - started) * 1000,
                "success": 200 <= response.status_code < 300,
            }
        except httpx.TimeoutException:
            return {
                "status_code": 0,
                "response_time_ms": timeout * 1000,
                "success": False,
            }
        except httpx.HTTPError as exc:
            logger.warning("Embedded prober request failed: %s", exc)
            return {
                "status_code": 0,
                "response_time_ms": (time.perf_counter() - started) * 1000,
                "success": False,
            }


def persist_check(target_id: int, target_name: str, result: dict) -> dict:
    """Persist a check and incident transition in a short-lived database session."""
    session = SessionLocal()
    try:
        previous_check = (
            session.query(Check)
            .filter(Check.target_id == target_id)
            .order_by(desc(Check.checked_at))
            .first()
        )
        previous_success = previous_check.success if previous_check else True
        checked_at = datetime.now(UTC)
        session.add(
            Check(
                target_id=target_id,
                status_code=result["status_code"],
                response_time_ms=result["response_time_ms"],
                success=result["success"],
                checked_at=checked_at,
            )
        )
        transition = transition_incident(
            session,
            target_id,
            previous_success,
            result["success"],
            checked_at,
        )
        session.commit()

        event = {
            "target_id": target_id,
            "status_code": result["status_code"],
            "response_time_ms": result["response_time_ms"],
            "success": result["success"],
            "checked_at": checked_at.isoformat(),
        }
        rolling_window_push(
            f"target:{target_id}:recent_checks",
            {
                "status_code": event["status_code"],
                "response_time_ms": event["response_time_ms"],
                "success": event["success"],
                "checked_at": event["checked_at"],
            },
        )
        cache_delete_pattern(f"target:{target_id}:user:*")
        cache_delete_pattern("targets:user:*")
        if transition["incident_opened"]:
            logger.warning("Target %s (%s) went DOWN", target_id, target_name)
        if transition["incident_resolved"]:
            logger.info("Target %s (%s) came BACK UP", target_id, target_name)
        return event
    except Exception:
        session.rollback()
        logger.exception("Failed to persist embedded check for target %s", target_id)
        return {}
    finally:
        session.close()


async def run_check_cycle() -> None:
    """Run one bounded embedded prober cycle."""
    session = SessionLocal()
    try:
        due_targets = select_due_targets(session)
    finally:
        session.close()

    logger.info("Embedded prober cycle target count: %d", len(due_targets))
    semaphore = asyncio.Semaphore(settings.embedded_prober_concurrency)
    results = await asyncio.gather(
        *(perform_check(target.url, settings.embedded_prober_timeout_seconds, semaphore) for target in due_targets)
    )

    for target, result in zip(due_targets, results):
        event = await asyncio.to_thread(persist_check, target.id, target.name, result)
        if event:
            await manager.broadcast({
                "type": "check_completed",
                "payload": event,
            })


def start_embedded_prober() -> AsyncIOScheduler:
    """Create and start the embedded scheduler."""
    scheduler = AsyncIOScheduler(timezone=UTC)
    scheduler.add_job(
        run_check_cycle,
        "interval",
        seconds=settings.embedded_prober_interval_seconds,
        id="embedded_health_check_cycle",
        max_instances=1,
        misfire_grace_time=60,
        coalesce=True,
    )
    scheduler.start()
    logger.info(
        "Embedded prober scheduler started with interval=%ss concurrency=%d timeout=%ss",
        settings.embedded_prober_interval_seconds,
        settings.embedded_prober_concurrency,
        settings.embedded_prober_timeout_seconds,
    )
    return scheduler
