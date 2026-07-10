"""Contract-тесты чистки: правила плана, исключения и безопасность apply."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from imap_kit.errors import ConfirmationRequired, FolderError, UidValidityChanged
from imap_kit.operations import apply_cleanup, plan_cleanup
from tests.fakes import FakeBackend, FakeFolder, message

CUTOFF = date(2024, 1, 1)


def _old_att(uid: str, **headers: str) -> object:
    base = {
        "Date": "Tue, 01 Jan 2019 00:00:00 +0000",
        "From": f"sender{uid}@example.com",
    }
    base.update(headers)
    return message(
        uid,
        internal_date=datetime(2019, 1, 1, tzinfo=UTC),
        headers=base,
        has_attachment=True,
    )


def _archive(*msgs: object, **folder_kw: object) -> FakeBackend:
    return FakeBackend(
        [FakeFolder(name="Archive", messages=list(msgs), next_uid=100, **folder_kw)]  # type: ignore[arg-type]
    )


def test_plan_requires_a_filter() -> None:
    backend = _archive(_old_att("1"))
    with pytest.raises(ValueError):
        plan_cleanup(backend, "Archive")


def test_plan_attachments_older_than() -> None:
    old = _old_att("1")
    recent = message(
        "2",
        internal_date=datetime(2025, 1, 1, tzinfo=UTC),
        headers={"Date": "Wed, 01 Jan 2025 00:00:00 +0000", "From": "b@x.com"},
        has_attachment=True,
    )
    no_att = message(
        "3",
        internal_date=datetime(2019, 1, 1, tzinfo=UTC),
        headers={"Date": "Tue, 01 Jan 2019 00:00:00 +0000", "From": "c@x.com"},
        has_attachment=False,
    )
    backend = _archive(old, recent, no_att)
    plan = plan_cleanup(backend, "Archive", with_attachments=True, older_than=CUTOFF)
    assert {c.uid for c in plan.candidates} == {"1"}


def test_plan_exclude_scope_to() -> None:
    backend = _archive(_old_att("1", To="keep@x.com"))
    plan = plan_cleanup(
        backend,
        "Archive",
        with_attachments=True,
        older_than=CUTOFF,
        exclude_emails={"keep@x.com"},
        exclude_scope="to",
    )
    assert plan.candidates == []
    assert plan.excluded_count == 1


def test_apply_requires_confirmation() -> None:
    backend = _archive(_old_att("1"))
    plan = plan_cleanup(backend, "Archive", with_attachments=True, older_than=CUTOFF)
    with pytest.raises(ConfirmationRequired):
        apply_cleanup(backend, plan, confirm=False)


def test_apply_deletes_with_confirmation() -> None:
    backend = _archive(_old_att("1"), _old_att("2"))
    plan = plan_cleanup(backend, "Archive", with_attachments=True, older_than=CUTOFF)
    result = apply_cleanup(backend, plan, confirm=True)
    assert result.expunged == 2
    assert backend.folder("Archive").messages == []


def test_apply_no_expunge_only_marks() -> None:
    backend = _archive(_old_att("1"))
    plan = plan_cleanup(backend, "Archive", with_attachments=True, older_than=CUTOFF)
    result = apply_cleanup(backend, plan, confirm=True, expunge=False)
    assert result.marked == 1
    assert result.expunged == 0
    assert len(backend.folder("Archive").messages) == 1


def test_apply_max_delete_guard() -> None:
    backend = _archive(_old_att("1"), _old_att("2"))
    plan = plan_cleanup(backend, "Archive", with_attachments=True, older_than=CUTOFF)
    with pytest.raises(ConfirmationRequired):
        apply_cleanup(backend, plan, confirm=True, max_delete=1)
    assert len(backend.folder("Archive").messages) == 2


def test_apply_uidvalidity_mismatch() -> None:
    backend = _archive(_old_att("1"))
    plan = plan_cleanup(backend, "Archive", with_attachments=True, older_than=CUTOFF)
    backend.folder("Archive").uidvalidity = 999  # сервер перенумеровал папку
    with pytest.raises(UidValidityChanged):
        apply_cleanup(backend, plan, confirm=True)
    assert len(backend.folder("Archive").messages) == 1


def test_apply_rolls_back_on_expunge_failure() -> None:
    backend = _archive(_old_att("1"), fail_expunge=True)
    plan = plan_cleanup(backend, "Archive", with_attachments=True, older_than=CUTOFF)
    with pytest.raises(FolderError):
        apply_cleanup(backend, plan, confirm=True)
    survivor = backend.folder("Archive").messages[0]
    assert survivor.deleted is False
    assert r"\Deleted" not in survivor.flags
