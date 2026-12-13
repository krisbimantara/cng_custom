import frappe
from frappe.model.utils.rename_field import rename_field


def execute():
	"""CNG Container Detail: item_code -> barang (item_code memicu cscript.item_code ERPNext di tabel anak)."""
	if frappe.db.has_column("CNG Container Detail", "item_code"):
		rename_field("CNG Container Detail", "item_code", "barang")
