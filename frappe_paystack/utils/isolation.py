"""Run one unit of work so it is saved whole or not at all (spec 012).

A savepoint alone is not enough: Frappe commits when it files an Integration Request, and a commit releases
every savepoint (MySQL error 1305 on the rollback). Commits are held inside the block instead, and the
caller commits after the block.
"""

from contextlib import contextmanager

import frappe


@contextmanager
def run_isolated(savepoint: str):
    """Hold commits and undo the block on failure, then raise what failed.

    The caller must have committed before the block: when the savepoint is gone anyway, the whole open
    transaction is rolled back, and that must lose only this block."""
    commit = frappe.db.commit
    frappe.db.savepoint(savepoint)
    frappe.db.commit = lambda *args, **kwargs: None
    try:
        yield
    except Exception:
        frappe.db.commit = commit
        undo(savepoint)
        raise
    finally:
        frappe.db.commit = commit


def undo(savepoint: str) -> None:
    try:
        frappe.db.rollback(save_point=savepoint)
    except Exception:  # noqa: BLE001 - the savepoint is gone, so drop the whole open transaction
        frappe.db.rollback()
