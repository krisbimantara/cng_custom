"""DP lewat Payment Request (keputusan 11 Des 2026).

Purchase mengajukan DP dengan Payment Request dari PO; Accounts membayarnya lewat Create Payment Entry di
Payment Request itu (Manual Book Bab 3 bagian 3.3). Dua hal yang dibutuhkan:

- Accounts Settings "Fetch Payment Schedule in Payment Request" dimatikan. Bila aktif, Payment Request terisi
  baris Payment Reference sebesar seluruh jadwal bayar PO (100%) dan Amount terkunci, sehingga nominal DP tidak
  bisa diisi dari layar.
- Role Purchase User (DP ke supplier) dan Sales User (DP dari customer) boleh membuat, men-Submit, dan membatalkan
  Payment Request. Standarnya hanya Accounts User (tanpa submit) dan Accounts Manager.

DP dari customer: Sales mengajukan Payment Request dari Sales Order, Accounts membayarnya lewat tombol Create Payment
Entry (ditambahkan public/js/payment_request.js). Email ke customer dimatikan di overrides/payment_request.py.

Dipakai oleh initial_config (step_payment_request) dan patch pasang_payment_request_dp. Idempoten.
"""

import frappe
from frappe.permissions import add_permission, setup_custom_perms, update_permission_property

DOCTYPE = "Payment Request"
SETTING = ("Accounts Settings", "fetch_payment_schedule_in_payment_request", 0)
# role -> hak (permlevel 0) yang harus aktif
HAK = {
	"Purchase User": ("read", "write", "create", "submit", "cancel", "print"),
	"Sales User": ("read", "write", "create", "submit", "cancel", "print"),
}


def _baris(role):
	return frappe.db.get_value(
		"Custom DocPerm", {"parent": DOCTYPE, "role": role, "permlevel": 0}, ["name", *HAK[role]], as_dict=True
	)


def kurang():
	"""[(role, [hak yang belum aktif])] — kosong bila semua sudah terpasang."""
	hasil = []
	for role, hak in HAK.items():
		baris = _baris(role)
		belum = [h for h in hak if not (baris and baris.get(h))]
		if belum:
			hasil.append((role, belum))
	return hasil


def pasang_hak():
	for role, hak in HAK.items():
		# Custom DocPerm pertama untuk doctype ini menyalin hak standar dulu (Accounts User/Manager tetap ada).
		setup_custom_perms(DOCTYPE)
		if not _baris(role):
			add_permission(DOCTYPE, role, 0)
		for h in hak:
			update_permission_property(DOCTYPE, role, 0, h, 1, validate=False)
	frappe.clear_cache(doctype=DOCTYPE)


def pasang_setting():
	doctype, field, nilai = SETTING
	frappe.db.set_single_value(doctype, field, nilai)


def pasang():
	pasang_setting()
	pasang_hak()
