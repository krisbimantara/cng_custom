"""Master Employee dikelola Accounts (keputusan 21 Des 2026).

CNG tidak memakai HRMS. Kasbon karyawan dan gaji dicatat lewat Journal Entry dengan Party Type Employee (akun
110319 Piutang Karyawan, laporan Advance Karyawan), jadi staf Accounts yang membuat dan merawat data karyawan.
Standar ERPNext hanya memberi Accounts User/Manager hak Select (memilih karyawan di kolom Party), bukan Read, sehingga
menu Employee di sidebar Accounts tidak bisa dibuka. Di sini:

- Accounts Manager: baca, ubah, buat (tanpa hapus).
- Accounts User: baca saja.

Dipakai oleh initial_config (step_karyawan) dan patch pasang_hak_employee. Idempoten.
"""

import frappe
from frappe.permissions import add_permission, setup_custom_perms, update_permission_property

DOCTYPE = "Employee"
# role -> hak (permlevel 0) yang harus aktif
HAK = {
	"Accounts Manager": ("select", "read", "write", "create", "report", "print"),
	"Accounts User": ("select", "read", "report", "print"),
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


def pasang():
	# Custom DocPerm pertama untuk doctype ini menyalin hak standar dulu (HR User/Manager, Employee tetap ada).
	setup_custom_perms(DOCTYPE)
	for role, hak in HAK.items():
		if not _baris(role):
			add_permission(DOCTYPE, role, 0)
		for h in hak:
			update_permission_property(DOCTYPE, role, 0, h, 1, validate=False)
	frappe.clear_cache(doctype=DOCTYPE)
