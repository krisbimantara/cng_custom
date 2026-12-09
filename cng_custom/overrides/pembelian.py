"""Dokumen pembelian: item lain-lain 100000 ("*", non-stok) wajib diberi Keterangan Barang per baris.

Custom field ``cng_keterangan_item`` (fixture) muncul dan wajib di form hanya untuk item ITEM_LAIN
(depends_on / mandatory_depends_on). Frappe tidak memeriksa mandatory_depends_on di server, jadi validasi di sini
juga menahan dokumen yang dibuat lewat import/API. Field bernama sama di semua tabel item, sehingga terbawa saat
PO dibuat dari Material Request / Supplier Quotation dan PR/PI dibuat dari PO.

Baris barang non-stok yang bukan aset dikosongkan gudangnya (Warehouse / Rejected Warehouse). ERPNext mengisinya
dari Default Warehouse Company walau tidak berpengaruh ke stok maupun jurnal; isian itu hanya membingungkan.
Dijalankan di validate hook (setelah validate ERPNext, yang mengisi ulang gudang yang kosong).

Saat dicetak (semua print format, termasuk PDF/email), Item Name baris item ITEM_LAIN diganti Keterangan Barang.
Format "Standard" tidak mencetak Item Name (print_hide bawaan), jadi di sana keterangan tampil lewat kolom
Keterangan Barang sendiri.
"""

import frappe
from frappe import _
from frappe.utils import strip_html

ITEM_LAIN = "100000"
FIELD = "cng_keterangan_item"
DOCTYPES = ["Material Request", "Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice"]
GUDANG = ("warehouse", "rejected_warehouse")


def validate(doc, method=None):
	kosongkan_gudang_non_stok(doc)
	validate_keterangan_item(doc)


def kosongkan_gudang_non_stok(doc):
	for d in doc.get("items"):
		if not d.item_code:
			continue
		item = frappe.get_cached_value("Item", d.item_code, ["is_stock_item", "is_fixed_asset"], as_dict=True)
		if not item or item.is_stock_item or item.is_fixed_asset:
			continue
		for f in GUDANG:
			if d.meta.has_field(f) and d.get(f):
				d.set(f, None)


def validate_keterangan_item(doc, method=None):
	kosong = [str(d.idx) for d in doc.get("items") if d.item_code == ITEM_LAIN and not (d.get(FIELD) or "").strip()]
	if kosong:
		frappe.throw(
			_("Keterangan Barang wajib diisi untuk item {0} (baris {1}): jelaskan barang/jasa yang dibeli.").format(
				ITEM_LAIN, ", ".join(kosong)
			),
			title=_("Keterangan Barang Kosong"),
		)


def before_print(doc, method=None, *args, **kwargs):
	"""Cetakan: Item Name item ITEM_LAIN = Keterangan Barang. Hanya di memori; dokumen tidak disimpan."""
	for d in doc.get("items"):
		ket = (d.get(FIELD) or "").strip()
		if d.item_code != ITEM_LAIN or not ket:
			continue
		# Deskripsi bawaan item ("*") dikosongkan supaya tidak tercetak; deskripsi yang diisi user tetap tampil.
		if strip_html(d.description or "").strip() in (d.item_name, ITEM_LAIN):
			d.description = ""
		d.item_name = ket
