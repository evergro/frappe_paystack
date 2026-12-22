"""One unit of work fails whole or not at all, even when something commits inside it (spec 012)."""

import frappe

from frappe_paystack.tests.test_base import PaystackTestCase
from frappe_paystack.utils.isolation import run_isolated

SAVEPOINT = "paystack_isolation_test"


class TestRunIsolated(PaystackTestCase):
    def make_note(self, title: str) -> str:
        note = frappe.get_doc({"doctype": "Note", "title": title, "public": 0})
        note.insert(ignore_permissions=True)
        self.addCleanup(frappe.delete_doc, "Note", note.name, force=True, ignore_permissions=True)
        return note.name

    def test_work_that_succeeds_is_kept(self):
        with run_isolated(SAVEPOINT):
            name = self.make_note("isolation kept")

        self.assertTrue(frappe.db.exists("Note", name))

    def test_work_that_fails_is_undone_and_the_error_is_raised(self):
        names = []
        with self.assertRaises(frappe.ValidationError):
            with run_isolated(SAVEPOINT):
                names.append(self.make_note("isolation undone"))
                raise frappe.ValidationError("refused")

        self.assertFalse(frappe.db.exists("Note", names[0]))

    def test_a_commit_inside_the_block_does_not_keep_half_the_work(self):
        names = []
        with self.assertRaises(frappe.ValidationError):
            with run_isolated(SAVEPOINT):
                names.append(self.make_note("isolation commit"))
                frappe.db.commit()  # nosemgrep - what Frappe does when it files an Integration Request
                raise frappe.ValidationError("refused")

        self.assertFalse(frappe.db.exists("Note", names[0]))

    def test_commits_work_again_after_the_block(self):
        original = frappe.db.commit
        with run_isolated(SAVEPOINT):
            pass

        self.assertEqual(frappe.db.commit, original)

    def test_a_savepoint_that_is_gone_still_raises_the_first_error(self):
        with self.assertRaises(frappe.ValidationError) as caught:
            with run_isolated(SAVEPOINT):
                frappe.db.sql(f"release savepoint {SAVEPOINT}")
                raise frappe.ValidationError("refused")

        self.assertEqual(str(caught.exception), "refused")
