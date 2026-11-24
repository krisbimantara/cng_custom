"""Nomor lot (Batch) otomatis untuk Purchase Receipt dan Crushing.

* Purchase Receipt: setiap baris item ber-batch yang nomor lotnya kosong mendapat lot baru saat dokumen disimpan
  (masih draft), format ``S<YY>-#####`` dengan YY dari tanggal posting, mis. ``S26-00001``. Lot sudah ada sebelum
  submit, sehingga bisa ditulis di label dan dipilih di Quality Inspection.
* Crushing (Stock Entry Repack tipe Crushing): baris hasil tanpa nomor lot mendapat ``<lot sumber>-FL`` (Jenis
  Output Produk) atau ``<lot sumber>-RSD`` (Residu); bila nama itu sudah dipakai, ``-FL2``, ``-FL3``, dst.

Nomor yang diketik pengguna tidak ditimpa. Lot yang dibuat otomatis ditandai custom field ``cng_dibuat_oleh_doctype``
/ ``cng_dibuat_oleh`` = dokumen pembuatnya, dan dirapikan kembali:

* baris dihapus, item baris diganti, atau dokumen draft dihapus: lot otomatis yang tidak dipakai lagi dihapus, dan
  counter nomor dikembalikan bila lot itu nomor terakhir (nomor di tengah tetap bolong);
* dokumen di-cancel: ERPNext mengosongkan nomor lot di baris dokumen; lot otomatisnya dinonaktifkan (tidak bisa
  dihapus karena tercatat di ledger yang dibatalkan). Bila dokumen di-amend, lot yang sama dipakai dan diaktifkan
  lagi, sehingga nomor di label fisik tetap berlaku.

Lot hanya dihapus bila tidak dirujuk transaksi atau dokumen lain mana pun (ledger, bundle, Quality Inspection,
dokumen lain, atau Lot Induk batch lain).

Penanda sengaja bukan ``Batch.reference_doctype`` / ``reference_name`` (Dynamic Link): ERPNext ``on_trash``
(AccountsController.remove_serial_and_batch_bundle) menghapus batch dengan referensi itu tanpa ``force``, dan gagal
karena baris dokumen draft masih merujuk batch tersebut, sehingga draft tidak bisa dihapus sama sekali.
"""

import re
from collections import defaultdict

import frappe
from frappe.model.naming import make_autoname, revert_series_if_last
from frappe.utils import cstr, flt, getdate
from frappe.utils.caching import request_cache

from cng_custom.overrides.stock_entry import get_row_batches, is_crushing, source_rows, target_rows

AWALAN = "S"
DIGIT = 5
AKHIRAN = {"Produk": "FL", "Residu": "RSD"}
POLA_PENERIMAAN = re.compile(rf"^{AWALAN}\d{{2}}-\d{{{DIGIT}}}$")


# ---------------------------------------------------------------------------------------------------------
# doc_events


def purchase_receipt_before_validate(doc, method=None):
	if doc.is_return:
		return
	isi_lot_penerimaan(doc)
	hapus_lot_yatim(doc)


def stock_entry_before_validate(doc, method=None):
	if not is_crushing(doc):
		return
	isi_lot_crushing(doc)
	hapus_lot_yatim(doc)


def on_trash(doc, method=None):
	"""Dokumen draft dihapus: lot otomatisnya ikut dihapus (sebelum Frappe memeriksa link ke dokumen ini)."""
	hapus_lot_yatim(doc, semua=True)


def on_cancel(doc, method=None):
	for name in lot_otomatis(doc):
		if not saldo_lot(name):
			frappe.db.set_value("Batch", name, "disabled", 1)


# ---------------------------------------------------------------------------------------------------------
# Purchase Receipt


def series_penerimaan(posting_date):
	return f"{AWALAN}{getdate(posting_date).strftime('%y')}-.{'#' * DIGIT}"


def isi_lot_penerimaan(doc):
	cadangan = lot_amend(doc)
	for row in doc.items:
		if not (perlu_lot_baru(doc, row) or lot_salinan(doc, row)):
			continue
		name = ambil_cadangan(cadangan, row.item_code) or buat_lot(
			doc, row.item_code, nama_berseri(series_penerimaan(doc.posting_date or getdate()))
		)
		pasang_lot(row, name)


def lot_salinan(doc, row):
	"""PR baru hasil Duplicate membawa nomor lot otomatis PR lain (batch_no ikut tersalin): beri lot baru.

	Lot dari dokumen asal amend tidak termasuk (amend memang memakai lot yang sama).
	"""
	if not doc.is_new() or not row.get("batch_no") or row.get("serial_and_batch_bundle"):
		return False
	batch = frappe.db.get_value(
		"Batch", row.batch_no, ["cng_dibuat_oleh_doctype", "cng_dibuat_oleh"], as_dict=1
	)
	if not batch or batch.cng_dibuat_oleh_doctype != doc.doctype or not POLA_PENERIMAAN.match(row.batch_no):
		return False
	return batch.cng_dibuat_oleh not in rantai_amend(doc)


def rantai_amend(doc):
	rantai, asal = set(), doc.get("amended_from")
	while asal:
		rantai.add(asal)
		asal = frappe.db.get_value(doc.doctype, asal, "amended_from")
	return rantai


def nama_berseri(series):
	while True:
		name = make_autoname(series)
		if not frappe.db.exists("Batch", name):
			return name


# ---------------------------------------------------------------------------------------------------------
# Crushing


def isi_lot_crushing(doc):
	sumber = lot_sumber(doc)
	if not sumber:
		return
	cadangan = lot_amend(doc)
	dipakai = {row.batch_no for row in doc.items if row.get("batch_no")}
	for row in target_rows(doc):
		akhiran = AKHIRAN.get(frappe.get_cached_value("Item", row.item_code, "cng_jenis_output") or "")
		if not akhiran:
			continue
		awalan = f"{sumber}-{akhiran}"
		otomatis_lain = row.get("batch_no") and not cstr(row.batch_no).startswith(awalan)
		if not perlu_lot_baru(doc, row, otomatis_lain):
			continue
		name = ambil_cadangan(cadangan, row.item_code, awalan) or buat_lot(
			doc, row.item_code, nama_turunan(awalan, dipakai)
		)
		dipakai.add(name)
		pasang_lot(row, name)


def lot_sumber(doc):
	"""Batch sumber dengan qty terbesar (sama dengan aturan Lot Induk)."""
	qty = defaultdict(float)
	for row in source_rows(doc):
		for batch_no, q in get_row_batches(row):
			qty[batch_no] += abs(flt(q)) or flt(row.qty)
	return max(qty, key=qty.get) if qty else None


def nama_turunan(awalan, dipakai):
	nomor = 1
	while True:
		name = awalan if nomor == 1 else f"{awalan}{nomor}"
		if name not in dipakai and not frappe.db.exists("Batch", name):
			return name
		nomor += 1


# ---------------------------------------------------------------------------------------------------------
# Bersama


def perlu_lot_baru(doc, row, otomatis_lain=False):
	"""Baris ber-batch tanpa lot, atau dengan lot otomatis dokumen ini yang tidak cocok lagi (item / sumber berubah)."""
	if not row.item_code or row.get("serial_and_batch_bundle"):
		return False
	if not frappe.get_cached_value("Item", row.item_code, "has_batch_no"):
		return False
	if not row.get("batch_no"):
		return True
	batch = frappe.db.get_value(
		"Batch", row.batch_no, ["item", "cng_dibuat_oleh_doctype", "cng_dibuat_oleh"], as_dict=1
	)
	if not batch or batch.cng_dibuat_oleh_doctype != doc.doctype or batch.cng_dibuat_oleh != doc.name:
		return False  # lot diketik / dipilih pengguna
	return batch.item != row.item_code or otomatis_lain


def buat_lot(doc, item_code, name):
	batch = frappe.get_doc(
		{
			"doctype": "Batch",
			"batch_id": name,
			"item": item_code,
			"cng_dibuat_oleh_doctype": doc.doctype,
			"cng_dibuat_oleh": doc.name,
			"manufacturing_date": doc.get("posting_date") or getdate(),
		}
	)
	batch.insert(ignore_permissions=True)
	return batch.name


def pasang_lot(row, name):
	row.batch_no = name
	row.use_serial_batch_fields = 1


def lot_otomatis(doc):
	return frappe.get_all(
		"Batch", filters={"cng_dibuat_oleh_doctype": doc.doctype, "cng_dibuat_oleh": doc.name}, pluck="name"
	)


def lot_amend(doc):
	"""Lot otomatis dokumen asal amend yang kosong stoknya: {item: [lot]} untuk dipakai ulang."""
	cadangan = defaultdict(list)
	rantai = rantai_amend(doc)
	if not rantai:
		return cadangan
	dipakai = {row.batch_no for row in doc.items if row.get("batch_no")}
	for b in frappe.get_all(
		"Batch",
		filters={"cng_dibuat_oleh_doctype": doc.doctype, "cng_dibuat_oleh": ("in", list(rantai))},
		fields=["name", "item"],
		order_by="creation",
	):
		if b.name not in dipakai and not saldo_lot(b.name):
			cadangan[b.item].append(b.name)
	return cadangan


def ambil_cadangan(cadangan, item_code, awalan=None):
	for name in cadangan.get(item_code, []):
		if awalan is None or name.startswith(awalan):
			cadangan[item_code].remove(name)
			frappe.db.set_value("Batch", name, "disabled", 0)
			return name
	return None


def saldo_lot(name):
	return flt(
		frappe.db.sql(
			"""select sum(qty) from `tabSerial and Batch Entry`
			where batch_no = %s and docstatus = 1 and is_cancelled = 0""",
			name,
		)[0][0]
	)


def hapus_lot_yatim(doc, semua=False):
	"""Hapus lot otomatis dokumen ini yang tidak dipakai lagi di barisnya dan aman dihapus."""
	dipakai = set() if semua else {row.batch_no for row in doc.items if row.get("batch_no")}
	for name in lot_otomatis(doc):
		if name in dipakai or dirujuk_dokumen_lain(name, doc):
			continue
		frappe.delete_doc("Batch", name, ignore_permissions=True, force=True)
		if POLA_PENERIMAAN.match(name):
			revert_series_if_last(f"{name[:-DIGIT]}.{'#' * DIGIT}", name)


def dirujuk_dokumen_lain(name, doc):
	"""True bila lot dirujuk field Link ke Batch mana pun selain baris dokumen ini sendiri."""
	for dt, fieldname, istable in link_ke_batch():
		if istable:
			rows = frappe.get_all(dt, filters={fieldname: name}, fields=["parent", "parenttype"])
			if any(r.parent != doc.name or r.parenttype != doc.doctype for r in rows):
				return True
		else:
			filters = {fieldname: name}
			if dt == doc.doctype:
				filters["name"] = ("!=", doc.name)
			if frappe.db.exists(dt, filters):
				return True
	return False


@request_cache
def link_ke_batch():
	"""[(doctype, fieldname, istable)] semua field Link ke Batch (standar dan custom), tanpa doctype virtual/single."""
	hasil = []
	fields = frappe.get_all(
		"DocField", filters={"fieldtype": "Link", "options": "Batch"}, fields=["parent", "fieldname"]
	)
	fields += [
		frappe._dict(parent=f.dt, fieldname=f.fieldname)
		for f in frappe.get_all(
			"Custom Field", filters={"fieldtype": "Link", "options": "Batch"}, fields=["dt", "fieldname"]
		)
	]
	for f in fields:
		if not frappe.db.exists("DocType", f.parent):
			continue
		meta = frappe.get_meta(f.parent)
		if meta.issingle or meta.is_virtual:
			continue
		hasil.append((f.parent, f.fieldname, meta.istable))
	return hasil
