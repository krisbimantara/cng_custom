"""Clean up data left by the removed Tiket Timbang / Proses Lot / Sortir features.

Removing fixtures and code does not remove what is already in the database. Idempotent:
every step checks first. Stock Entries, Batches, BOMs, Items and the Purchase Receipts made
from Tiket Timbang are never touched.

Read-only preview:
    bench --site <site> execute cng_custom.patches.remove_tiket_timbang_and_proses_lot.preview
"""

import frappe

CUSTOM_FIELDS = (
	"Purchase Receipt-cng_tiket_timbang",
	"Item-cng_faktor_alokasi",
	"Stock Entry-cng_batch_sumber",
)
TIKET_TIMBANG = "Tiket Timbang"
SORTIR = "Sortir"


def execute():
	for name in CUSTOM_FIELDS:
		if frappe.db.exists("Custom Field", name):
			frappe.delete_doc("Custom Field", name, force=True, ignore_permissions=True)
			log(f"Custom Field {name} dihapus")
		else:
			log(f"Custom Field {name} tidak ada, dilewati")

	remove_tiket_timbang()
	remove_sortir()


def remove_tiket_timbang():
	"""Tiket Timbang documents, their comments/versions, the DocType record and its table."""
	# Raw SQL: after a migrate without this patch Frappe already reaped the orphaned DocType record,
	# so the table can outlive its meta and frappe.get_all() no longer works on it.
	table_exists = frappe.db.table_exists(TIKET_TIMBANG)
	if table_exists:
		names = get_tiket_names()
		if names:
			frappe.db.sql(f"delete from `tab{TIKET_TIMBANG}`")
		log(f"{len(names)} dokumen Tiket Timbang dihapus: {', '.join(names) or '-'}")

	comments = frappe.db.count("Comment", {"reference_doctype": TIKET_TIMBANG})
	versions = frappe.db.count("Version", {"ref_doctype": TIKET_TIMBANG})
	if comments or versions:
		frappe.db.delete("Comment", {"reference_doctype": TIKET_TIMBANG})
		frappe.db.delete("Version", {"ref_doctype": TIKET_TIMBANG})
		log(f"{comments} Comment dan {versions} Version milik Tiket Timbang dihapus")

	if frappe.db.exists("DocType", TIKET_TIMBANG):
		frappe.delete_doc("DocType", TIKET_TIMBANG, force=True, ignore_missing=True, ignore_permissions=True)
		log("DocType Tiket Timbang dihapus")
	else:
		log("DocType Tiket Timbang tidak ada, dilewati")

	if frappe.db.table_exists(TIKET_TIMBANG):
		frappe.db.sql_ddl(f"drop table if exists `tab{TIKET_TIMBANG}`")
		log("Tabel tabTiket Timbang di-drop")
	elif not table_exists:
		log("Tabel tabTiket Timbang tidak ada, dilewati")


def remove_sortir():
	if not frappe.db.exists("Stock Entry Type", SORTIR):
		log("Stock Entry Type Sortir tidak ada, dilewati")
		return
	used = frappe.get_all("Stock Entry", filters={"stock_entry_type": SORTIR}, pluck="name")
	if used:
		log(
			f"Stock Entry Type Sortir TIDAK dihapus: dipakai {len(used)} Stock Entry "
			f"({', '.join(used[:10])}{' ...' if len(used) > 10 else ''})"
		)
		return
	frappe.delete_doc("Stock Entry Type", SORTIR, force=True, ignore_permissions=True)
	log("Stock Entry Type Sortir dihapus")


def preview():
	"""Print what execute() would remove, without writing anything."""
	print(f"Site: {frappe.local.site}")
	for name in CUSTOM_FIELDS:
		print(f"Custom Field {name}: {'akan dihapus' if frappe.db.exists('Custom Field', name) else 'tidak ada'}")

	if frappe.db.table_exists(TIKET_TIMBANG):
		rows = frappe.db.sql(
			f"select name, docstatus, purchase_receipt from `tab{TIKET_TIMBANG}` order by name", as_dict=True
		)
		print(f"Dokumen Tiket Timbang yang akan dihapus: {len(rows)}")
		for n in rows:
			print(f"  {n.name} (docstatus {n.docstatus}, PR {n.purchase_receipt or '-'}; PR tidak disentuh)")
		print("Tabel tabTiket Timbang: akan di-drop")
	else:
		print("Tabel tabTiket Timbang: tidak ada")
	comments = frappe.db.count("Comment", {"reference_doctype": TIKET_TIMBANG})
	versions = frappe.db.count("Version", {"ref_doctype": TIKET_TIMBANG})
	print(f"Comment / Version milik Tiket Timbang yang akan dihapus: {comments} / {versions}")
	print(f"DocType Tiket Timbang: {'akan dihapus' if frappe.db.exists('DocType', TIKET_TIMBANG) else 'tidak ada'}")

	if frappe.db.exists("Stock Entry Type", SORTIR):
		used = frappe.db.count("Stock Entry", {"stock_entry_type": SORTIR})
		print(f"Stock Entry Type Sortir: {'akan dihapus' if not used else f'dibiarkan (dipakai {used} Stock Entry)'}")
	else:
		print("Stock Entry Type Sortir: tidak ada")


def get_tiket_names():
	return [r[0] for r in frappe.db.sql(f"select name from `tab{TIKET_TIMBANG}` order by name")]


def log(msg):
	print(f"[cng_custom cleanup] {msg}")
