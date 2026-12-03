from __future__ import annotations

import os
from pathlib import Path
from typing import Any
import sqlite3
import json

import requests
from dotenv import load_dotenv


class DatabaseError(RuntimeError):
    pass


class SupabaseStore:
    def __init__(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        load_dotenv(project_root / ".env")

        self.url = (
            os.getenv("SUPABASE_URL")
            or os.getenv("url")
            or ""
        ).rstrip("/")
        self.key = (
            os.getenv("SUPABASE_SECRET_KEY")
            or os.getenv("SUPABASE_KEY")
            or os.getenv("SUPABASE_PUBLISHABLE_KEY")
        )

        self.using_local = not bool(self.url and self.key)
        self.local_path = project_root / "data" / "job_agent.sqlite3"

        self.headers = {
            "apikey": self.key,
            "Authorization": f"Bearer {self.key}",
            "Content-Type": "application/json",
        } if self.key else {}
        if self.using_local:
            self._init_local()

    def _init_local(self) -> None:
        self.local_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.local_path) as connection:
            connection.execute(
                """
                create table if not exists app_state (
                    id integer primary key,
                    profile_json text not null,
                    resume_text text not null default '',
                    updated_at text default current_timestamp
                )
                """
            )
            connection.execute(
                """
                create table if not exists job_listings (
                    id text primary key,
                    job_json text not null,
                    updated_at text default current_timestamp
                )
                """
            )

    @property
    def storage_label(self) -> str:
        return "Yerel SQLite" if self.using_local else "Supabase"

    def _use_local_after_failure(self, exc: DatabaseError) -> bool:
        if self.using_local:
            return True
        self.using_local = True
        self._init_local()
        return True

    def _request(
        self,
        method: str,
        table: str,
        *,
        params: dict[str, str] | None = None,
        json: Any = None,
        headers: dict[str, str] | None = None,
    ) -> requests.Response:
        request_headers = {**self.headers, **(headers or {})}
        try:
            response = requests.request(
                method,
                f"{self.url}/rest/v1/{table}",
                params=params,
                json=json,
                headers=request_headers,
                timeout=15,
            )
        except requests.RequestException as exc:
            raise DatabaseError(f"Supabase API isteği başarısız: {exc}") from exc

        if not response.ok:
            try:
                detail = response.json()
            except ValueError:
                detail = response.text
            raise DatabaseError(
                f"Supabase API hatası ({response.status_code}): {detail}"
            )
        return response

    def load_profile(self) -> dict[str, Any] | None:
        if self.using_local:
            with sqlite3.connect(self.local_path) as connection:
                row = connection.execute(
                    "select profile_json, resume_text from app_state where id = 1"
                ).fetchone()
            if not row:
                return None
            profile = json.loads(row[0])
            profile["_resume_text"] = row[1] or ""
            return profile
        try:
            response = self._request(
                "GET",
                "app_state",
                params={"id": "eq.1", "select": "profile_json,resume_text"},
            )
            rows = response.json()
            if not rows:
                return None
            profile = rows[0]["profile_json"]
            profile["_resume_text"] = rows[0].get("resume_text") or ""
            return profile
        except DatabaseError:
            self._use_local_after_failure(DatabaseError())
            return self.load_profile()

    def save_profile(self, profile: dict[str, Any], resume_text: str = "") -> None:
        if self.using_local:
            with sqlite3.connect(self.local_path) as connection:
                connection.execute(
                    """
                    insert into app_state (id, profile_json, resume_text, updated_at)
                    values (?, ?, ?, current_timestamp)
                    on conflict(id) do update set
                        profile_json = excluded.profile_json,
                        resume_text = excluded.resume_text,
                        updated_at = current_timestamp
                    """,
                    (1, json.dumps(profile, ensure_ascii=False), resume_text),
                )
            return
        try:
            self._request(
                "POST",
                "app_state",
                json={
                    "id": 1,
                    "profile_json": profile,
                    "resume_text": resume_text,
                },
                headers={
                    "Prefer": "resolution=merge-duplicates,return=minimal",
                },
            )
        except DatabaseError:
            self._use_local_after_failure(DatabaseError())
            self.save_profile(profile, resume_text)

    def load_jobs(self) -> list[dict[str, Any]]:
        if self.using_local:
            with sqlite3.connect(self.local_path) as connection:
                rows = connection.execute(
                    "select job_json from job_listings order by updated_at desc"
                ).fetchall()
            return [json.loads(row[0]) for row in rows]
        try:
            response = self._request(
                "GET",
                "job_listings",
                params={"select": "job_json"},
            )
            return [row["job_json"] for row in response.json()]
        except DatabaseError:
            self._use_local_after_failure(DatabaseError())
            return self.load_jobs()

    def save_jobs(self, jobs: list[dict[str, Any]]) -> None:
        if self.using_local:
            with sqlite3.connect(self.local_path) as connection:
                connection.execute("delete from job_listings")
                for job in jobs:
                    original_url = str(job.get("original_url") or "")
                    if original_url:
                        connection.execute(
                            """
                            insert into job_listings (id, job_json, updated_at)
                            values (?, ?, current_timestamp)
                            on conflict(id) do update set
                                job_json = excluded.job_json,
                                updated_at = current_timestamp
                            """,
                            (original_url, json.dumps(job, ensure_ascii=False)),
                        )
            return
        try:
            self._request(
                "DELETE",
                "job_listings",
                params={"id": "not.is.null"},
                headers={"Prefer": "return=minimal"},
            )

            rows = []
            for job in jobs:
                original_url = str(job.get("original_url") or "")
                if original_url:
                    rows.append({"id": original_url, "job_json": job})

            if rows:
                self._request(
                    "POST",
                    "job_listings",
                    json=rows,
                    headers={
                        "Prefer": "resolution=merge-duplicates,return=minimal",
                    },
                )
        except DatabaseError:
            self._use_local_after_failure(DatabaseError())
            self.save_jobs(jobs)
