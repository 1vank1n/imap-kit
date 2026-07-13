"""Операции imap-kit поверх абстракции бэкенда (stdlib-only)."""

from __future__ import annotations

from imap_kit.operations.audit import AuditReport, BulkSender, audit
from imap_kit.operations.backup import BackupResult, FolderBackup, backup
from imap_kit.operations.cleanup import (
    CleanupCandidate,
    CleanupPlan,
    CleanupResult,
    apply_cleanup,
    plan_cleanup,
    read_plan_csv,
    write_plan_csv,
)
from imap_kit.operations.compare import CompareResult, FolderCompare, compare
from imap_kit.operations.import_ import ImportResult, import_messages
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
    "BackupResult",
    "BulkSender",
    "CleanupCandidate",
    "CleanupPlan",
    "CleanupResult",
    "CompareResult",
    "FolderBackup",
    "FolderCompare",
    "FolderMigration",
    "FolderSize",
    "ImportResult",
    "MigrateResult",
    "SizeReport",
    "apply_cleanup",
    "audit",
    "backup",
    "compare",
    "import_messages",
    "measure_size",
    "migrate",
    "plan_cleanup",
    "read_plan_csv",
    "write_plan_csv",
]
