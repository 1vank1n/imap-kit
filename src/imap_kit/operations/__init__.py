"""Операции imap-kit поверх абстракции бэкенда (stdlib-only)."""

from __future__ import annotations

from imap_kit.operations.audit import AuditReport, BulkSender, audit
from imap_kit.operations.cleanup import (
    CleanupCandidate,
    CleanupPlan,
    CleanupResult,
    apply_cleanup,
    plan_cleanup,
    read_plan_csv,
    write_plan_csv,
)
from imap_kit.operations.migrate import (
    DEFAULT_SKIP,
    FolderMigration,
    MigrateResult,
    migrate,
)
from imap_kit.operations.size import FolderSize, SizeReport, measure_size

__all__ = [
    "DEFAULT_SKIP",
    "AuditReport",
    "BulkSender",
    "CleanupCandidate",
    "CleanupPlan",
    "CleanupResult",
    "FolderMigration",
    "FolderSize",
    "MigrateResult",
    "SizeReport",
    "apply_cleanup",
    "audit",
    "measure_size",
    "migrate",
    "plan_cleanup",
    "read_plan_csv",
    "write_plan_csv",
]
