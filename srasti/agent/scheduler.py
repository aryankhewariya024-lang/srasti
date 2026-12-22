"""Autonomous background scheduler and system/application monitor."""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from srasti.automation.windows import WindowsController
from srasti.memory.store import MemoryStore


class AutonomousScheduler:
    """Runs scheduled jobs and passive system monitoring in a background thread."""

    def __init__(
        self,
        memory: MemoryStore,
        windows: WindowsController,
        on_notify: Callable[[str, str, str], None] | None = None,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.memory = memory
        self.windows = windows
        self.on_notify = on_notify
        self.on_event = on_event
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._low_battery_alerted = False
        self._high_cpu_streak = 0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="SRASTI-Scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    def _notify(self, title: str, message: str, severity: str = "info") -> None:
        notif = self.memory.add_notification(title=title, message=message, source="autonomous", severity=severity)
        if self.on_notify:
            self.on_notify(title, message, severity)
        if self.on_event:
            self.on_event("notification", notif)

    def _loop(self) -> None:
        tick = 0
        while not self._stop_event.is_set():
            try:
                self._check_due_jobs()
                if tick % 6 == 0:  # Every ~30 seconds
                    self._check_system_health()
            except Exception:
                pass
            tick += 1
            self._stop_event.wait(5.0)

    def _check_due_jobs(self) -> None:
        now = datetime.now(timezone.utc)
        for job in self.memory.list_scheduled_jobs():
            if not job.get("enabled"):
                continue
            try:
                due_at = datetime.fromisoformat(job["next_run_at"])
            except ValueError:
                continue
            if due_at <= now:
                self.run_job_now(job["id"])

    def run_job_now(self, job_id: str) -> dict[str, Any]:
        job = self.memory.get_scheduled_job(job_id)
        if not job:
            return {"ok": False, "error": "Job not found"}

        task = self.memory.create_task(title=f"[Autonomous] {job['name']}", description=job["action_type"])
        if self.on_event:
            self.on_event("task_update", task)

        action_type = job["action_type"]
        payload = job.get("action_payload") or {}
        result_msg = ""

        try:
            if action_type == "alarm":
                msg = payload.get("message") or job["name"]
                self._play_alarm_chime()
                self._notify("SRASTI Alarm", msg, "alarm")
                result_msg = f"Alarm rang: {msg}"

            elif action_type == "reminder":
                msg = payload.get("message") or job["name"]
                self._notify("SRASTI Reminder", msg, "info")
                result_msg = f"Delivered reminder: {msg}"

            elif action_type == "organize_downloads":
                res = self.windows.organize_downloads("downloads", dry_run=False)
                result_msg = f"Organized {res.get('moved_count', 0)} file(s) in Downloads."
                if res.get("moved_count", 0) > 0:
                    self._notify("Downloads Organized", result_msg, "info")

            elif action_type == "unfinished_tasks":
                open_tasks = [t for t in self.memory.list_tasks(limit=20) if t["status"] in {"running", "pending", "needs_config"}]
                result_msg = f"You have {len(open_tasks)} unfinished task(s)."
                if open_tasks:
                    self._notify("Unfinished Tasks", result_msg, "info")

            elif action_type == "morning_briefing":
                unread = [n for n in self.memory.list_notifications(limit=15) if not n["read"]]
                info = self.windows.get_system_info()
                result_msg = (
                    f"Morning Briefing: {len(unread)} unread notifications. "
                    f"System Disk {info['disk_percent']}%, RAM {info['memory_percent']}%."
                )
                self._notify("Morning Briefing", result_msg, "info")

            self.memory.update_task(
                task["id"],
                status="completed",
                steps=[{"step": f"Run {action_type}", "status": "done"}],
                result=result_msg,
            )
            self.memory.log_activity("autonomous", f"job:{action_type}", result_msg)

            # Compute next run
            now = datetime.now(timezone.utc)
            stype = job["schedule_type"]
            if stype in ("once_delay_minutes", "once_time"):
                self.memory.update_scheduled_job(
                    job["id"], enabled=False, last_run_at=now.isoformat(), last_status="completed"
                )
            elif stype == "interval_minutes":
                mins = max(1, int(job["schedule_expr"]))
                self.memory.update_scheduled_job(
                    job["id"],
                    next_run_at=(now + timedelta(minutes=mins)).isoformat(),
                    last_run_at=now.isoformat(),
                    last_status="completed",
                )
            else:
                self.memory.update_scheduled_job(
                    job["id"],
                    next_run_at=(now + timedelta(hours=24)).isoformat(),
                    last_run_at=now.isoformat(),
                    last_status="completed",
                )
            if self.on_event:
                self.on_event("task_update", self.memory.get_task(task["id"]) or {})
            return {"ok": True, "result": result_msg}

        except Exception as exc:
            self.memory.update_task(task["id"], status="failed", error=str(exc))
            self.memory.update_scheduled_job(
                job["id"], last_run_at=datetime.now(timezone.utc).isoformat(), last_status=f"error: {exc}"
            )
            return {"ok": False, "error": str(exc)}

    def _play_alarm_chime(self) -> None:
        if os.name != "nt":
            return

        def _beep_async() -> None:
            try:
                import winsound

                for _ in range(3):
                    winsound.Beep(880, 220)
                    time.sleep(0.08)
                    winsound.Beep(1175, 320)
                    time.sleep(0.2)
            except Exception:
                pass

        threading.Thread(target=_beep_async, daemon=True).start()

    def _check_system_health(self) -> None:
        info = self.windows.get_system_info()
        bat = info.get("battery_percent")
        plugged = info.get("power_plugged")
        if bat is not None and not plugged and bat <= 20:
            if not self._low_battery_alerted:
                self._low_battery_alerted = True
                self._notify("Low Battery Alert", f"Battery is at {bat}%. Please connect power.", "warning")
        else:
            self._low_battery_alerted = False

        if info.get("cpu_percent", 0) >= 92:
            self._high_cpu_streak += 1
            if self._high_cpu_streak == 3:
                self._notify("High CPU Usage", f"CPU usage has stayed above 92% ({info['cpu_percent']}%).", "warning")
        else:
            self._high_cpu_streak = 0
