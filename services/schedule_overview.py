"""
Read-only aggregation for scheduled WebZFS activity.
"""
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from services.cron import CronService
from services.sanoid import SanoidService
from services.syncoid import SyncoidService


class ScheduleOverviewService:
    """Build a normalized view of schedules managed across WebZFS features."""

    RETENTION_KEYS = ("frequently", "hourly", "daily",
                      "weekly", "monthly", "yearly")

    def __init__(
        self,
        data_dir: Optional[str] = None,
        sanoid_service_factory: Callable[[], Any] = SanoidService,
        syncoid_service_factory: Callable[[], Any] = SyncoidService,
        cron_service_factory: Callable[[], Any] = CronService,
    ) -> None:
        if data_dir:
            self.data_dir = Path(data_dir)
        else:
            self.data_dir = Path.home() / ".config" / "webzfs"

        self.sanoid_service_factory = sanoid_service_factory
        self.syncoid_service_factory = syncoid_service_factory
        self.cron_service_factory = cron_service_factory

    def get_overview(
        self, replication_jobs: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        """Return all schedule sections in one normalized structure."""
        sections = [
            self._scrub_section(),
            self._smart_section(),
            self._sanoid_section(),
            self._replication_section(replication_jobs or []),
        ]

        total_count = sum(len(section["items"]) for section in sections)
        enabled_count = sum(
            1
            for section in sections
            for item in section["items"]
            if item.get("status") == "Enabled"
        )

        return {
            "sections": sections,
            "total_count": total_count,
            "enabled_count": enabled_count,
        }

    def _scrub_section(self) -> Dict[str, Any]:
        section = self._section(
            section_id="scrubs",
            title="ZFS Scrubs",
            owner_url="/utils/scrub-scheduling",
            owner_label="Manage Scrubs",
        )

        try:
            data = self._read_json_file(
                self.data_dir / "scrub_schedules.json",
                {"schedules": []},
            )
            section["items"] = [
                self._item(
                    name=f"{schedule.get('pool', 'Unknown pool')} scrub",
                    target=str(schedule.get("pool", "Unknown pool")),
                    schedule=str(schedule.get("schedule", "No schedule")),
                    status=self._enabled_status(schedule),
                    details=self._created_detail(schedule),
                    url="/utils/scrub-scheduling",
                )
                for schedule in data.get("schedules", [])
            ]
            self._set_section_status(section)
        except Exception as exc:
            self._set_section_error(section, exc)

        return section

    def _smart_section(self) -> Dict[str, Any]:
        section = self._section(
            section_id="smart",
            title="SMART Tests",
            owner_url="/utils/smart/scheduled",
            owner_label="Manage SMART Tests",
        )

        try:
            data = self._read_json_file(
                self.data_dir / "smart_scheduled_tests.json",
                {},
            )
            section["items"] = [
                self._item(
                    name=f"{schedule.get('test_type', 'smart').title()} SMART test",
                    target=str(schedule.get("disk", "Unknown disk")),
                    schedule=str(schedule.get("schedule", "No schedule")),
                    status=self._enabled_status(schedule),
                    details=self._created_detail(schedule),
                    url="/utils/smart/scheduled",
                )
                for schedule in data.values()
                if isinstance(schedule, dict)
            ]
            self._set_section_status(section)
        except Exception as exc:
            self._set_section_error(section, exc)

        return section

    def _sanoid_section(self) -> Dict[str, Any]:
        section = self._section(
            section_id="sanoid",
            title="Sanoid Snapshots",
            owner_url="/zfs/snapshots/sanoid",
            owner_label="Manage Sanoid",
        )

        try:
            service = self.sanoid_service_factory()
            status = service.check_sanoid_status()

            if not status.get("installed"):
                section["status"] = "warning"
                section["status_label"] = "Not installed"
                section["message"] = "Sanoid is not installed on this system."
                return section

            if not status.get("config_exists"):
                section["status"] = "warning"
                section["status_label"] = "No config"
                config_path = status.get(
                    "config_path") or "the Sanoid config path"
                section["message"] = (
                    f"Sanoid configuration was not found at {config_path}."
                )
                return section

            config = service.get_config()
            templates = config.get("templates", {})
            section["items"] = [
                self._item(
                    name=f"{dataset} snapshots",
                    target=dataset,
                    schedule=self._format_sanoid_policy(settings, templates),
                    status=self._sanoid_status(settings, templates),
                    details=self._format_sanoid_details(settings),
                    url="/zfs/snapshots/sanoid",
                )
                for dataset, settings in config.get("datasets", {}).items()
            ]
            self._set_section_status(section)
        except Exception as exc:
            self._set_section_error(section, exc)

        return section

    def _replication_section(
        self, replication_jobs: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        section = self._section(
            section_id="replication",
            title="Replication Jobs",
            owner_url="/zfs/replication",
            owner_label="Manage Replication",
        )

        try:
            items = self._webzfs_replication_items(replication_jobs)
            items.extend(self._stored_syncoid_items())

            cron_message, cron_items = self._cron_syncoid_items()
            items.extend(cron_items)

            syncoid_status = self.syncoid_service_factory().check_syncoid_status()
            section["items"] = items

            if cron_message:
                section["message"] = cron_message

            if not syncoid_status.get("installed"):
                section["status"] = "warning"
                section["status_label"] = "Syncoid not installed"
                message = "Syncoid is not installed on this system."
                if section.get("message"):
                    section["message"] = f"{section['message']} {message}"
                else:
                    section["message"] = message
            else:
                self._set_section_status(section)
        except Exception as exc:
            self._set_section_error(section, exc)

        return section

    def _webzfs_replication_items(
        self, replication_jobs: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        return [
            self._item(
                name=str(job.get("name", "Replication job")),
                target=self._format_replication_target(
                    str(job.get("source_dataset", "Unknown source")),
                    str(job.get("target_dataset", "Unknown target")),
                ),
                schedule=str(job.get("schedule", "No schedule")),
                status=self._enabled_status(job),
                details=f"Type: {job.get('replication_type', 'replication')}",
                url=f"/zfs/replication/jobs/{job.get('id')}/detail",
            )
            for job in replication_jobs
        ]

    def _stored_syncoid_items(self) -> List[Dict[str, Any]]:
        data = self._read_json_file(
            self.data_dir / "syncoid_jobs.json", {"jobs": []})
        return [
            self._item(
                name=str(
                    job.get("name", f"Syncoid job #{job.get('id', '')}")).strip(),
                target=self._format_replication_target(
                    self._format_host_dataset(
                        job.get("source_host"), job.get("source_dataset")
                    ),
                    self._format_host_dataset(
                        job.get("target_host"), job.get("target_dataset")
                    ),
                ),
                schedule=str(job.get("schedule", "No schedule")),
                status=self._enabled_status(job),
                details="Syncoid stored job",
                url="/zfs/replication/syncoid",
            )
            for job in data.get("jobs", [])
        ]

    def _cron_syncoid_items(self) -> Tuple[Optional[str], List[Dict[str, Any]]]:
        try:
            cron_jobs = self.cron_service_factory().list_syncoid_jobs()
        except Exception as exc:
            return f"Unable to read Syncoid cron jobs: {exc}", []

        items = [
            self._item(
                name="Syncoid cron job",
                target=self._format_replication_target(
                    str(job.get("source", "Unknown source")),
                    str(job.get("target", "Unknown target")),
                ),
                schedule=str(job.get("schedule", "No schedule")),
                status="Enabled",
                details=f"Cron user: {job.get('user', 'unknown')}",
                url="/zfs/replication/syncoid",
            )
            for job in cron_jobs
        ]

        return None, items

    def _format_sanoid_policy(
        self, settings: Dict[str, Any], templates: Dict[str, Dict[str, Any]]
    ) -> str:
        effective = self._effective_sanoid_settings(settings, templates)
        parts = [
            f"{key}: {effective[key]}"
            for key in self.RETENTION_KEYS
            if str(effective.get(key, "")).strip() not in ("", "0", "no")
        ]
        return ", ".join(parts) if parts else "Sanoid policy"

    def _format_sanoid_details(self, settings: Dict[str, Any]) -> str:
        details = []
        template = settings.get("use_template")
        recursive = settings.get("recursive")

        if template:
            details.append(f"Template: {template}")
        if recursive:
            details.append(f"Recursive: {recursive}")

        return "; ".join(details) if details else "Dataset policy"

    def _sanoid_status(
        self, settings: Dict[str, Any], templates: Dict[str, Dict[str, Any]]
    ) -> str:
        effective = self._effective_sanoid_settings(settings, templates)
        autosnap = str(effective.get("autosnap", "yes")).lower()
        autoprune = str(effective.get("autoprune", "yes")).lower()

        if autosnap == "no" and autoprune == "no":
            return "Disabled"
        if autosnap == "no":
            return "Prune only"
        return "Enabled"

    def _effective_sanoid_settings(
        self, settings: Dict[str, Any], templates: Dict[str, Dict[str, Any]]
    ) -> Dict[str, Any]:
        effective: Dict[str, Any] = {}

        for template_name in str(settings.get("use_template", "")).split(","):
            template_name = template_name.strip()
            if not template_name:
                continue

            key = (
                template_name
                if template_name.startswith("template_")
                else f"template_{template_name}"
            )
            effective.update(templates.get(key, {}))

        effective.update(settings)
        return effective

    def _section(
        self, section_id: str, title: str, owner_url: str, owner_label: str
    ) -> Dict[str, Any]:
        return {
            "id": section_id,
            "title": title,
            "owner_url": owner_url,
            "owner_label": owner_label,
            "status": "ok",
            "status_label": "No schedules",
            "message": None,
            "items": [],
        }

    def _item(
        self,
        name: str,
        target: str,
        schedule: str,
        status: str,
        details: str,
        url: str,
    ) -> Dict[str, Any]:
        return {
            "name": name,
            "target": target,
            "schedule": schedule,
            "status": status,
            "details": details,
            "url": url,
        }

    def _set_section_status(self, section: Dict[str, Any]) -> None:
        item_count = len(section["items"])
        section["status"] = "ok"
        section["status_label"] = (
            f"{item_count} scheduled" if item_count else "No schedules"
        )

    def _set_section_error(self, section: Dict[str, Any], exc: Exception) -> None:
        section["status"] = "error"
        section["status_label"] = "Error"
        section["message"] = str(exc)
        section["items"] = []

    def _read_json_file(self, path: Path, default: Dict[str, Any]) -> Dict[str, Any]:
        try:
            with open(path, "r") as f:
                data = json.load(f)
        except FileNotFoundError:
            return dict(default)
        except json.JSONDecodeError:
            return dict(default)

        return data if isinstance(data, dict) else dict(default)

    def _enabled_status(self, schedule: Dict[str, Any]) -> str:
        return "Enabled" if schedule.get("enabled", True) else "Disabled"

    def _created_detail(self, schedule: Dict[str, Any]) -> str:
        created_at = str(schedule.get("created_at", "")).strip()
        if not created_at:
            return "Created: unknown"
        return f"Created: {created_at[:10]}"

    def _format_host_dataset(self, host: Any, dataset: Any) -> str:
        dataset_name = str(dataset or "Unknown dataset")
        return f"{host}:{dataset_name}" if host else dataset_name

    def _format_replication_target(self, source: str, target: str) -> str:
        return f"{source} -> {target}"
