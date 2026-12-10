"""Dokumen pembelian: baris barang non-stok yang bukan aset dikosongkan gudangnya (Warehouse / Rejected Warehouse).

ERPNext mengisinya dari Default Warehouse Company walau tidak berpengaruh ke stok maupun jurnal; isian itu hanya
membingungkan. Dijalankan di validate hook (setelah validate ERPNext, yang mengisi ulang gudang yang kosong).

Fitur Keterangan Barang untuk item 100000 dihapus 10 Des 2026 (patch hapus_keterangan_item); pembelian barang/jasa
lain-lain kembali memakai perilaku bawaan ERPNext.
"""

import frappe

DOCTYPES = ["Material Request", "Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice"]
GUDANG = ("warehouse", "rejected_warehouse")


def validate(doc, method=None):
	kosongkan_gudang_non_stok(doc)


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
