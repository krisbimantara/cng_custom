"""Detail kontainer ekspor (child table CNG Container Detail) di Delivery Note dan Sales Invoice.

Satu baris = satu barang di satu kontainer. Kontainer berisi beberapa barang ditulis beberapa baris dengan
No. Kontainer yang sama; No. Segel dan VGM milik kontainer, cukup diisi di salah satu barisnya lalu disalin ke
baris lain kontainer itu saat disimpan.

Nilai FOB per baris (dicetak di Invoice dan Packing List) = NW × (harga bersih per Kg barang itu − Ongkos Laut per Kg). Ongkos laut
hanya dipotong untuk Incoterm yang harganya sudah termasuk ongkos angkut (CFR/CNF, CIF, CPT, ...). Baris dengan
FOB Manual dicentang tidak dihitung ulang.

Field barangnya bernama `barang`, bukan `item_code`: controller transaksi ERPNext (cscript.item_code) dipanggil
untuk field bernama item_code di tabel anak mana pun, lalu menjalankan process_item_selection pada baris kontainer."""

import re
from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt

KOLOM = ("container_no", "seal_no", "barang", "item_name", "hs_code", "packages", "package_type",
	"net_weight", "gross_weight", "vgm", "fob", "fob_manual")
UOM_KG = ("Kg", "Kilogram", "KGM")
MILIK_KONTAINER = ("seal_no", "vgm")
# Incoterm yang harganya sudah termasuk ongkos angkut sampai tujuan (sama dengan depends_on field cng_ongkos_laut_per_kg).
INCOTERM_DENGAN_ONGKOS = ("CPT", "CIP", "CFR", "CIF", "DAP", "DPU", "DDP")


def before_validate(doc, method=None):
	kosongkan_untuk_retur(doc)
	if doc.doctype == "Sales Invoice":
		salin_dari_delivery_note(doc)
	rapikan(doc)


def validate(doc, method=None):
	"""Setelah controller ERPNext menghitung net_amount, jadi FOB memakai harga terbaru."""
	periksa(doc)


def before_update_after_submit(doc, method=None):
	"""Tab Kontainer dan Ongkos Laut boleh diubah setelah Submit (allow_on_submit); aturan yang sama tetap berlaku."""
	rapikan(doc)
	periksa(doc)


def periksa(doc):
	cek_barang(doc)
	hitung_fob(doc)
	pesan = cek_berat(doc) + cek_fob(doc)
	if pesan:
		frappe.msgprint("<br>".join(pesan), title=_("Cek Detail Kontainer"), indicator="orange")


def rapikan(doc):
	rapikan_no_kontainer(doc)
	isi_barang_tunggal(doc)
	samakan_per_kontainer(doc)


def kosongkan_untuk_retur(doc):
	"""Dokumen retur baru (DN retur, Credit Note, PR retur, Debit Note) ikut membawa kontainer dokumen asal
	(make_return_doc menyalin semua tabel). Barang retur tidak dikirim/diterima dengan kontainer itu, dan di DN/SI
	NW-nya memicu peringatan Cek Detail Kontainer terhadap qty minus, jadi tabelnya dikosongkan saat dokumen retur
	pertama kali disimpan."""
	if doc.is_new() and doc.get("is_return"):
		doc.set("cng_kontainer", [])


def salin_dari_delivery_note(doc):
	"""SI baru dari DN membawa kontainer DN. Make → Sales Invoice (get_mapped_doc) sudah menyalin tabel yang
	fieldname-nya sama; bila tabelnya masih kosong (mis. item ditambahkan lewat jalur lain), diambil dari DN saat disimpan.
	Baris barang yang tidak ikut ditagih di SI ini (tagihan sebagian) dibuang, supaya cek_barang tidak memblokir."""
	if not doc.is_new() or doc.get("is_return"):
		return
	barang_si = {d.item_code for d in doc.items if d.item_code}
	if not doc.get("cng_kontainer"):
		delivery_notes = list(dict.fromkeys(d.delivery_note for d in doc.items if d.get("delivery_note")))
		for dn in delivery_notes:
			for row in frappe.get_all(
				"CNG Container Detail",
				filters={"parenttype": "Delivery Note", "parent": dn, "parentfield": "cng_kontainer"},
				fields=list(KOLOM),
				order_by="idx",
			):
				doc.append("cng_kontainer", row)
	rows = [r for r in doc.get("cng_kontainer") or [] if not r.barang or r.barang in barang_si]
	if len(rows) != len(doc.get("cng_kontainer") or []):
		doc.set("cng_kontainer", rows)
		for i, row in enumerate(doc.cng_kontainer, 1):
			row.idx = i


def penerimaan(doc, method=None):
	"""Purchase Receipt dan Purchase Invoice: tab Kontainer (CNG Kontainer Penerimaan) hanya No. Kontainer dan
	No. Segel. PI dari PR membawa kontainer PR (Create → Purchase Invoice dan Get Items From menyalin tabel yang
	fieldname-nya sama). Dipasang di before_validate dan before_update_after_submit (boleh diubah setelah Submit)."""
	kosongkan_untuk_retur(doc)
	if doc.doctype == "Purchase Invoice":
		salin_dari_purchase_receipt(doc)
	rapikan_no_kontainer(doc)
	buang_kontainer_ganda(doc)


def salin_dari_purchase_receipt(doc):
	"""PI baru yang itemnya dari PR tetapi tabel kontainernya kosong (mis. item ditambahkan lewat jalur lain):
	kontainer diambil dari PR saat disimpan."""
	if not doc.is_new() or doc.get("is_return") or doc.get("cng_kontainer"):
		return
	for pr in dict.fromkeys(d.purchase_receipt for d in doc.items if d.get("purchase_receipt")):
		for row in frappe.get_all(
			"CNG Kontainer Penerimaan",
			filters={"parenttype": "Purchase Receipt", "parent": pr, "parentfield": "cng_kontainer"},
			fields=["container_no", "seal_no"],
			order_by="idx",
		):
			doc.append("cng_kontainer", row)


def buang_kontainer_ganda(doc):
	"""Baris kontainer kembar (No. Kontainer dan No. Segel sama) dibuang, mis. PR yang sama diambil dua kali
	lewat Get Items From."""
	rows = doc.get("cng_kontainer") or []
	unik, terlihat = [], set()
	for row in rows:
		kunci = (row.container_no, row.seal_no or "")
		if kunci not in terlihat:
			terlihat.add(kunci)
			unik.append(row)
	if len(unik) < len(rows):
		doc.set("cng_kontainer", unik)
		for i, row in enumerate(unik, 1):
			row.idx = i


def rapikan_no_kontainer(doc):
	"""No. kontainer ISO 6346 ditulis huruf besar tanpa spasi (TCLU 123456 7 → TCLU1234567), supaya baris
	kontainer yang sama dikenali sebagai satu kontainer."""
	for row in doc.get("cng_kontainer") or []:
		row.container_no = re.sub(r"\s+", "", row.container_no or "").upper()
		row.seal_no = (row.seal_no or "").strip()


def isi_barang_tunggal(doc):
	"""Dokumen dengan satu barang: baris kontainer tanpa barang diisi barang itu (beserta HS Code-nya)."""
	barang = {d.item_code for d in doc.items if d.item_code}
	item_code = barang.pop() if len(barang) == 1 else None
	for row in doc.get("cng_kontainer") or []:
		if not row.barang and item_code:
			row.barang = item_code
			row.item_name = frappe.db.get_value("Item", item_code, "item_name")
		if not row.hs_code and row.barang:
			row.hs_code = frappe.db.get_value("Item", row.barang, "customs_tariff_number")


def per_kontainer(doc):
	"""{No. Kontainer: [baris, ...]} dengan urutan kemunculan pertama."""
	grup = {}
	for row in doc.get("cng_kontainer") or []:
		grup.setdefault(row.container_no, []).append(row)
	return grup


def nilai_kontainer(rows, field):
	"""Nilai berbeda (tidak kosong) dari field milik kontainer di baris-baris satu kontainer."""
	if field == "vgm":
		return list(dict.fromkeys(flt(r.vgm) for r in rows if flt(r.vgm)))
	return list(dict.fromkeys(r.get(field) for r in rows if r.get(field)))


def samakan_per_kontainer(doc):
	"""No. Segel dan VGM diisi di satu baris kontainer → disalin ke baris lain kontainer yang sama.
	Bila barisnya berisi nilai berbeda, tidak diubah; cek_berat memberi peringatan."""
	for rows in per_kontainer(doc).values():
		if len(rows) < 2:
			continue
		for field in MILIK_KONTAINER:
			nilai = nilai_kontainer(rows, field)
			if len(nilai) == 1:
				for row in rows:
					row.set(field, nilai[0])


def cek_barang(doc):
	"""Wajib (memblokir): dokumen berisi lebih dari satu barang → setiap baris kontainer menyebut barangnya,
	dan barang itu ada di tabel Items."""
	rows = doc.get("cng_kontainer") or []
	if not rows:
		return
	barang_dok = {d.item_code for d in doc.items if d.item_code}
	pesan = []
	for row in rows:
		if not row.barang:
			pesan.append(_("Baris {0} ({1}): isi kolom Barang, karena dokumen berisi lebih dari satu barang.").format(
				row.idx, row.container_no))
		elif row.barang not in barang_dok:
			pesan.append(_("Baris {0} ({1}): barang {2} tidak ada di tabel Items.").format(
				row.idx, row.container_no, row.barang))
	if pesan:
		frappe.throw("<br>".join(pesan), title=_("Detail Kontainer"))


def ongkos_per_kg(doc):
	if doc.get("incoterm") in INCOTERM_DENGAN_ONGKOS:
		return flt(doc.get("cng_ongkos_laut_per_kg"))
	return 0.0


def harga_per_kg(doc):
	"""{barang: harga bersih per Kg} = total net_amount / total stock_qty baris barang itu (setelah diskon), hanya
	untuk barang bersatuan stok Kg (NW kontainer dalam Kg)."""
	nilai, qty = defaultdict(float), defaultdict(float)
	for d in doc.items:
		if d.item_code and d.stock_uom in UOM_KG:
			nilai[d.item_code] += flt(d.net_amount)
			qty[d.item_code] += flt(d.stock_qty)
	return {k: nilai[k] / qty[k] for k in nilai if qty[k]}


def hitung_fob(doc):
	rows = doc.get("cng_kontainer") or []
	if not rows:
		return
	harga, ongkos = harga_per_kg(doc), ongkos_per_kg(doc)
	for row in rows:
		if row.fob_manual:
			continue
		h = harga.get(row.barang)
		row.fob = flt(flt(row.net_weight) * (h - ongkos), 2) if h is not None else 0


def cek_fob(doc):
	"""Peringatan FOB (FOB dicetak di Invoice dan Packing List)."""
	rows = doc.get("cng_kontainer") or []
	if not rows:
		return []
	pesan = []
	incoterm = doc.get("incoterm")
	if not incoterm:
		pesan.append(_("Incoterm belum diisi: FOB di tab Kontainer dihitung tanpa potongan ongkos laut."))
	elif incoterm in INCOTERM_DENGAN_ONGKOS and not flt(doc.get("cng_ongkos_laut_per_kg")):
		pesan.append(_("Incoterm {0}: isi Ongkos per Kg, kalau tidak FOB di tab Kontainer sama dengan nilai {0}.").format(
			incoterm))
	harga = harga_per_kg(doc)
	for row in rows:
		if not row.fob_manual and row.barang and row.barang not in harga:
			pesan.append(_("Baris {0} ({1}): FOB tidak bisa dihitung otomatis (satuan barang bukan Kg); centang FOB Manual "
				"dan isi sendiri.").format(row.idx, row.container_no))
		elif flt(row.fob) < 0:
			pesan.append(_("Baris {0} ({1}): FOB minus; periksa Ongkos per Kg.").format(row.idx, row.container_no))
	total_fob = sum(flt(r.fob) for r in rows)
	if total_fob > flt(doc.net_total) + 0.005:
		pesan.append(_("Total FOB kontainer {0} lebih besar dari Net Total dokumen {1}.").format(
			frappe.format(total_fob, {"fieldtype": "Float"}), frappe.format(doc.net_total, {"fieldtype": "Float"})))
	return pesan


def cek_berat(doc):
	"""Peringatan (tidak memblokir):
	- per baris: NW ≤ GW;
	- per kontainer: No. Segel/VGM tidak berbeda antar baris, dan VGM ≥ total GW barang di dalamnya;
	- per barang ber-UOM Kg: total NW di semua kontainer = qty barang itu;
	- barang stok di Items yang belum tercantum di tabel kontainer."""
	rows = doc.get("cng_kontainer") or []
	if not rows:
		return []
	angka = lambda v: frappe.format(v, {"fieldtype": "Float"})  # noqa: E731
	pesan = []

	for row in rows:
		if flt(row.gross_weight) and flt(row.net_weight) > flt(row.gross_weight):
			pesan.append(_("Baris {0} ({1}): NW harus ≤ GW.").format(row.idx, row.container_no))

	for no, isi in per_kontainer(doc).items():
		if len(nilai_kontainer(isi, "seal_no")) > 1:
			pesan.append(_("Kontainer {0}: No. Segel berbeda antar baris.").format(no))
		vgm = nilai_kontainer(isi, "vgm")
		if len(vgm) > 1:
			pesan.append(_("Kontainer {0}: VGM berbeda antar baris; VGM adalah berat satu kontainer.").format(no))
		total_gw = sum(flt(r.gross_weight) for r in isi)
		if len(vgm) == 1 and total_gw > vgm[0]:
			pesan.append(_("Kontainer {0}: VGM {1} Kg lebih kecil dari total GW {2} Kg.").format(
				no, angka(vgm[0]), angka(total_gw)))

	qty_kg, uom, stok = defaultdict(float), {}, set()
	for d in doc.items:
		if not d.item_code:
			continue
		uom[d.item_code] = d.stock_uom
		qty_kg[d.item_code] += flt(d.stock_qty)
		if frappe.get_cached_value("Item", d.item_code, "is_stock_item"):
			stok.add(d.item_code)
	nw = defaultdict(float)
	for row in rows:
		if row.barang:
			nw[row.barang] += flt(row.net_weight)

	for item_code, total_nw in nw.items():
		if uom.get(item_code) in UOM_KG and total_nw and abs(total_nw - qty_kg[item_code]) > 0.001:
			pesan.append(_("Barang {0}: total NW kontainer {1} Kg tidak sama dengan qty {2} Kg.").format(
				item_code, angka(total_nw), angka(qty_kg[item_code])))
	for item_code in sorted(stok - set(nw)):
		pesan.append(_("Barang {0} belum tercantum di Detail Kontainer.").format(item_code))
	return pesan
