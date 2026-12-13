"""Read-only repository layer for the marketing campaign MCP tools."""

from __future__ import annotations

import csv
import hashlib
import mimetypes
import re
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import quote


class MarketingData:
    """Loads the supplied challenge files and exposes case-scoped queries."""

    DATABASES = (
        "case_scopes",
        "ads",
        "delivery_report",
        "outcome_reports",
        "secondary_reports",
        "ab_tests",
        "ad_limits",
        "video_segment_metrics",
    )

    def __init__(self, dataset_dir: Path):
        self.dataset_dir = dataset_dir.resolve()
        self.media_dir = (self.dataset_dir / "media").resolve()
        request_path = self.dataset_dir / "marketing_requests.csv"
        if not request_path.is_file():
            raise FileNotFoundError(f"Marketing request CSV not found: {request_path}")
        with request_path.open(encoding="utf-8-sig", newline="") as stream:
            self.requests = {row["case_id"]: row for row in csv.DictReader(stream)}
        self.briefs = self._load_briefs()

    def _load_briefs(self) -> dict[str, dict[str, str]]:
        briefs: dict[str, dict[str, str]] = {}
        for path in sorted((self.dataset_dir / "campaign_briefs").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            match = re.search(r"\bCampaign ID\*{0,2}\s*`?([A-Za-z0-9_-]+)", text)
            if match:
                briefs[match.group(1)] = {"path": str(path), "text": text}
        return briefs

    @contextmanager
    def _db(self, name: str) -> Iterator[sqlite3.Connection]:
        if name not in self.DATABASES:
            raise ValueError(f"Unknown database: {name}")
        path = self.dataset_dir / f"{name}.sqlite"
        if not path.is_file():
            raise FileNotFoundError(f"Database not found: {path}")
        # Each tool call gets a short-lived, read-only SQLite connection.
        uri = f"file:{quote(path.as_posix(), safe='/:')}?mode=ro"
        connection = sqlite3.connect(uri, uri=True)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()

    @staticmethod
    def _valid_date(value: str) -> str:
        try:
            date.fromisoformat(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("as_of must be an ISO date such as 2026-12-16") from exc
        return value

    @staticmethod
    def _dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    @staticmethod
    def _report_status(row: dict[str, Any], value_field: str, as_of: str) -> str:
        if row.get(value_field) is not None:
            return "confirmed"
        settles_on = row.get("settles_on")
        if settles_on and settles_on > as_of:
            return "pending"
        return "unavailable"

    def request(self, case_id: str) -> dict[str, Any]:
        row = self.requests.get(case_id)
        if row is None:
            raise KeyError(f"Unknown case_id: {case_id}")
        return row

    def campaign_brief(self, campaign_id: str) -> dict[str, str]:
        result = self.briefs.get(campaign_id)
        if result is None:
            raise KeyError(f"No campaign brief found for campaign_id: {campaign_id}")
        return {"campaign_id": campaign_id, **result}

    def scopes(self, case_id: str) -> list[dict[str, Any]]:
        self.request(case_id)
        with self._db("case_scopes") as db:
            rows = db.execute(
                "SELECT * FROM case_scopes WHERE case_id = ? ORDER BY scope_id",
                (case_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def campaign_ads(self, campaign_id: str, include_peers: bool = False) -> list[dict[str, Any]]:
        with self._db("ads") as db:
            if include_peers:
                rows = db.execute(
                    "SELECT * FROM ads WHERE campaign_id = ? ORDER BY ad_source, ad_id",
                    (campaign_id,),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM ads WHERE campaign_id = ? AND ad_source = 'campaign' ORDER BY ad_id",
                    (campaign_id,),
                ).fetchall()
        return [dict(row) for row in rows]

    def _delivery_bundle(self, delivery: dict[str, Any], as_of: str,
                         outcome_event: str | None = None,
                         secondary_metric: str | None = None) -> dict[str, Any]:
        delivery_id = delivery["delivery_id"]
        scope_id = delivery["scope_id"]
        ad_id = delivery["ad_id"]
        with self._db("case_scopes") as db:
            scope = self._dict(db.execute(
                "SELECT * FROM case_scopes WHERE scope_id = ?", (scope_id,)
            ).fetchone())
        with self._db("ads") as db:
            ad = self._dict(db.execute("SELECT * FROM ads WHERE ad_id = ?", (ad_id,)).fetchone())

        with self._db("outcome_reports") as db:
            sql = "SELECT * FROM outcome_reports WHERE delivery_id = ? AND reported_on <= ?"
            params: list[Any] = [delivery_id, as_of]
            if outcome_event:
                sql += " AND event = ?"
                params.append(outcome_event)
            outcomes = [dict(row) for row in db.execute(sql + " ORDER BY event, reported_on", params)]
            for report in outcomes:
                report["status"] = self._report_status(report, "count", as_of)
        with self._db("secondary_reports") as db:
            sql = "SELECT * FROM secondary_reports WHERE delivery_id = ? AND reported_on <= ?"
            params = [delivery_id, as_of]
            if secondary_metric:
                sql += " AND metric = ?"
                params.append(secondary_metric)
            secondary = [dict(row) for row in db.execute(sql + " ORDER BY metric, reported_on", params)]
            for report in secondary:
                report["status"] = (
                    "unavailable" if report.get("denominator") == 0
                    else self._report_status(report, "numerator", as_of)
                )

        return {
            "delivery": delivery,
            "scope": scope,
            "ad": ad,
            "outcome_reports_available_by_cutoff": outcomes,
            "secondary_reports_available_by_cutoff": secondary,
            "source_ids": [delivery_id, scope_id, ad_id, *[r["report_id"] for r in outcomes],
                           *[r["report_id"] for r in secondary]],
        }

    def performance(self, case_id: str, as_of: str, scope_id: str | None = None,
                    ad_id: str | None = None, outcome_event: str | None = None,
                    secondary_metric: str | None = None) -> dict[str, Any]:
        as_of = self._valid_date(as_of)
        scopes = self.scopes(case_id)
        scope_by_id = {scope["scope_id"]: scope for scope in scopes}
        if scope_id and scope_id not in scope_by_id:
            raise ValueError(f"scope_id {scope_id} does not belong to {case_id}")
        scope_ids = [scope_id] if scope_id else list(scope_by_id)
        if not scope_ids:
            return {"case_id": case_id, "as_of": as_of, "deliveries": [], "source_ids": []}

        placeholders = ",".join("?" for _ in scope_ids)
        with self._db("delivery_report") as db:
            sql = f"SELECT * FROM delivery_report WHERE scope_id IN ({placeholders}) AND delivery_date <= ?"
            params: list[Any] = [*scope_ids, as_of]
            if ad_id:
                sql += " AND ad_id = ?"
                params.append(ad_id)
            sql += " ORDER BY delivery_date, scope_id, ad_id, delivery_id"
            deliveries = [dict(row) for row in db.execute(sql, params)]

        bundles = [self._delivery_bundle(d, as_of, outcome_event, secondary_metric) for d in deliveries]
        return {
            "case_id": case_id,
            "as_of": as_of,
            "filters": {"scope_id": scope_id, "ad_id": ad_id,
                        "outcome_event": outcome_event, "secondary_metric": secondary_metric},
            "scopes": list(scope_by_id.values()),
            "deliveries": bundles,
            "source_ids": [source for bundle in bundles for source in bundle["source_ids"]],
        }

    def ad_limits(self, case_id: str, as_of: str, scope_id: str | None = None,
                  ad_id: str | None = None) -> dict[str, Any]:
        as_of = self._valid_date(as_of)
        scopes = self.scopes(case_id)
        scope_ids = [s["scope_id"] for s in scopes]
        if scope_id:
            if scope_id not in scope_ids:
                raise ValueError(f"scope_id {scope_id} does not belong to {case_id}")
            scope_ids = [scope_id]
        if not scope_ids:
            return {"case_id": case_id, "as_of": as_of, "limits": [], "source_ids": []}
        placeholders = ",".join("?" for _ in scope_ids)
        sql = (f"SELECT * FROM ad_limits WHERE scope_id IN ({placeholders}) "
               "AND effective_on <= ? AND reported_on <= ?")
        params: list[Any] = [*scope_ids, as_of, as_of]
        if ad_id:
            sql += " AND ad_id = ?"
            params.append(ad_id)
        sql += " ORDER BY effective_on, reported_on, scope_id, ad_id"
        with self._db("ad_limits") as db:
            limits = [dict(row) for row in db.execute(sql, params)]
        return {"case_id": case_id, "as_of": as_of, "limits": limits,
                "source_ids": [row["limit_id"] for row in limits]}

    def comparisons(self, case_id: str, as_of: str) -> dict[str, Any]:
        as_of = self._valid_date(as_of)
        scopes = self.scopes(case_id)
        scope_ids = [s["scope_id"] for s in scopes]
        if not scope_ids:
            return {"case_id": case_id, "as_of": as_of, "comparisons": [], "source_ids": []}
        marks = ",".join("?" for _ in scope_ids)
        with self._db("delivery_report") as db:
            case_delivery_ids = {
                row[0] for row in db.execute(
                    f"SELECT delivery_id FROM delivery_report WHERE scope_id IN ({marks}) "
                    "AND delivery_date <= ?",
                    [*scope_ids, as_of],
                )
            }
        with self._db("ab_tests") as db:
            relevant_rows = [dict(row) for row in db.execute(
                "SELECT * FROM ab_tests WHERE reported_on <= ? ORDER BY comparison_id, arm_id, delivery_id",
                (as_of,),
            )]
            comparison_ids = sorted({
                row["comparison_id"] for row in relevant_rows
                if row["delivery_id"] in case_delivery_ids
            })
            groups = []
            for comparison_id in comparison_ids:
                rows = [row for row in relevant_rows if row["comparison_id"] == comparison_id]
                arms: dict[str, list[dict[str, Any]]] = {}
                for row in rows:
                    arms.setdefault(row["arm_id"], []).append(row)
                groups.append({"comparison_id": comparison_id, "arms": arms,
                               "source_ids": [comparison_id, *[r["delivery_id"] for r in rows]]})
        # Attach each arm's delivery and settled-as-of evidence, including the other arm.
        with self._db("delivery_report") as db:
            for group in groups:
                for arm_rows in group["arms"].values():
                    for arm in arm_rows:
                        row = db.execute(
                            "SELECT * FROM delivery_report WHERE delivery_id = ? AND delivery_date <= ?",
                            (arm["delivery_id"], as_of),
                        ).fetchone()
                        arm["evidence"] = (self._delivery_bundle(dict(row), as_of)
                                           if row is not None else None)
        return {"case_id": case_id, "as_of": as_of, "comparisons": groups,
                "source_ids": [sid for group in groups for sid in group["source_ids"]]}

    def video_segments(self, delivery_id: str, as_of: str) -> dict[str, Any]:
        as_of = self._valid_date(as_of)
        with self._db("video_segment_metrics") as db:
            rows = db.execute(
                "SELECT * FROM video_segment_metrics WHERE delivery_id = ? AND reported_on <= ? "
                "ORDER BY segment_start_ms, segment_end_ms, reported_on",
                (delivery_id, as_of),
            ).fetchall()
        return {"delivery_id": delivery_id, "as_of": as_of,
                "segments": [dict(row) for row in rows],
                "source_ids": [row["segment_report_id"] for row in rows]}

    def delivery_reference(self, delivery_id: str, as_of: str) -> dict[str, Any]:
        as_of = self._valid_date(as_of)
        with self._db("delivery_report") as db:
            row = db.execute(
                "SELECT * FROM delivery_report WHERE delivery_id = ? AND delivery_date <= ?",
                (delivery_id, as_of),
            ).fetchone()
        if row is None:
            raise KeyError(f"No delivery {delivery_id} exists by {as_of}")
        bundle = self._delivery_bundle(dict(row), as_of)
        bundle["reference_only"] = True
        bundle["scope_case_id"] = (bundle.get("scope") or {}).get("case_id")
        return bundle

    def creative(self, ad_id: str) -> dict[str, Any]:
        with self._db("ads") as db:
            ad = self._dict(db.execute("SELECT * FROM ads WHERE ad_id = ?", (ad_id,)).fetchone())
        if ad is None:
            raise KeyError(f"Unknown ad_id: {ad_id}")
        rel_path = Path(ad["media_path"])
        media_path = (self.dataset_dir / rel_path).resolve()
        if self.media_dir not in media_path.parents:
            raise ValueError("Catalog media path resolves outside dataset/media")
        exists = media_path.is_file()
        info: dict[str, Any] = {
            "exists": exists,
            "relative_path": ad["media_path"],
            "mime_type": mimetypes.guess_type(str(media_path))[0],
        }
        if exists:
            raw = media_path.read_bytes()
            info.update({"size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
            if media_path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
                try:
                    from PIL import Image as PILImage
                    from io import BytesIO
                    with PILImage.open(BytesIO(raw)) as image:
                        info.update({"width": image.width, "height": image.height,
                                     "format": image.format})
                except ImportError:
                    info["dimensions"] = "Install Pillow to expose dimensions; image bytes are available via open_creative_image."
        return {"ad": ad, "media": info, "source_ids": [ad_id]}

    def media_path(self, ad_id: str) -> Path:
        details = self.creative(ad_id)
        if not details["media"]["exists"]:
            raise FileNotFoundError(f"Creative media is missing for {ad_id}")
        path = (self.dataset_dir / details["media"]["relative_path"]).resolve()
        if self.media_dir not in path.parents:
            raise ValueError("Catalog media path resolves outside dataset/media")
        return path

