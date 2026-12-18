"""SQLite-backed memory, task history, schedules, notifications, and audit log."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from srasti.config import DEFAULT_SETTINGS


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class MemoryStore:
    """Thread-safe SQLite storage for SRASTI's persistent state."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    key TEXT NOT NULL,
                    content TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'user',
                    pinned INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category);

                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    language TEXT DEFAULT 'hinglish',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, id);

                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    steps_json TEXT NOT NULL DEFAULT '[]',
                    result TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scheduled_jobs (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    schedule_type TEXT NOT NULL,
                    schedule_expr TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    action_payload_json TEXT NOT NULL DEFAULT '{}',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    next_run_at TEXT NOT NULL,
                    last_run_at TEXT,
                    last_status TEXT DEFAULT 'pending',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notifications (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'srasti',
                    severity TEXT NOT NULL DEFAULT 'info',
                    read INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS activity_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    action TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'ok',
                    sensitive INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS app_usage (
                    app_name TEXT PRIMARY KEY,
                    launch_count INTEGER NOT NULL DEFAULT 1,
                    last_used_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS integrations (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'disconnected',
                    permissions_json TEXT NOT NULL DEFAULT '{}',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL
                );
                """
            )
            self._conn.commit()
            self._ensure_default_conversation()

    def _ensure_default_conversation(self) -> None:
        row = self._conn.execute(
            "SELECT id FROM conversations WHERE id = 'default'"
        ).fetchone()
        if not row:
            now = _utc_now()
            self._conn.execute(
                "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                ("default", "Primary Session", now, now),
            )
            self._conn.commit()

    # ── Settings ─────────────────────────────────────────────────────────────
    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            result = dict(DEFAULT_SETTINGS)
            rows = self._conn.execute("SELECT key, value_json FROM settings").fetchall()
            for r in rows:
                try:
                    result[r["key"]] = json.loads(r["value_json"])
                except json.JSONDecodeError:
                    pass
            if result.get("llm_provider") == "gemini" and result.get("llm_model") in {
                "gemini-2.5-flash",
                "gemini-1.5-flash",
                "gemini-2.0-flash",
            }:
                result["llm_model"] = "gemini-3.5-flash-lite"
            return result

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            for key, val in updates.items():
                if key not in DEFAULT_SETTINGS:
                    continue
                self._conn.execute(
                    """
                    INSERT INTO settings (key, value_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at
                    """,
                    (key, json.dumps(val), now),
                )
            self._conn.commit()
            return self.get_settings()

    # ── Memories ─────────────────────────────────────────────────────────────
    def add_memory(
        self,
        category: str,
        key: str,
        content: str,
        source: str = "user",
        pinned: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            existing = self._conn.execute(
                "SELECT id FROM memories WHERE category = ? AND lower(key) = lower(?)",
                (category.strip(), key.strip()),
            ).fetchone()
            if existing:
                mem_id = existing["id"]
                self._conn.execute(
                    """
                    UPDATE memories
                    SET content = ?, source = ?, pinned = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (content.strip(), source, int(pinned), now, mem_id),
                )
            else:
                mem_id = str(uuid.uuid4())
                self._conn.execute(
                    """
                    INSERT INTO memories (id, category, key, content, source, pinned, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        mem_id,
                        category.strip(),
                        key.strip(),
                        content.strip(),
                        source,
                        int(pinned),
                        now,
                        now,
                    ),
                )
            self._conn.commit()
            return self.get_memory(mem_id)  # type: ignore[return-value]

    def get_memory(self, mem_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM memories WHERE id = ?", (mem_id,)).fetchone()
            return dict(row) if row else None

    def list_memories(
        self, category: str | None = None, query: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        with self._lock:
            sql = "SELECT * FROM memories WHERE 1=1"
            params: list[Any] = []
            if category and category != "all":
                sql += " AND category = ?"
                params.append(category)
            if query:
                sql += " AND (lower(key) LIKE ? OR lower(content) LIKE ?)"
                q = f"%{query.lower()}%"
                params.extend([q, q])
            sql += " ORDER BY pinned DESC, updated_at DESC LIMIT ?"
            params.append(limit)
            rows = self._conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def update_memory(
        self,
        mem_id: str,
        *,
        category: str | None = None,
        key: str | None = None,
        content: str | None = None,
        pinned: bool | None = None,
    ) -> dict[str, Any] | None:
        with self._lock:
            current = self.get_memory(mem_id)
            if not current:
                return None
            self._conn.execute(
                """
                UPDATE memories
                SET category = ?, key = ?, content = ?, pinned = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    category.strip() if category is not None else current["category"],
                    key.strip() if key is not None else current["key"],
                    content.strip() if content is not None else current["content"],
                    int(pinned) if pinned is not None else current["pinned"],
                    _utc_now(),
                    mem_id,
                ),
            )
            self._conn.commit()
            return self.get_memory(mem_id)

    def delete_memory(self, mem_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories WHERE id = ?", (mem_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def memory_stats(self) -> dict[str, Any]:
        with self._lock:
            total = self._conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            rows = self._conn.execute(
                "SELECT category, COUNT(*) AS count FROM memories GROUP BY category"
            ).fetchall()
            return {
                "total": total,
                "by_category": {r["category"]: r["count"] for r in rows},
            }

    def export_memories(self) -> dict[str, Any]:
        with self._lock:
            return {
                "exported_at": _utc_now(),
                "memories": self.list_memories(limit=5000),
                "frequent_apps": self.get_frequent_apps(limit=50),
            }

    # ── Conversations & Short-Term Context ───────────────────────────────────
    def add_message(
        self,
        role: str,
        content: str,
        conversation_id: str = "default",
        language: str = "hinglish",
    ) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            self._conn.execute(
                "INSERT OR IGNORE INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (conversation_id, conversation_id.title(), now, now),
            )
            cur = self._conn.execute(
                """
                INSERT INTO messages (conversation_id, role, content, language, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (conversation_id, role, content, language, now),
            )
            self._conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM messages WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            return dict(row)

    def get_recent_messages(
        self, conversation_id: str = "default", limit: int = 24
    ) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM (
                    SELECT * FROM messages WHERE conversation_id = ? ORDER BY id DESC LIMIT ?
                ) sub ORDER BY id ASC
                """,
                (conversation_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_conversation(self, conversation_id: str = "default") -> None:
        with self._lock:
            self._conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            self._conn.commit()

    # ── App Usage Tracking ───────────────────────────────────────────────────
    def record_app_usage(self, app_name: str) -> None:
        with self._lock:
            clean = app_name.strip().lower()
            if not clean:
                return
            self._conn.execute(
                """
                INSERT INTO app_usage (app_name, launch_count, last_used_at)
                VALUES (?, 1, ?)
                ON CONFLICT(app_name) DO UPDATE SET
                    launch_count = app_usage.launch_count + 1,
                    last_used_at = excluded.last_used_at
                """,
                (clean, _utc_now()),
            )
            self._conn.commit()

    def get_frequent_apps(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM app_usage ORDER BY launch_count DESC, last_used_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ── Tasks & Autonomous History ───────────────────────────────────────────
    def create_task(
        self, title: str, description: str = "", steps: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            task_id = str(uuid.uuid4())[:8]
            self._conn.execute(
                """
                INSERT INTO tasks (id, title, description, status, steps_json, created_at, updated_at)
                VALUES (?, ?, ?, 'running', ?, ?, ?)
                """,
                (task_id, title, description, json.dumps(steps or []), now, now),
            )
            self._conn.commit()
            return self.get_task(task_id)  # type: ignore[return-value]

    def update_task(
        self,
        task_id: str,
        *,
        status: str | None = None,
        steps: list[dict[str, Any]] | None = None,
        result: str | None = None,
        error: str | None = None,
    ) -> dict[str, Any] | None:
        with self._lock:
            cur_row = self.get_task(task_id)
            if not cur_row:
                return None
            self._conn.execute(
                """
                UPDATE tasks
                SET status = ?, steps_json = ?, result = ?, error = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    status if status is not None else cur_row["status"],
                    json.dumps(steps) if steps is not None else json.dumps(cur_row["steps"]),
                    result if result is not None else cur_row["result"],
                    error if error is not None else cur_row["error"],
                    _utc_now(),
                    task_id,
                ),
            )
            self._conn.commit()
            return self.get_task(task_id)

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if not row:
                return None
            item = dict(row)
            item["steps"] = json.loads(item.pop("steps_json", "[]"))
            return item

    def list_tasks(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            out = []
            for r in rows:
                item = dict(r)
                item["steps"] = json.loads(item.pop("steps_json", "[]"))
                out.append(item)
            return out

    # ── Scheduled Autonomous Jobs ────────────────────────────────────────────
    def add_scheduled_job(
        self,
        name: str,
        schedule_type: str,
        schedule_expr: str,
        action_type: str,
        action_payload: dict[str, Any],
        next_run_at: str,
    ) -> dict[str, Any]:
        with self._lock:
            job_id = str(uuid.uuid4())[:8]
            self._conn.execute(
                """
                INSERT INTO scheduled_jobs (
                    id, name, schedule_type, schedule_expr, action_type,
                    action_payload_json, enabled, next_run_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    job_id,
                    name,
                    schedule_type,
                    schedule_expr,
                    action_type,
                    json.dumps(action_payload),
                    next_run_at,
                    _utc_now(),
                ),
            )
            self._conn.commit()
            return self.get_scheduled_job(job_id)  # type: ignore[return-value]

    def get_scheduled_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM scheduled_jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            item["action_payload"] = json.loads(item.pop("action_payload_json", "{}"))
            return item

    def list_scheduled_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM scheduled_jobs ORDER BY created_at DESC"
            ).fetchall()
            out = []
            for r in rows:
                item = dict(r)
                item["action_payload"] = json.loads(item.pop("action_payload_json", "{}"))
                out.append(item)
            return out

    def update_scheduled_job(
        self,
        job_id: str,
        *,
        enabled: bool | None = None,
        next_run_at: str | None = None,
        last_run_at: str | None = None,
        last_status: str | None = None,
    ) -> dict[str, Any] | None:
        with self._lock:
            cur = self.get_scheduled_job(job_id)
            if not cur:
                return None
            self._conn.execute(
                """
                UPDATE scheduled_jobs
                SET enabled = ?, next_run_at = ?, last_run_at = ?, last_status = ?
                WHERE id = ?
                """,
                (
                    int(enabled) if enabled is not None else cur["enabled"],
                    next_run_at if next_run_at is not None else cur["next_run_at"],
                    last_run_at if last_run_at is not None else cur["last_run_at"],
                    last_status if last_status is not None else cur["last_status"],
                    job_id,
                ),
            )
            self._conn.commit()
            return self.get_scheduled_job(job_id)

    def delete_scheduled_job(self, job_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM scheduled_jobs WHERE id = ?", (job_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # ── Notifications ────────────────────────────────────────────────────────
    def add_notification(
        self, title: str, message: str, source: str = "srasti", severity: str = "info"
    ) -> dict[str, Any]:
        with self._lock:
            nid = str(uuid.uuid4())[:8]
            now = _utc_now()
            self._conn.execute(
                """
                INSERT INTO notifications (id, title, message, source, severity, read, created_at)
                VALUES (?, ?, ?, ?, ?, 0, ?)
                """,
                (nid, title, message, source, severity, now),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM notifications WHERE id = ?", (nid,)).fetchone()
            return dict(row)

    def list_notifications(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM notifications ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_notifications_read(self) -> None:
        with self._lock:
            self._conn.execute("UPDATE notifications SET read = 1")
            self._conn.commit()

    # ── Activity & Audit Log ─────────────────────────────────────────────────
    def log_activity(
        self,
        category: str,
        action: str,
        detail: str = "",
        status: str = "ok",
        sensitive: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            now = _utc_now()
            cur = self._conn.execute(
                """
                INSERT INTO activity_logs (category, action, detail, status, sensitive, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (category, action, detail, status, int(sensitive), now),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM activity_logs WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            return dict(row)

    def list_activity_logs(self, limit: int = 80) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM activity_logs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    # ── Integrations State ───────────────────────────────────────────────────
    def upsert_integration(
        self,
        integration_id: str,
        name: str,
        mode: str,
        status: str,
        permissions: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            existing = self.get_integration(integration_id)
            perms = permissions if permissions is not None else (existing["permissions"] if existing else {})
            meta = metadata if metadata is not None else (existing["metadata"] if existing else {})
            self._conn.execute(
                """
                INSERT INTO integrations (id, name, mode, status, permissions_json, metadata_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    mode=excluded.mode,
                    status=excluded.status,
                    permissions_json=excluded.permissions_json,
                    metadata_json=excluded.metadata_json,
                    updated_at=excluded.updated_at
                """,
                (
                    integration_id,
                    name,
                    mode,
                    status,
                    json.dumps(perms),
                    json.dumps(meta),
                    _utc_now(),
                ),
            )
            self._conn.commit()
            return self.get_integration(integration_id)  # type: ignore[return-value]

    def get_integration(self, integration_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM integrations WHERE id = ?", (integration_id,)
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            item["permissions"] = json.loads(item.pop("permissions_json", "{}"))
            item["metadata"] = json.loads(item.pop("metadata_json", "{}"))
            return item

    def list_integrations(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM integrations ORDER BY id ASC").fetchall()
            out = []
            for r in rows:
                item = dict(r)
                item["permissions"] = json.loads(item.pop("permissions_json", "{}"))
                item["metadata"] = json.loads(item.pop("metadata_json", "{}"))
                out.append(item)
            return out

    def close(self) -> None:
        with self._lock:
            self._conn.close()
