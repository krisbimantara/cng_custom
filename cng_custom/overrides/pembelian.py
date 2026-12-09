"""Dokumen pembelian: item lain-lain 100000 ("*", non-stok) wajib diberi Keterangan Barang per baris.

Custom field ``cng_keterangan_item`` (fixture) muncul dan wajib di form hanya untuk item ITEM_LAIN
(depends_on / mandatory_depends_on). Frappe tidak memeriksa mandatory_depends_on di server, jadi validasi di sini
juga menahan dokumen yang dibuat lewat import/API. Field bernama sama di semua tabel item, sehingga terbawa saat
PO dibuat dari Material Request / Supplier Quotation dan PR/PI dibuat dari PO.
"""

import frappe
from frappe import _

ITEM_LAIN = "100000"
FIELD = "cng_keterangan_item"
DOCTYPES = ["Material Request", "Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice"]


def validate_keterangan_item(doc, method=None):
	kosong = [str(d.idx) for d in doc.get("items") if d.item_code == ITEM_LAIN and not (d.get(FIELD) or "").strip()]
	if kosong:
		frappe.throw(
			_("Keterangan Barang wajib diisi untuk item {0} (baris {1}): jelaskan barang/jasa yang dibeli.").format(
				ITEM_LAIN, ", ".join(kosong)
			),
			title=_("Keterangan Barang Kosong"),
		)
