"""Purchase Deposit tanpa approval (21 Des 2026): cukup Submit biasa oleh Purchase User / Purchase Manager.

Menghapus workflow "Approval Purchase Deposit", notifikasinya, Workflow Action yang masih terbuka, dan field
workflow_state yang dibuat workflow. Dokumen yang sudah ada tidak berubah (docstatus tetap). Idempoten.
"""

import frappe

DOCTYPE = "Purchase Deposit"
WORKFLOW = f"Approval {DOCTYPE}"


def execute():
	if frappe.db.exists("Workflow", WORKFLOW):
		frappe.delete_doc("Workflow", WORKFLOW, ignore_permissions=True, force=True)
	for nama in frappe.get_all("Notification", filters={"document_type": DOCTYPE}, pluck="name"):
		if nama.startswith(WORKFLOW):
			frappe.delete_doc("Notification", nama, ignore_permissions=True, force=True)
	for nama in frappe.get_all("Workflow Action", filters={"reference_doctype": DOCTYPE, "status": "Open"}, pluck="name"):
		frappe.delete_doc("Workflow Action", nama, ignore_permissions=True, force=True)
	field = frappe.db.get_value("Custom Field", {"dt": DOCTYPE, "fieldname": "workflow_state"})
	if field:
		frappe.delete_doc("Custom Field", field, ignore_permissions=True, force=True)
	frappe.clear_cache(doctype=DOCTYPE)
