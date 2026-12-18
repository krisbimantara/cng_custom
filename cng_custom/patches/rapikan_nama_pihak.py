"""Rapikan nama Customer dan Supplier yang sudah ada (keputusan 17 Des 2026).

Aturannya sama dengan pihak baru (overrides/nama_pihak.py): "PT. ABC JAYA" → "PT Abc Jaya". Karena ID diambil
dari nama, ID ikut di-rename lewat frappe.rename_doc (semua link ikut pindah). Akhiran pembeda hasil import
Accurate di ID (" - SGD", " - C.00074", " - V.00078") dipertahankan; Customer/Supplier Name tetap tanpa akhiran.

Bila nama rapi sudah dipakai record lain (mis. "PT. ANUGERAH SUKSES METALINDO" vs "PT Anugerah Sukses
Metalindo"), yang belum rapi dianggap duplikat dan dihapus beserta alamat/kontak miliknya, asalkan belum
dipakai transaksi apa pun. Yang sudah dipakai dilewati dan dilaporkan untuk dirapikan manual (Rename → Merge).

Idempotent: record yang sudah rapi dilewati.
"""

import re

import frappe
from frappe.utils.global_search import rebuild_for_doctype

from cng_custom.overrides.nama_pihak import FIELD_NAMA, rapikan_nama

AKHIRAN = re.compile(r" - ([A-Z]{3}|[CV]\.\d+)$")


def nama_baru(name):
	m = AKHIRAN.search(name)
	return rapikan_nama(name[: m.start()]) + m.group(0) if m else rapikan_nama(name)


def execute():
	for doctype, field in FIELD_NAMA.items():
		rapikan(doctype, field)


def rapikan(doctype, field):
	diganti, dihapus, dilewati = 0, [], []
	for r in frappe.get_all(doctype, fields=["name", field], order_by="creation"):
		baru, judul = nama_baru(r.name), rapikan_nama(r.get(field))
		if baru == r.name and judul == r.get(field):
			continue

		# Kolasi MariaDB tidak membedakan huruf besar/kecil: "ALVIN" → "Alvin" bukan bentrok.
		pemilik = frappe.db.get_value(doctype, baru, "name")
		if pemilik and pemilik != r.name:
			if hapus_duplikat(doctype, r.name):
				dihapus.append(f"{r.name} (sudah ada {pemilik})")
			else:
				dilewati.append(f"{r.name} → {pemilik}")
			continue

		if baru != r.name:
			frappe.rename_doc(doctype, r.name, baru, force=True, show_alert=False, rebuild_search=False)
		# after_rename ERPNext mengisi Customer/Supplier Name dengan ID baru (termasuk akhiran): kembalikan.
		frappe.db.set_value(doctype, baru, field, judul, update_modified=False)
		diganti += 1

	if diganti or dihapus:
		rebuild_for_doctype(doctype)
	print(f"{doctype}: {diganti} dirapikan, {len(dihapus)} duplikat dihapus, {len(dilewati)} dilewati")
	for d in dihapus:
		print(f"  dihapus: {d}")
	for d in dilewati:
		print(f"  DILEWATI (sudah dipakai transaksi, gabungkan manual): {d}")


def hapus_duplikat(doctype, name):
	frappe.db.savepoint("hapus_duplikat_pihak")
	try:
		# on_trash ERPNext ikut menghapus Address/Contact yang hanya tertaut ke pihak ini.
		frappe.delete_doc(doctype, name, ignore_permissions=True)
		return True
	except frappe.LinkExistsError:
		frappe.db.rollback(save_point="hapus_duplikat_pihak")
		return False
