"""Persistent memory, task history and audit log (SQLite, local only)."""
from __future__ import annotations

import json
import sqlite3
import re
import threading
import time
from pathlib import Path

from .config import data_dir
from .secrets import redact


class Store:
    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "operator.db")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=NORMAL")
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS memory(
                    id INTEGER PRIMARY KEY, scope TEXT, key TEXT, value TEXT,
                    updated REAL, UNIQUE(scope, key));
                CREATE TABLE IF NOT EXISTS tasks(
                    id TEXT PRIMARY KEY, instruction TEXT, status TEXT,
                    provider TEXT, model TEXT, created REAL, finished REAL,
                    report TEXT);
                CREATE TABLE IF NOT EXISTS audit(
                    id INTEGER PRIMARY KEY, ts REAL, task_id TEXT, event TEXT,
                    detail TEXT);
                CREATE TABLE IF NOT EXISTS chat(
                    id INTEGER PRIMARY KEY, ts REAL, role TEXT, content TEXT);
                """)
            self._db.commit()

    # memory -------------------------------------------------------------
    def remember(self, scope: str, key: str, value: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO memory(scope,key,value,updated) VALUES(?,?,?,?) "
                "ON CONFLICT(scope,key) DO UPDATE SET value=excluded.value,"
                " updated=excluded.updated",
                (redact(scope)[:120], redact(key)[:300], redact(value),
                 time.time()))
            self._db.commit()

    def recall(self, scope: str | None = None) -> list[dict]:
        with self._lock:
            if scope:
                rows = self._db.execute(
                    "SELECT scope,key,value,updated FROM memory WHERE scope=? "
                    "ORDER BY updated DESC", (scope,)).fetchall()
            else:
                rows = self._db.execute(
                    "SELECT scope,key,value,updated FROM memory "
                    "ORDER BY updated DESC").fetchall()
        return [dict(r) for r in rows]

    def search_memory(self, query: str) -> list[dict]:
        escaped = query.replace("\\", "\\\\").replace("%", "\\%") \
            .replace("_", "\\_")
        needle = f"%{escaped}%"
        with self._lock:
            rows = self._db.execute(
                "SELECT scope,key,value,updated FROM memory "
                "WHERE key LIKE ? ESCAPE '\\' OR value LIKE ? ESCAPE '\\' "
                "OR scope LIKE ? ESCAPE '\\' "
                "ORDER BY updated DESC", (needle, needle, needle)).fetchall()
        return [dict(r) for r in rows]

    def forget(self, scope: str, key: str) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM memory WHERE scope=? AND key=?",
                                   (scope, key))
            self._db.commit()
            return cur.rowcount > 0

    def relevant(self, query: str, limit: int = 20,
                 max_chars: int = 4000) -> list[dict]:
        """Memory ranked for a task: user preferences first, then token
        overlap with the instruction, then recency. Bounded so planning
        context never grows without limit."""
        words = {w for w in re.findall(r"[\w\u0600-\u06FF]+", query.lower())
                 if len(w) > 2}
        scored = []
        for row in self.recall():
            text = f"{row['scope']} {row['key']} {row['value']}".lower()
            overlap = sum(1 for w in words if w in text)
            pref = 2 if row["scope"] in ("user", "preferences") else 0
            scored.append((overlap * 3 + pref, row["updated"], row))
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        out, used = [], 0
        for score, _ts, row in scored[:limit]:
            if out and score == 0:
                break
            size = len(row["key"]) + len(row["value"]) + 16
            if used + size > max_chars:
                continue
            out.append(row); used += size
        return out

    def clear_memory(self, scope: str | None = None) -> int:
        with self._lock:
            if scope:
                cur = self._db.execute(
                    "DELETE FROM memory WHERE scope=?", (scope,))
            else:
                cur = self._db.execute("DELETE FROM memory")
            self._db.commit()
            return cur.rowcount

    def export_memory(self) -> dict:
        return {"app": "Sh.M Operator", "kind": "memory-export",
                "exported": time.time(), "memory": self.recall()}

    def import_memory(self, data: dict) -> int:
        rows = data.get("memory") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ValueError("memory export must contain a memory list")
        count = 0
        for row in rows[:10000]:
            if not isinstance(row, dict):
                continue
            scope = str(row.get("scope") or "user")[:120]
            key = str(row.get("key") or "")[:300]
            value = str(row.get("value") or "")[:8000]
            if key and value:
                self.remember(scope, key, value); count += 1
        return count

    def stats(self) -> dict:
        with self._lock:
            counts = {}
            for table in ("memory", "tasks", "chat", "audit"):
                counts[table] = self._db.execute(
                    f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            scopes = [r[0] for r in self._db.execute(
                "SELECT DISTINCT scope FROM memory ORDER BY scope")]
        return {**counts, "scopes": scopes, "path": str(self.path)}

    def backup(self, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            target = sqlite3.connect(str(dest))
            try:
                self._db.backup(target)
            finally:
                target.close()
        return dest

    # tasks --------------------------------------------------------------
    def save_task(self, task: dict) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO tasks(id,instruction,status,provider,model,created,"
                "finished,report) VALUES(?,?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET status=excluded.status,"
                " finished=excluded.finished, report=excluded.report,"
                " provider=excluded.provider, model=excluded.model",
                (task["id"], redact(task["instruction"]), task["status"],
                 task.get("provider", ""), task.get("model", ""),
                 task.get("created", time.time()), task.get("finished"),
                 redact(json.dumps(task.get("report", {}),
                                   ensure_ascii=False))))
            self._db.commit()

    def tasks(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM tasks ORDER BY created DESC LIMIT ?",
                (limit,)).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try:
                item["report"] = json.loads(item["report"] or "{}")
            except ValueError:
                item["report"] = {}
            out.append(item)
        return out

    def get_task(self, task_id: str) -> dict | None:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            return None
        item = dict(row)
        try:
            item["report"] = json.loads(item["report"] or "{}")
        except ValueError:
            item["report"] = {}
        return item

    def mark_interrupted(self) -> int:
        """Tasks left mid-flight by a previous process can never resume
        honestly; mark them failed/interrupted instead of showing them as
        running forever."""
        with self._lock:
            rows = self._db.execute(
                "SELECT id, report FROM tasks WHERE status IN "
                "('queued','planning','running','paused','waiting_approval')"
            ).fetchall()
            for row in rows:
                try:
                    report = json.loads(row["report"] or "{}")
                except ValueError:
                    report = {}
                report.update({"completed": False, "interrupted": True,
                               "summary": "Interrupted: the application "
                                          "stopped before this task finished."})
                self._db.execute(
                    "UPDATE tasks SET status='failed', finished=?, report=? "
                    "WHERE id=?",
                    (time.time(), redact(json.dumps(report,
                                                    ensure_ascii=False)),
                     row["id"]))
            self._db.commit()
            return len(rows)

    # chat ---------------------------------------------------------------
    def add_chat(self, role: str, content: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO chat(ts,role,content) VALUES(?,?,?)",
                (time.time(), role, redact(content)[:8000]))
            self._db.commit()

    def chat_history(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT ts,role,content FROM chat ORDER BY id DESC LIMIT ?",
                (limit,)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def clear_chat(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM chat")
            self._db.commit()

    # audit --------------------------------------------------------------
    def audit(self, task_id: str, event: str, detail: str = "") -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO audit(ts,task_id,event,detail) VALUES(?,?,?,?)",
                (time.time(), task_id, event, redact(detail)[:2000]))
            self._db.commit()

    def audit_log(self, limit: int = 200) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT ts,task_id,event,detail FROM audit ORDER BY id DESC LIMIT ?",
                (limit,)).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        with self._lock:
            self._db.close()
            