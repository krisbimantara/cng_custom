"""Import master barang dari daftar item klien + export Accurate Online ke Item.

Dua sumber:
- ``path_daftar``: daftar item final dari klien (``doc/Item.xlsx``, sheet "Item": ID, Item Name, Item Group). Daftar
  ini menentukan item mana yang ada di ERPNext, nama, dan Item Group-nya. Item di site yang tidak ada di daftar
  dihapus (bila sudah dipakai transaksi: dilaporkan, tidak dihapus).
- ``path``: workbook export master Accurate ("0 Master Data CNG.xlsx"), sheet "Barang & Jasa". Dipakai sebagai
  informasi tambahan item di daftar: satuan, konversi, item stok/non-stok, akun beban, gudang default. Item daftar
  yang tidak ada di Accurate diambil dari ``TAMBAHAN``.

Urutan dan perintahnya sama dengan ``import_pelanggan`` (migrate → initial_config → review → dry-run → import),
dengan modul ``cng_custom.setup.import_barang``::

    bench --site SITE execute cng_custom.setup.import_barang.review --kwargs "{'path': '...xlsx', 'path_daftar': '.../Item.xlsx', 'out': '...xlsx'}"
    bench --site SITE execute cng_custom.setup.import_barang.run --kwargs "{'path': '...xlsx', 'path_daftar': '.../Item.xlsx'}"  # dry-run
    bench --site SITE execute cng_custom.setup.import_barang.run --kwargs "{'path': '...xlsx', 'path_daftar': '.../Item.xlsx', 'dry_run': False}"

Gudang default per barang: tambahkan ``'path_gudang': '.../12 Umur Persediaan per Gudang.xlsx'`` (laporan Accurate
Umur Persediaan per Gudang per tanggal cutoff) ke review dan run. Tanpa path_gudang gudang default tidak diubah.

Pemetaan:
- item_code = ID di daftar = Kode Barang Accurate (kunci import, juga untuk saldo awal stok), item_name = Item Name
  di daftar.
- Item Group = Item Group di daftar (``GRUP_ITEM``, dibuat initial_config). Kategori Barang Accurate hanya dipakai
  untuk pemeriksaan.
- Item stok = Item Group di ``GRUP_STOK`` (Bahan Baku, Barang Jadi, Limbah); group lain bukan item stok. Jenis
  Barang Accurate (INV/NON/SVC) hanya dipakai untuk pemeriksaan dan akun beban. Nama ganda: ``GANDA``; satuan tetap: ``SATUAN_KHUSUS``.
- Satuan Accurate → UOM ERPNext lewat ``SATUAN`` (UOM yang belum ada dibuat initial_config). Barang tanpa satuan
  memakai PCS. Satuan #2 (MT = 1000 Kg, dsb.) menjadi baris konversi UOM.
- Item Default company: barang NON/SVC memakai akun "Persediaan" Accurate sebagai expense account (di Accurate kolom
  itu berisi akun beban untuk barang non-persediaan). Barang INV memakai akun default company (110401, 5101).
- Gudang default (barang stok, butuh path_gudang): gudang berstok terbesar per cutoff (stok plus lebih dulu), lalu
  gudang yang pernah dipakai barang itu (``PRIORITAS_GUDANG`` bila lebih dari satu), lalu "Gudang Saldo Awal" di
  master. Barang tanpa riwayat gudang, atau yang namanya persis sama dengan barang lain, dibiarkan kosong.
- Barang stok tidak memakai batch dulu (Serial/Batch No dinonaktifkan selama migrasi).
- Residu hasil Crushing dikenali dari Item Group "Limbah", produk (flakes) dari "Barang Jadi"
  (lihat ``overrides/stock_entry.py``).
- Tidak diambil: harga beli/jual (Item Price otomatis dimatikan), saldo awal per gudang di sheet ini (saldo awal stok
  diambil dari laporan Nilai Persediaan per 30 Nov), PPN per barang, akun retur/diskon/barang terkirim.
- Baris Accurate tanpa "No." adalah baris lanjutan saldo awal gudang lain untuk barang di atasnya, dan dilewati.

Idempoten: item dicari lewat item_code; field hasil pemetaan diperbarui bila berbeda, tetapi nilai kosong tidak
menghapus isian yang sudah ada. Dry-run menyimpan lalu di-rollback.
"""

import re

import frappe
from frappe.utils import cstr, flt

from cng_custom.setup import import_pihak as pihak

SHEET = "Barang & Jasa"
SHEET_DAFTAR = "Item"
SHEET_GRUP = "Item group"

# Item Group klien (doc/Item.xlsx sheet "Item group", 10 Des 2026), dibuat initial_config. baca_daftar menolak file
# yang sheet "Item group"-nya berbeda dari daftar ini, supaya skrip dan file klien tetap sama.
GRUP_ITEM = ["Umum", "Bahan Baku", "Barang Jadi", "Limbah", "Aset", "Jasa", "Jasa Teknik"]
# Item Group barang persediaan (keputusan 10 Des 2026): barang di group ini selalu item stok, barang di group lain
# selalu non-stok, apa pun Jenis Barang-nya di Accurate. Bedanya dengan Accurate ditandai perlu dicek.
GRUP_STOK = {"Bahan Baku", "Barang Jadi", "Limbah"}
# Akun beban untuk barang persediaan Accurate yang dijadikan non-stok (kolom "Persediaan" Accurate untuk barang
# INV berisi akun persediaan, bukan akun beban).
AKUN_BEBAN_LAIN = "600020"
# Barang bernama sama di daftar klien: kode yang tidak dipakai → kode yang dipakai (keputusan 10 Des 2026). Kode yang
# tidak dipakai dikeluarkan dari daftar, sehingga dihapus dari site seperti item lain di luar daftar.
GANDA = {"101232": "100311", "100923": "100689", "101261": "101198", "101262": "101204"}
# Satuan stok yang ditetapkan klien, menggantikan satuan Accurate (keputusan 10 Des 2026).
SATUAN_KHUSUS = {"101198": "Unit", "101204": "Kg"}

# Item di daftar klien yang tidak ada di Accurate: {kode: field Item + "gudang" (gudang default tanpa abbr)}.
TAMBAHAN = {
	# Residu hasil Crushing (Item Group Limbah); menggantikan 999999 sejak 10 Des 2026 agar kode otomatis tetap 6 digit.
	"101266": {"stock_uom": "Kg", "is_stock_item": 1, "gudang": "Waste"},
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

# Gudang Accurate → Warehouse ERPNext (tanpa akhiran " - CNG", tanpa awalan huruf "A. " dst.), dibuat initial_config. Nama Accurate dicocokkan tanpa
# membedakan huruf besar/kecil. "Transit (AOL System)" adalah gudang sistem Accurate untuk barang dalam perjalanan;
# padanannya "Goods In Transit" bawaan ERPNext, dan tidak dipakai sebagai gudang default.
GUDANG = {
	"A. Utama": "Utama",
	"B. Sungai Panas": "Sungai Panas",
	"C. CNG kabil Lot 206 A": "CNG Kabil Lot 206 A",
	"D. CNG Kabil Lot 206 B": "CNG Kabil Lot 206 B",
}
GUDANG_TRANSIT = "Transit (AOL System)"
# Barang yang stoknya 0 tetapi punya riwayat di beberapa gudang: gudang default dipilih menurut urutan ini (gudang
# yang paling banyak muncul di laporan per gudang 30 Nov 2026 lebih dulu).
PRIORITAS_GUDANG = ["CNG Kabil Lot 206 B", "Utama", "CNG Kabil Lot 206 A", "Sungai Panas"]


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
		if d.get("No.") and d.get("Kode Barang") and d.get("Nama Barang"):
			data.append(d)
	return data


def baca_daftar(path):
	"""Daftar item klien: {kode: (nama, item group)}, urut seperti di file."""
	import openpyxl

	path = pihak._path(path)
	wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
	if SHEET_DAFTAR not in wb.sheetnames:
		frappe.throw(f"Sheet '{SHEET_DAFTAR}' tidak ada di {path}")
	if SHEET_GRUP in wb.sheetnames:
		grup_file = {cstr(r[0]).strip() for r in wb[SHEET_GRUP].iter_rows(min_row=2, values_only=True) if r and r[0]}
		if grup_file != set(GRUP_ITEM):
			frappe.throw(
				f"Sheet '{SHEET_GRUP}' ({', '.join(sorted(grup_file))}) berbeda dari GRUP_ITEM di import_barang.py "
				f"({', '.join(sorted(GRUP_ITEM))}); samakan dulu"
			)
	rows = list(wb[SHEET_DAFTAR].iter_rows(values_only=True))
	head = [cstr(h).strip() for h in rows[0]]
	for k in ("ID", "Item Name", "Item Group"):
		if k not in head:
			frappe.throw(f"Kolom '{k}' tidak ada di sheet '{SHEET_DAFTAR}' ({path})")
	daftar, masalah = {}, []
	for r in rows[1:]:
		d = {h: cstr(v).replace("\xa0", " ").strip() if v is not None else "" for h, v in zip(head, r, strict=False)}
		kode, nama, grup = d["ID"], re.sub(r"\s+", " ", d["Item Name"]).strip(), d["Item Group"]
		if not (kode or nama or grup):
			continue
		kode = kode.removesuffix(".0")
		if not (kode and nama and grup):
			masalah.append(f"baris tidak lengkap: {kode or '-'} / {nama or '-'} / {grup or '-'}")
		elif kode in daftar:
			masalah.append(f"ID ganda: {kode}")
		elif grup not in GRUP_ITEM:
			masalah.append(f"{kode}: Item Group '{grup}' tidak ada di GRUP_ITEM")
		else:
			daftar[kode] = (nama, grup)
	if masalah:
		frappe.throw(f"Daftar item {path}: " + "; ".join(masalah))
	for kode in GANDA:
		daftar.pop(kode, None)
	return daftar


def _gudang(nama_accurate):
	"""Nama Warehouse ERPNext (tanpa abbr) untuk nama gudang Accurate; None untuk transit / kosong."""
	n = re.sub(r"\s+", " ", cstr(nama_accurate)).strip().lower()
	return next((v for k, v in GUDANG.items() if k.lower() == n), None)


def baca_gudang(path):
	"""Laporan Accurate "Umur Persediaan per Gudang" (xlsx): {nama barang: [(gudang Accurate, stok)]}.

	Barang tercantum di setiap gudang yang pernah dipakainya, termasuk yang stoknya sudah 0. Baris pertama barang
	berisi nama barang dan gudang, baris berikutnya hanya gudang. Kolom angka: Stok, lalu lima kolom umur.
	"""
	import openpyxl

	path = pihak._path(path)
	ws = openpyxl.load_workbook(path, data_only=True).worksheets[0]
	hasil, barang, dikenal = {}, None, {k.lower() for k in GUDANG} | {GUDANG_TRANSIT.lower()}
	for r in ws.iter_rows(values_only=True):
		v = [x for x in r if x not in (None, "")]
		angka = [x for x in v if isinstance(x, int | float)]
		teks = [re.sub(r"\s+", " ", cstr(x).replace("\xa0", " ")).strip() for x in v if isinstance(x, str)]
		if len(angka) != 6 or len(teks) not in (1, 2) or teks[0] == "Total Nama Barang":
			continue
		if len(teks) == 2:
			barang = teks[0]
		gudang = teks[-1]
		if gudang.lower() not in dikenal:
			frappe.throw(f"Gudang Accurate '{gudang}' tidak ada di GUDANG (import_barang.py)")
		if barang:
			hasil.setdefault(barang, []).append((gudang, flt(angka[0])))
	if not hasil:
		frappe.throw(f"Tidak ada baris stok per gudang di {path}")
	return hasil


def _gudang_default(riwayat, gudang_saldo_awal):
	"""(gudang ERPNext, sumber): gudang berstok terbesar per 30 Nov (plus lebih dulu), lalu gudang yang pernah
	dipakai (PRIORITAS_GUDANG bila lebih dari satu), lalu gudang saldo awal di master barang Accurate."""
	fisik = [(_gudang(g), q) for g, q in riwayat or [] if _gudang(g)]
	berstok = [(w, q) for w, q in fisik if abs(q) > 1e-9]
	if berstok:
		plus = [x for x in berstok if x[1] > 0]
		return max(plus or berstok, key=lambda x: abs(x[1]))[0], "stok 30 Nov"
	pernah = sorted({w for w, _ in fisik}, key=PRIORITAS_GUDANG.index)
	if len(pernah) == 1:
		return pernah[0], "riwayat"
	if pernah:
		return pernah[0], "riwayat di " + ", ".join(pernah)
	if _gudang(gudang_saldo_awal):
		return _gudang(gudang_saldo_awal), "gudang saldo awal master"
	return None, "tidak ada data gudang"


def _tambahan(kode, nama, grup):
	"""Rencana item daftar klien yang tidak ada di Accurate, dari TAMBAHAN."""
	t = dict(TAMBAHAN[kode])
	gudang = t.pop("gudang", None)
	values = {
		"item_name": nama,
		"item_group": grup,
		"include_item_in_manufacturing": t.get("is_stock_item", 0),
		"description": nama,
		"has_batch_no": 0,
		**t,
	}
	return {
		"kode": kode,
		"docname": kode,
		"values": values,
		"konversi": [],
		"akun_beban": None,
		"gudang": gudang,
		"sumber_gudang": "TAMBAHAN" if gudang else "",
		"cek": [],
		"sumber": {},
	}


def petakan(data, daftar, stok_gudang=None):
	"""Rencana per item daftar klien. ``data``: baris Accurate; ``daftar``: {kode: (nama, item group)}."""
	accurate = {d["Kode Barang"]: d for d in data}
	asing = [k for k in daftar if k not in accurate and k not in TAMBAHAN]
	if asing:
		frappe.throw("Item daftar klien tidak ada di Accurate maupun TAMBAHAN (import_barang.py): " + ", ".join(asing))
	data = sorted((accurate[k] for k in daftar if k in accurate), key=lambda d: d["Kode Barang"])
	nama_sama = {}
	for d in data:
		d["Nama Barang"] = re.sub(r"\s+", " ", d["Nama Barang"]).strip()
		nama_sama.setdefault(d["Nama Barang"].lower(), []).append(d["Kode Barang"])
	nama_persis = {d["Kode Barang"]: d["Nama Barang"] for d in data}

	hasil = [_tambahan(k, *daftar[k]) for k in sorted(daftar) if k not in accurate]
	for d in data:
		kode, jenis_barang = d["Kode Barang"], d["Jenis Barang"]
		# Nama barang di laporan Accurate (untuk gudang default) tetap memakai nama Accurate.
		nama_accurate = d["Nama Barang"]
		nama, grup = daftar[kode]
		cek = []
		if nama != nama_accurate:
			cek.append(f"nama Accurate '{nama_accurate}'")
		lain = [k for k in nama_sama[nama_accurate.lower()] if k != kode]
		if lain:
			cek.append("nama sama dengan " + ", ".join(lain))

		stok = grup in GRUP_STOK
		if jenis_barang == "INV" and not stok:
			cek.append(f"persediaan di Accurate, dijadikan non-stok (Item Group {grup})")
		elif jenis_barang != "INV" and stok:
			cek.append(f"bukan persediaan di Accurate ({jenis_barang}), dijadikan stok (Item Group {grup})")

		satuan = d["Satuan"]
		if kode in SATUAN_KHUSUS:
			uom = SATUAN_KHUSUS[kode]
			cek.append(f"satuan ditetapkan {uom} (Accurate: {satuan or 'kosong'})")
		elif not satuan:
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
		if not stok and jenis_barang == "INV":
			akun_beban = AKUN_BEBAN_LAIN
		elif not stok:
			akun_beban = d["Persediaan"] or None
			if akun_beban and not akun_beban.startswith("6") and akun_beban != "110509":
				cek.append(f"akun beban Accurate {akun_beban}")

		gudang, sumber_gudang = None, ""
		if stok and stok_gudang is not None:
			# Laporan per gudang hanya memuat nama barang. Nama dicocokkan persis dulu (Accurate membedakan huruf
			# besar/kecil), lalu tanpa membedakannya bila namanya unik. Nama yang persis sama tidak bisa dibedakan.
			if any(k for k in lain if nama_persis[k] == nama_accurate):
				sumber_gudang = "nama ganda, tidak diisi"
				cek.append("gudang default tidak diisi: nama barang ganda di laporan per gudang")
			else:
				riwayat = stok_gudang.get(nama_accurate)
				if riwayat is None and not lain:
					riwayat = next((v for k, v in stok_gudang.items() if k.lower() == nama_accurate.lower()), None)
				gudang, sumber_gudang = _gudang_default(riwayat, d["Gudang Saldo Awal"])
				if not gudang:
					cek.append("gudang default tidak diisi: tidak ada di laporan per gudang")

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
				"gudang": gudang,
				"sumber_gudang": sumber_gudang,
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
	for w in sorted({p["gudang"] for p in rencana if p["gudang"]}):
		filters = {"name": f"{w} - {pihak.ABBR}", "company": ctx.company, "disabled": 0}
		if not frappe.db.get_value("Warehouse", filters):
			masalah.append(f"gudang '{w} - {pihak.ABBR}' belum ada (jalankan initial_config)")
	if masalah:
		frappe.throw("Berhenti: " + "; ".join(masalah))


def _item(ctx, p):
	values = dict(p["values"])
	default = {"company": ctx.company}
	if p["akun_beban"]:
		default["expense_account"] = pihak._akun(ctx, p["akun_beban"])
	if p["gudang"]:
		default["default_warehouse"] = f"{p['gudang']} - {pihak.ABBR}"
	label = f"{p['kode']} {values['item_name'][:45]}"

	if not frappe.db.exists("Item", p["kode"]):
		ket = f"{values['item_group']}, {values['stock_uom']}, {'stok' if values['is_stock_item'] else 'non-stok'}"
		if p["konversi"]:
			ket += ", " + ", ".join(f"1 {k['uom']} = {k['conversion_factor']:g}" for k in p["konversi"])
		if default.get("expense_account"):
			ket += f", beban {default['expense_account']}"
		if default.get("default_warehouse"):
			ket += f", gudang {default['default_warehouse']}"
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
	isi_default = {f: v for f, v in default.items() if f != "company" and not (baris and baris.get(f) == v)}
	stok = values.get("is_stock_item", doc.is_stock_item)
	if not stok and baris and baris.default_warehouse:
		# Barang non-stok tidak memakai gudang default.
		isi_default["default_warehouse"] = None
	if stok and baris and baris.expense_account:
		# Barang stok memakai akun HPP default company; akun beban item akan dipakai sebagai HPP saat dijual.
		isi_default["expense_account"] = None
	beda += [f"{f} → {v or '(kosong)'}" for f, v in isi_default.items()]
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
	if isi_default:
		if baris:
			baris.update(isi_default)
		else:
			doc.append("item_defaults", default)
	doc.save()


def di_luar_daftar(daftar):
	"""Item di site yang tidak ada di daftar klien: [(kode, nama, item group)]."""
	return [
		(i.name, i.item_name, i.item_group)
		for i in frappe.get_all("Item", fields=["name", "item_name", "item_group"], order_by="name")
		if i.name not in daftar
	]


def _hapus_di_luar_daftar(ctx, daftar):
	"""Hapus item yang tidak ada di daftar klien; yang sudah dipakai transaksi dilaporkan dan dibiarkan."""
	for kode, nama, grup in di_luar_daftar(daftar):
		label = f"{kode} {cstr(nama)[:45]}"
		frappe.db.savepoint("hapus_item")
		try:
			frappe.delete_doc("Item", kode)
		except frappe.LinkExistsError:
			frappe.db.rollback(save_point="hapus_item")
			ket = "tidak ada di daftar, tetapi sudah dipakai dokumen lain: tidak dihapus, periksa manual"
			ctx.add("Item", label, "BERBEDA", ket)
			continue
		ctx.add("Item", label, "BERBEDA", f"hapus: tidak ada di daftar item ({grup})")


def _rencana(path, path_daftar, path_gudang):
	return petakan(baca(path), baca_daftar(path_daftar), baca_gudang(path_gudang) if path_gudang else None)


def run(path, path_daftar, dry_run=True, path_gudang=None):
	if isinstance(dry_run, str):
		dry_run = dry_run.strip().lower() not in ("0", "false", "no")
	ctx = pihak.Ctx(dry_run)
	rencana = _rencana(path, path_daftar, path_gudang)
	_preflight(ctx, rencana)
	try:
		_hapus_di_luar_daftar(ctx, {p["kode"] for p in rencana})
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


def review(path, path_daftar, out, path_gudang=None):
	"""Tulis hasil pemetaan ke Excel untuk diperiksa sebelum import. Tidak menulis ke database."""
	import openpyxl
	from openpyxl.styles import Alignment, Font, PatternFill

	rencana = _rencana(path, path_daftar, path_gudang)
	kolom = [
		("Kode Barang (item_code)", lambda p: p["kode"]),
		("Nama Barang", lambda p: p["values"]["item_name"]),
		("Kategori Accurate", lambda p: p["sumber"].get("Kategori Barang") or "(tidak ada di Accurate)"),
		("Item Group", lambda p: p["values"]["item_group"]),
		("Jenis Accurate", lambda p: p["sumber"].get("Jenis Barang")),
		("Item Stok", lambda p: "Ya" if p["values"]["is_stock_item"] else "Tidak"),
		("Satuan Accurate", lambda p: p["sumber"].get("Satuan")),
		("UOM ERPNext", lambda p: p["values"]["stock_uom"]),
		("Konversi", lambda p: ", ".join(f"1 {k['uom']} = {k['conversion_factor']:g} {p['values']['stock_uom']}" for k in p["konversi"])),
		("Akun Beban (non-stok)", lambda p: p["akun_beban"]),
		("Gudang Default", lambda p: p["gudang"]),
		("Sumber Gudang", lambda p: p["sumber_gudang"]),
		("Catatan Accurate", lambda p: p["sumber"].get("Catatan")),
		("Harga Beli Accurate (tidak diimport)", lambda p: flt(p["sumber"].get("Harga Beli")) or None),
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
	lebar = {
		"Nama Barang": 45,
		"Konversi": 22,
		"Catatan Accurate": 35,
		"Perlu Dicek": 50,
		"Akun Beban (non-stok)": 14,
		"Gudang Default": 22,
		"Sumber Gudang": 30,
	}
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
			*(
				[f"Gudang default: {p['gudang'] or '(kosong)'}"]
				if p["values"]["is_stock_item"] and path_gudang
				else []
			),
		):
			hitung[k] = hitung.get(k, 0) + 1
	hapus = di_luar_daftar({p["kode"] for p in rencana})
	ring.append(["Total barang (daftar klien)", len(rencana)])
	ring.append(["Item di site yang akan dihapus", len(hapus)])
	for k in sorted(hitung):
		ring.append([k, hitung[k]])
	ring.column_dimensions["A"].width = 32

	ws_hapus = wb.create_sheet("Dihapus")
	ws_hapus.append(["Kode", "Nama", "Item Group sekarang"])
	for row in hapus:
		ws_hapus.append(list(row))
	for cell in ws_hapus[1]:
		cell.font = Font(bold=True)
	ws_hapus.column_dimensions["B"].width = 45
	ws_hapus.column_dimensions["C"].width = 20
	wb.save(out)
	print(
		f"Review: {out} ({len(rencana)} barang, {sum(1 for p in rencana if p['cek'])} perlu dicek, "
		f"{len(hapus)} item di site akan dihapus)"
	)
