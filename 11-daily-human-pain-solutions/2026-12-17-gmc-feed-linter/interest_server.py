#!/usr/bin/env python3
"""Consent-based anonymous metrics server for the GMC interest page."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


class MetricsUnavailable(RuntimeError):
    """Raised when the shared metrics store cannot be trusted or reached."""


class MetricsStore:
    def __init__(self, path: str | os.PathLike[str]):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    @staticmethod
    def _empty() -> dict[str, Any]:
        return {"visits": 0, "responses": 0, "qualified": 0, "paidYes": 0,
                "visitor_ids": [], "respondent_ids": []}

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeError) as exc:
            raise MetricsUnavailable("metrics storage unavailable") from exc
        if not isinstance(data, dict):
            raise MetricsUnavailable("metrics storage is invalid")
        required = ("visits", "responses", "qualified", "paidYes", "visitor_ids", "respondent_ids")
        if any(key not in data for key in required):
            raise MetricsUnavailable("metrics storage is invalid")
        for key in ("visits", "responses", "qualified", "paidYes"):
            if type(data[key]) is not int or data[key] < 0:
                raise MetricsUnavailable("metrics storage is invalid")
        for key in ("visitor_ids", "respondent_ids"):
            if not isinstance(data[key], list) or any(not isinstance(value, str) for value in data[key]):
                raise MetricsUnavailable("metrics storage is invalid")
        visitor_ids = data["visitor_ids"]
        respondent_ids = data["respondent_ids"]
        if len(set(visitor_ids)) != len(visitor_ids) or len(set(respondent_ids)) != len(respondent_ids):
            raise MetricsUnavailable("metrics storage is invalid")
        if data["visits"] != len(visitor_ids) or data["responses"] != len(respondent_ids):
            raise MetricsUnavailable("metrics storage is invalid")
        if data["qualified"] > data["responses"] or data["paidYes"] > data["qualified"]:
            raise MetricsUnavailable("metrics storage is invalid")
        return data

    def _write(self, data: dict[str, Any]) -> None:
        temp_name = None
        try:
            fd, temp_name = tempfile.mkstemp(prefix=self.path.name + ".", dir=self.path.parent)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, sort_keys=True)
                handle.write("\n")
            os.replace(temp_name, self.path)
            temp_name = None
        except OSError as exc:
            raise MetricsUnavailable("metrics storage unavailable") from exc
        finally:
            if temp_name is not None and os.path.exists(temp_name):
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass

    @staticmethod
    def _hash_id(anonymous_id: str) -> str:
        return hashlib.sha256(anonymous_id.encode("utf-8")).hexdigest()

    @staticmethod
    def _has_explicit_consent(consent: Any) -> bool:
        return type(consent) is bool and consent is True

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            data = self._read()
            return {key: int(data[key]) for key in ("visits", "responses", "qualified", "paidYes")}

    def record_visit(self, *, consent: Any, anonymous_id: str, synthetic: bool = False) -> dict[str, Any]:
        if not self._has_explicit_consent(consent):
            return {"recorded": False, "reason": "consent_required"}
        if synthetic:
            return {"recorded": False, "reason": "synthetic_excluded"}
        if not isinstance(anonymous_id, str) or not anonymous_id.strip():
            return {"recorded": False, "reason": "anonymous_id_required"}
        visitor_id = self._hash_id(anonymous_id)
        with self._lock:
            data = self._read()
            if visitor_id in data["visitor_ids"]:
                return {"recorded": False, "reason": "duplicate_visitor"}
            data["visitor_ids"].append(visitor_id)
            data["visits"] += 1
            self._write(data)
            return {"recorded": True}

    def record_response(self, *, consent: Any, anonymous_id: Any, role: Any,
                        pain: bool, willingness: str, synthetic: bool = False) -> dict[str, Any]:
        if not self._has_explicit_consent(consent):
            return {"recorded": False, "reason": "consent_required"}
        if synthetic:
            return {"recorded": False, "reason": "synthetic_excluded"}
        if type(pain) is not bool:
            return {"recorded": False, "reason": "pain_boolean_required"}
        if not isinstance(anonymous_id, str) or not anonymous_id.strip():
            return {"recorded": False, "reason": "anonymous_id_required"}
        respondent_id = self._hash_id(anonymous_id)
        normalized_role = str(role).strip().lower()
        qualified = pain and normalized_role in {"ecommerce", "ecommerce operator", "agency"}
        paid_yes = qualified and str(willingness).strip().lower() == "yes"
        with self._lock:
            data = self._read()
            if respondent_id in data["respondent_ids"]:
                return {"recorded": False, "reason": "duplicate_response"}
            data["respondent_ids"].append(respondent_id)
            data["responses"] += 1
            if qualified:
                data["qualified"] += 1
            if paid_yes:
                data["paidYes"] += 1
            self._write(data)
            return {"recorded": True, "qualified": qualified, "paidYes": paid_yes}


class InterestHandler(BaseHTTPRequestHandler):
    store: MetricsStore
    page_path: Path

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/api/metrics":
            try:
                metrics = self.store.snapshot()
            except MetricsUnavailable:
                self._json(503, {"error": "metrics_unavailable"})
            else:
                self._json(200, metrics)
            return
        if self.path in {"/", "/interest.html"}:
            body = self.page_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        if self.path not in {"/api/visit", "/api/response"}:
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length))
            consent = payload.get("consent")
            if not MetricsStore._has_explicit_consent(consent):
                self._json(400, {"recorded": False, "reason": "consent_required"})
                return
            if self.path == "/api/visit":
                result = self.store.record_visit(
                    consent=consent,
                    anonymous_id=payload.get("anonymous_id", ""),
                    synthetic=bool(payload.get("synthetic", False)),
                )
            else:
                raw_pain = payload.get("pain")
                if type(raw_pain) is not bool:
                    self._json(400, {"recorded": False, "reason": "pain_boolean_required"})
                    return
                result = self.store.record_response(
                    consent=consent,
                    anonymous_id=payload.get("anonymous_id"),
                    role=payload.get("role"),
                    pain=raw_pain,
                    willingness=payload.get("willingness", ""),
                    synthetic=bool(payload.get("synthetic", False)),
                )
            self._json(200, result)
        except MetricsUnavailable:
            self._json(503, {"recorded": False, "reason": "metrics_unavailable"})
        except (ValueError, TypeError, json.JSONDecodeError):
            self._json(400, {"recorded": False, "reason": "invalid_request"})

    def log_message(self, format: str, *args: Any) -> None:
        return


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", default=".")
    parser.add_argument("--metrics-file", default="metrics.json")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    directory = Path(args.directory).resolve()
    InterestHandler.store = MetricsStore(args.metrics_file)
    InterestHandler.page_path = directory / "interest.html"
    server = ThreadingHTTPServer(("127.0.0.1", args.port), InterestHandler)
    server.serve_forever()


if __name__ == "__main__":
    main()
