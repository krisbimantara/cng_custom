"""Import master barang & jasa dari export Accurate Online ke Item.

Sumber: workbook export master Accurate ("0 Master Data CNG.xlsx"), sheet "Barang & Jasa". Urutan dan perintahnya
sama dengan ``import_pelanggan`` (migrate → initial_config → review → dry-run → import), dengan modul
``cng_custom.setup.import_barang``:

    bench --site SITE execute cng_custom.setup.import_barang.review --kwargs "{'path': '...xlsx', 'out': '...xlsx'}"
    bench --site SITE execute cng_custom.setup.import_barang.run --kwargs "{'path': '...xlsx'}"                 # dry-run
    bench --site SITE execute cng_custom.setup.import_barang.run --kwargs "{'path': '...xlsx', 'dry_run': False}"

Pemetaan:
- item_code = Kode Barang Accurate (kunci import, juga untuk saldo awal stok), item_name = Nama Barang.
- Item Group = Kategori Barang Accurate (lihat ``GRUP``; dibuat initial_config).
- Jenis Barang: INV → item stok; NON (barang non-persediaan) dan SVC (jasa) → bukan item stok.
- Satuan Accurate → UOM ERPNext lewat ``SATUAN`` (UOM yang belum ada dibuat initial_config). Barang tanpa satuan
  memakai PCS. Satuan #2 (MT = 1000 Kg, dsb.) menjadi baris konversi UOM.
- Item Default company: barang NON/SVC memakai akun "Persediaan" Accurate sebagai expense account (di Accurate kolom
  itu berisi akun beban untuk barang non-persediaan). Barang INV memakai akun default company (110401, 5101).
- Barang stok tidak memakai batch dulu (Serial/Batch No dinonaktifkan selama migrasi). Item.cng_jenis_output
  (Produk/Residu) belum diisi.
- Tidak diambil: harga beli/jual (Item Price otomatis dimatikan), saldo awal per gudang di sheet ini (saldo awal stok
  diambil dari laporan Nilai Persediaan per 30 Nov), PPN per barang, akun retur/diskon/barang terkirim.
- Baris tanpa "No." adalah baris lanjutan saldo awal gudang lain untuk barang di atasnya, dan dilewati. Kode di
  ``LEWATI`` (bukan barang) juga dilewati.

Idempoten: item dicari lewat item_code; field hasil pemetaan diperbarui bila berbeda, tetapi nilai kosong tidak
menghapus isian yang sudah ada. Dry-run menyimpan lalu di-rollback.
"""

import re

import frappe
from frappe.utils import cstr, flt

from cng_custom.setup import import_pihak as pihak

SHEET = "Barang & Jasa"

# Kategori Barang Accurate → Item Group
GRUP = {
	"PLASTIC SCRAP": "Plastic Scrap",
	"Granulate": "Granulate",
	"Metal Scrap": "Metal Scrap",
	"Umum": "Umum",
	"Jasa": "Jasa",
	"Jasa teknik": "Jasa Teknik",
	"BANK": "Bank",
}

# Satuan Accurate → UOM ERPNext. Nilai yang bukan UOM standar ERPNext dibuat initial_config (``SATUAN_BARU``).
SATUAN = {
	"KG": "Kg",
	"Gram": "Gram",
	"MT": "Tonne",
	"PCS": "PCS",
	"UNIT": "Unit",
	"Set": "Set",
	"BOX": "Box",
	"Meter": "Meter",
	"M3": "Cubic Meter",
	"Liter": "Litre",
	"CUP": "Cup",
	"Botol": "Botol",
	"Pack": "Pack",
	"Btg": "Batang",
	"batang": "Batang",
	"Roll": "Roll",
	"Tablet": "Tablet",
	"Bags": "Bag",
	"Kaleng": "Kaleng",
	"KLG": "Kaleng",
	"Tin": "Tin",
	"LG": "LG",
	"Tabung": "Tabung",
	"Trip": "Trip",
	"LUSIN": "Lusin",
	"ball": "Bal",
	"GALON": "Galon",
	"Gelen": "Galon",
	"Jerigen": "Jerigen",
	"Drum": "Drum",
	"Tube": "Tube",
	"Rim": "Rim",
	"DUS": "Dus",
}
SATUAN_BARU = sorted(
	{"PCS", "Botol", "Pack", "Batang", "Roll", "Tablet", "Bag", "Kaleng", "Tin", "LG", "Tabung", "Trip", "Lusin", "Bal",
	"Galon", "Jerigen", "Drum", "Tube", "Rim", "Dus"}  # fmt: skip
)
SATUAN_KOSONG = "PCS"

# Baris Accurate yang bukan barang dan tidak diimport: {kode: alasan}
LEWATI = {
	"100043": "GAJI BULAN OCTOBER 2020: transaksi gaji yang tercatat sebagai barang di Accurate",
}


class Barang:
	judul = "barang"


JENIS = Barang()


def baca(path):
	import openpyxl

	path = pihak._path(path)
	wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
	if SHEET not in wb.sheetnames:
		frappe.throw(f"Sheet '{SHEET}' tidak ada di {path}")
	rows = list(wb[SHEET].iter_rows(values_only=True))
	head = [cstr(h).strip() for h in rows[0]]
	data = []
	for r in rows[1:]:
		d = {h: (cstr(v).replace("\xa0", " ").strip() if v is not None else "") for h, v in zip(head, r, strict=False)}
		if d.get("No.") and d.get("Kode Barang") and d.get("Nama Barang") and d["Kode Barang"] not in LEWATI:
			data.append(d)
	return data


def petakan(data):
	data = sorted(data, key=lambda d: d["Kode Barang"])
	nama_sama = {}
	for d in data:
		d["Nama Barang"] = re.sub(r"\s+", " ", d["Nama Barang"]).strip()
		nama_sama.setdefault(d["Nama Barang"].lower(), []).append(d["Kode Barang"])

	hasil = []
	for d in data:
		kode, nama, jenis_barang = d["Kode Barang"], d["Nama Barang"], d["Jenis Barang"]
		cek = []
		lain = [k for k in nama_sama[nama.lower()] if k != kode]
		if lain:
			cek.append("nama sama dengan " + ", ".join(lain))

		kategori = d["Kategori Barang"]
		grup = GRUP.get(kategori)
		if not grup:
			cek.append(f"kategori Accurate '{kategori}' tidak dikenal: masuk Umum")
			grup = "Umum"

		stok = jenis_barang == "INV"
		if jenis_barang not in ("INV", "NON", "SVC"):
			cek.append(f"jenis barang Accurate '{jenis_barang}' tidak dikenal: dianggap non-stok")
		if stok and kategori in ("Jasa", "Jasa teknik"):
			cek.append("kategori jasa tetapi barang persediaan")
		if not stok and kategori in ("PLASTIC SCRAP", "Granulate", "Metal Scrap"):
			cek.append(f"kategori {kategori} tetapi bukan persediaan")

		satuan = d["Satuan"]
		if not satuan:
			uom = SATUAN_KOSONG
			if stok:
				cek.append(f"barang persediaan tanpa satuan: memakai {SATUAN_KOSONG}")
		else:
			uom = SATUAN.get(satuan)
			if not uom:
				cek.append(f"satuan Accurate '{satuan}' tidak dikenal")
				uom = SATUAN_KOSONG

		konversi = []
		for n in range(2, 6):
			s2, rasio = d.get(f"Satuan #{n}"), flt(d.get(f"Rasio Satuan #{n}"))
			if not s2:
				continue
			u2 = SATUAN.get(s2)
			if not u2 or rasio <= 0:
				cek.append(f"satuan #{n} '{s2}' / rasio {rasio} dilewati")
				continue
			if u2 != uom:
				konversi.append({"uom": u2, "conversion_factor": rasio})
				if rasio < 1:
					cek.append(f"1 {s2} = {rasio:g} {satuan}: periksa rasio")

		akun_beban = None
		if not stok:
			akun_beban = d["Persediaan"] or None
			if akun_beban and not akun_beban.startswith("6") and akun_beban != "110509":
				cek.append(f"akun beban Accurate {akun_beban}")

		deskripsi = nama + (f"\n{d['Catatan']}" if d["Catatan"] else "")
		if d["PPN"]:
			cek.append("ditandai PPN di Accurate (template pajak tidak dipasang per barang)")

		values = {
			"item_name": nama,
			"item_group": grup,
			"stock_uom": uom,
			"is_stock_item": int(stok),
			"include_item_in_manufacturing": int(stok),
			"description": deskripsi,
			"has_batch_no": 0,
		}
		hasil.append(
			{
				"kode": kode,
				"docname": kode,
				"values": values,
				"konversi": konversi,
				"akun_beban": akun_beban,
				"cek": cek,
				"sumber": d,
			}
		)
	return hasil


def _preflight(ctx, rencana):
	masalah = []
	if not ctx.company:
		masalah.append(f"company dengan abbr {pihak.ABBR} tidak ada")
	for g in sorted({p["values"]["item_group"] for p in rencana}):
		if not frappe.db.exists("Item Group", g):
			masalah.append(f"Item Group '{g}' belum ada (jalankan initial_config)")
	uoms = {p["values"]["stock_uom"] for p in rencana} | {k["uom"] for p in rencana for k in p["konversi"]}
	for u in sorted(uoms):
		if not frappe.db.get_value("UOM", {"name": u, "enabled": 1}):
			masalah.append(f"UOM '{u}' belum ada / nonaktif (jalankan initial_config)")
	for nomor in sorted({p["akun_beban"] for p in rencana if p["akun_beban"]}):
		if not frappe.db.get_value("Account", {"company": ctx.company, "account_number": nomor}):
			masalah.append(f"akun nomor {nomor} tidak ada")
	if masalah:
		frappe.throw("Berhenti: " + "; ".join(masalah))


def _item(ctx, p):
	values = dict(p["values"])
	default = {"company": ctx.company}
	if p["akun_beban"]:
		default["expense_account"] = pihak._akun(ctx, p["akun_beban"])
	label = f"{p['kode']} {values['item_name'][:45]}"

	if not frappe.db.exists("Item", p["kode"]):
		ket = f"{values['item_group']}, {values['stock_uom']}, {'stok' if values['is_stock_item'] else 'non-stok'}"
		if p["konversi"]:
			ket += ", " + ", ".join(f"1 {k['uom']} = {k['conversion_factor']:g}" for k in p["konversi"])
		if default.get("expense_account"):
			ket += f", beban {default['expense_account']}"
		ctx.add("Item", label, "KURANG", ket)
		doc = frappe.get_doc({"doctype": "Item", "item_code": p["kode"], **values})
		for k in p["konversi"]:
			doc.append("uoms", k)
		doc.append("item_defaults", default)
		doc.insert()
		return

	doc = frappe.get_doc("Item", p["kode"])
	values = {f: v for f, v in values.items() if v not in (None, "") or not doc.get(f)}
	beda = [f"{f}: '{cstr(doc.get(f))[:30]}' → '{cstr(v)[:30]}'" for f, v in values.items() if cstr(doc.get(f)) != cstr(v)]
	# Tabel konversi harus persis: satuan stok (1) + konversi dari Accurate.
	stock_uom = values.get("stock_uom") or doc.stock_uom
	ingin = {(stock_uom, 1.0)} | {(k["uom"], flt(k["conversion_factor"])) for k in p["konversi"]}
	ada = {(r.uom, flt(r.conversion_factor)) for r in doc.uoms}
	uoms_beda = ingin != ada
	if uoms_beda:
		beda.append("uoms: " + ", ".join(f"{u}={f:g}" for u, f in sorted(ingin)))
	baris = next((r for r in doc.item_defaults if r.company == ctx.company), None)
	if default.get("expense_account") and not (baris and baris.expense_account == default["expense_account"]):
		beda.append(f"expense_account → {default['expense_account']}")
	if not beda:
		ctx.add("Item", label, "OK")
		return
	ctx.add("Item", label, "BERBEDA", "; ".join(beda))
	if values.get("stock_uom") and values["stock_uom"] != doc.stock_uom:
		# Ganti satuan stok disimpan dulu: ERPNext mengosongkan tabel konversi saat stock_uom berubah.
		doc.stock_uom = values["stock_uom"]
		doc.save()
		doc.reload()
	doc.update(values)
	if uoms_beda:
		doc.set("uoms", [{"uom": stock_uom, "conversion_factor": 1}, *p["konversi"]])
	if default.get("expense_account"):
		if baris:
			baris.expense_account = default["expense_account"]
		else:
			doc.append("item_defaults", default)
	doc.save()


def _lewati(ctx):
	"""Item yang tercantum di LEWATI dan sudah terlanjur ada: hapus bila belum dipakai transaksi."""
	for kode, alasan in LEWATI.items():
		if not frappe.db.exists("Item", kode):
			continue
		ctx.add("Item", f"{kode} (dilewati)", "BERBEDA", f"hapus: {alasan}")
		frappe.delete_doc("Item", kode)


def run(path, dry_run=True):
	if isinstance(dry_run, str):
		dry_run = dry_run.strip().lower() not in ("0", "false", "no")
	ctx = pihak.Ctx(dry_run)
	rencana = petakan(baca(path))
	_preflight(ctx, rencana)
	try:
		_lewati(ctx)
		for p in rencana:
			_item(ctx, p)
	except Exception:
		frappe.db.rollback()
		if ctx.rows:
			print("\n(Gagal; semua perubahan di-rollback. Sudah diproses:)")
			pihak._print(ctx, JENIS, rencana)
		raise
	if dry_run:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	pihak._print(ctx, JENIS, rencana)


def review(path, out):
	"""Tulis hasil pemetaan ke Excel untuk diperiksa sebelum import. Tidak menulis ke database."""
	import openpyxl
	from openpyxl.styles import Alignment, Font, PatternFill

	rencana = petakan(baca(path))
	kolom = [
		("Kode Barang (item_code)", lambda p: p["kode"]),
		("Nama Barang", lambda p: p["values"]["item_name"]),
		("Kategori Accurate", lambda p: p["sumber"]["Kategori Barang"]),
		("Item Group", lambda p: p["values"]["item_group"]),
		("Jenis Accurate", lambda p: p["sumber"]["Jenis Barang"]),
		("Item Stok", lambda p: "Ya" if p["values"]["is_stock_item"] else "Tidak"),
		("Satuan Accurate", lambda p: p["sumber"]["Satuan"]),
		("UOM ERPNext", lambda p: p["values"]["stock_uom"]),
		("Konversi", lambda p: ", ".join(f"1 {k['uom']} = {k['conversion_factor']:g} {p['values']['stock_uom']}" for k in p["konversi"])),
		("Akun Beban (non-stok)", lambda p: p["akun_beban"]),
		("Catatan Accurate", lambda p: p["sumber"]["Catatan"]),
		("Harga Beli Accurate (tidak diimport)", lambda p: flt(p["sumber"]["Harga Beli"]) or None),
		("Perlu Dicek", lambda p: "; ".join(p["cek"])),
	]
	wb = openpyxl.Workbook()
	ws = wb.active
	ws.title = "Barang"
	ws.append([k for k, _ in kolom])
	kuning = PatternFill("solid", fgColor="FFF2CC")
	for p in rencana:
		ws.append([f(p) for _, f in kolom])
		if p["cek"]:
			for cell in ws[ws.max_row]:
				cell.fill = kuning
	for cell in ws[1]:
		cell.font = Font(bold=True)
		cell.alignment = Alignment(wrap_text=True, vertical="top")
	lebar = {"Nama Barang": 45, "Konversi": 22, "Catatan Accurate": 35, "Perlu Dicek": 50, "Akun Beban (non-stok)": 14}
	for i, (k, _) in enumerate(kolom, 1):
		ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = lebar.get(k, 13)
	ws.freeze_panes = "C2"
	ws.auto_filter.ref = ws.dimensions

	ring = wb.create_sheet("Ringkasan")
	ring.append(["Hal", "Jumlah"])
	hitung = {}
	for p in rencana:
		for k in (
			f"Item Group: {p['values']['item_group']}",
			f"Item stok: {'Ya' if p['values']['is_stock_item'] else 'Tidak'}",
			f"UOM: {p['values']['stock_uom']}",
			"Perlu dicek" if p["cek"] else "Tidak perlu dicek",
		):
			hitung[k] = hitung.get(k, 0) + 1
	ring.append(["Total barang & jasa", len(rencana)])
	for k in sorted(hitung):
		ring.append([k, hitung[k]])
	ring.column_dimensions["A"].width = 32
	wb.save(out)
	print(f"Review: {out} ({len(rencana)} barang, {sum(1 for p in rencana if p['cek'])} perlu dicek)")
