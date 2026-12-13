"""Detail kontainer ekspor (child table CNG Container Detail) di Delivery Note dan Sales Invoice.

Field barangnya bernama `barang`, bukan `item_code`: controller transaksi ERPNext (cscript.item_code) dipanggil
untuk field bernama item_code di tabel anak mana pun, lalu menjalankan process_item_selection pada baris kontainer."""

import frappe
from frappe import _
from frappe.utils import flt

KOLOM = ("container_no", "seal_no", "barang", "item_name", "hs_code", "packages", "package_type",
	"net_weight", "gross_weight", "vgm")
UOM_KG = ("Kg", "Kilogram", "KGM")


def before_validate(doc, method=None):
	kosongkan_untuk_retur(doc)
	if doc.doctype == "Sales Invoice":
		salin_dari_delivery_note(doc)
	isi_barang_tunggal(doc)


def validate(doc, method=None):
	cek_berat(doc)


def kosongkan_untuk_retur(doc):
	"""DN retur dan Credit Note baru ikut membawa kontainer dokumen asal (make_return_doc menyalin semua tabel).
	Barang retur tidak dikirim dengan kontainer itu, dan NW-nya memicu peringatan Cek Detail Kontainer
	terhadap qty minus, jadi tabelnya dikosongkan saat dokumen retur pertama kali disimpan."""
	if doc.is_new() and doc.get("is_return"):
		doc.set("cng_kontainer", [])


def salin_dari_delivery_note(doc):
	"""Field Table tidak ikut dipetakan get_mapped_doc, jadi SI baru dari DN mengambil kontainer DN saat disimpan."""
	if not doc.is_new() or doc.get("is_return") or doc.get("cng_kontainer"):
		return
	delivery_notes = list(dict.fromkeys(d.delivery_note for d in doc.items if d.get("delivery_note")))
	for dn in delivery_notes:
		for row in frappe.get_all(
			"CNG Container Detail",
			filters={"parenttype": "Delivery Note", "parent": dn, "parentfield": "cng_kontainer"},
			fields=list(KOLOM),
			order_by="idx",
		):
			doc.append("cng_kontainer", row)


def isi_barang_tunggal(doc):
	"""Dokumen dengan satu barang: baris kontainer tanpa barang diisi barang itu (beserta HS Code-nya)."""
	barang = {d.item_code for d in doc.items if d.item_code}
	if len(barang) != 1:
		return
	item_code = barang.pop()
	for row in doc.get("cng_kontainer") or []:
		if not row.barang:
			row.barang = item_code
			row.item_name = frappe.db.get_value("Item", item_code, "item_name")
		if not row.hs_code and row.barang:
			row.hs_code = frappe.db.get_value("Item", row.barang, "customs_tariff_number")


def cek_berat(doc):
	"""Peringatan (tidak memblokir): total NW kontainer vs qty barang ber-UOM Kg, dan urutan NW ≤ GW ≤ VGM."""
	rows = doc.get("cng_kontainer") or []
	if not rows:
		return
	pesan = []
	for row in rows:
		nw, gw, vgm = flt(row.net_weight), flt(row.gross_weight), flt(row.vgm)
		if (gw and nw > gw) or (vgm and gw > vgm):
			pesan.append(_("Kontainer {0}: berat harus NW ≤ GW ≤ VGM.").format(row.container_no))

	if all(d.stock_uom in UOM_KG for d in doc.items):
		total_nw = sum(flt(r.net_weight) for r in rows)
		total_qty = sum(flt(d.stock_qty) for d in doc.items)
		if total_nw and abs(total_nw - total_qty) > 0.001:
			pesan.append(
				_("Total NW kontainer {0} Kg tidak sama dengan total qty barang {1} Kg.").format(
					frappe.format(total_nw, {"fieldtype": "Float"}), frappe.format(total_qty, {"fieldtype": "Float"})
				)
			)
	if pesan:
		frappe.msgprint("<br>".join(pesan), title=_("Cek Detail Kontainer"), indicator="orange")
