"""Penomoran CNG.

1. Item: Item Code yang dikosongkan diisi otomatis dengan kode 6 digit berikutnya (kode Accurate 100001 dst.).
   Kode yang diisi manual (mis. import_barang dari Accurate) tetap dipakai apa adanya.
2. Dokumen transaksi: seri <AWALAN>-<BULAN>-<TAHUN>-#### yang kembali ke 0001 tiap bulan. Bulan dan tahun diambil
   dari tanggal dokumen (Posting Date / Transaction Date), bukan tanggal input, jadi transaksi Desember yang baru
   diinput di Januari tetap bernomor Desember. Nomor ditetapkan saat Save pertama.
"""

import frappe
from frappe.utils import getdate, nowdate

# Modul ini juga diimpor hooks.py (daftar SERI), jadi impor berat ditaruh di dalam fungsi.

# Doctype -> (awalan biasa, awalan retur). Urutan opsi: seri biasa dulu (jadi default), lalu seri retur.
SERI = {
	"Material Request": ("MAT-MR-", None),
	"Request for Quotation": ("PUR-RFQ-", None),
	"Supplier Quotation": ("PUR-SQTN-", None),
	"Purchase Order": ("PUR-ORD-", None),
	"Purchase Receipt": ("MAT-PRE-", "MAT-PR-RET-"),
	"Purchase Invoice": ("ACC-PINV-", "ACC-PINV-RET-"),
	"Landed Cost Voucher": ("MAT-LCV-", None),
	"Quotation": ("SAL-QTN-", None),
	"Sales Order": ("SAL-ORD-", None),
	"Delivery Note": ("MAT-DN-", "MAT-DN-RET-"),
	"Sales Invoice": ("ACC-SINV-", "ACC-SINV-RET-"),
	"Payment Entry": ("ACC-PAY-", None),
	"Journal Entry": ("ACC-JV-", None),
	"Stock Entry": ("MAT-STE-", None),
	"Stock Reconciliation": ("MAT-RECO-", None),
	"Quality Inspection": ("MAT-QA-", None),
	"Asset": ("ACC-ASS-", None),
}

# Field tanggal dokumen, dicek berurutan.
FIELD_TANGGAL = ("posting_date", "transaction_date", "report_date", "purchase_date")

KUNCI_ITEM = "CNG-ITEM-KODE"  # baris tabSeries penghitung Item Code


def seri(awalan):
	return f"{awalan}.BLN.-.THN.-.####"


def opsi_seri(doctype):
	return "\n".join(seri(a) for a in SERI[doctype] if a)


# ------------------------------------------------------------------ variabel seri (hook naming_series_variables)
def _tanggal(doc):
	for field in FIELD_TANGGAL:
		if doc and doc.get(field):
			return getdate(doc.get(field))
	return getdate(nowdate())


def bulan(doc, part):
	return _tanggal(doc).strftime("%m")


def tahun(doc, part):
	return _tanggal(doc).strftime("%Y")


# ------------------------------------------------------------------ before_insert dokumen transaksi
def pilih_seri(doc, method=None):
	"""Seri retur untuk dokumen retur, seri biasa untuk lainnya.

	Juga menormalkan seri lama (.YYYY.-) yang terbawa saat Duplicate atau mapping dari dokumen lama.
	"""
	if doc.doctype not in SERI or doc.get("amended_from"):
		return
	biasa, retur = SERI[doc.doctype]
	doc.naming_series = seri(retur if retur and doc.get("is_return") else biasa)


# ------------------------------------------------------------------ Item Code otomatis
def item_before_insert(doc, method=None):
	if (doc.item_code or "").strip() or doc.variant_of:
		return
	if frappe.db.get_default("item_naming_by") == "Naming Series":
		return  # mode bawaan ERPNext yang mengisi kode sendiri
	doc.item_code = kode_item_berikutnya()


def kode_item_berikutnya():
	"""Kode 6 digit terbesar + 1. Penghitung di tabSeries mengunci baris (FOR UPDATE di getseries) agar dua
	simpan bersamaan tidak mendapat kode sama, dan disamakan dulu dengan kode terbesar yang ada (kode dari import
	Accurate atau yang diisi manual)."""
	terbesar = frappe.db.sql(
		"select max(cast(name as unsigned)) from `tabItem` where name regexp '^[0-9]{6}$'"
	)[0][0]
	frappe.db.sql(
		"""insert into `tabSeries` (name, current) values (%s, %s)
		on duplicate key update current = greatest(current, values(current))""",
		(KUNCI_ITEM, int(terbesar or 100000)),
	)
	from frappe.model.naming import getseries

	return getseries(KUNCI_ITEM, 6)
