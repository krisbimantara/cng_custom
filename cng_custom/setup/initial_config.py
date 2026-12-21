"""Konfigurasi awal ERPNext v16 untuk PT Cakra Niaga Gunatama (CNG).

Pemakaian (dari folder bench), setelah setup wizard:

    bench --site cng.localhost execute cng_custom.setup.initial_config.siapkan_import_coa --kwargs "{'dry_run': False}"
    (upload COA Accurate di Chart of Accounts Importer)
    bench --site cng.localhost execute cng_custom.setup.initial_config.apply --kwargs "{'dry_run': True}"
    bench --site cng.localhost execute cng_custom.setup.initial_config.apply --kwargs "{'dry_run': False}"
    bench --site cng.localhost execute cng_custom.setup.initial_config.check

Opsional: ``'tanggal_d': '2026-10-01'`` (default: tanggal 1 bulan sebelumnya); menentukan fiscal year yang dipastikan ada.

Semua langkah idempoten: record dicari berdasarkan nama atau kunci, dibuat bila belum ada, dan bila sudah ada
dengan nilai berbeda hanya field yang disebut di spesifikasi yang diperbarui. Akun dirujuk lewat nomor COA
Accurate (lihat ``AKUN``); chart of accounts-nya sendiri diimport terpisah lewat Chart of Accounts Importer.

Tidak membuat Item/Supplier/Customer (lihat import_barang.py / import_pemasok.py / import_pelanggan.py), Territory, kurs manual, atau pengaturan Quality Inspection.
"""

import frappe
from frappe.utils import add_months, cstr, flt, get_first_day, getdate, nowdate

from cng_custom.kurs_harian import MATA_UANG as MATA_UANG_KURS_HARIAN
from cng_custom.setup.import_barang import GRUP_ITEM, SATUAN_BARU
from cng_custom.setup.import_barang import GUDANG as GUDANG_ACCURATE

ABBR = "CNG"

# Chart of accounts site ini = COA Accurate Online PT CNG (nomor 110101 dst.), diimport lewat Chart of Accounts
# Importer dari "Master Data/Import ERPNext/COA ERPNext - Import.xlsx" (2 Des 2026). Akun dirujuk lewat nomornya.
AKUN = {
	"ppn_keluaran": "210201",  # PPN Keluaran
	"ppn_masukan": "110504",  # PPN Masukan
	"pph23": "210202",  # PPh 23 Pembelian
	"selisih_kurs": "720004",  # Laba/Rugi Terealisasi
	"selisih_kurs_belum": "720005",  # Laba/Rugi Belum Terealisasi
	"disposal": "720006",  # Laba/Rugi Disposisi Aset
	"aset_tetap": "120004",  # Mesin dan Peralatan
	"akum_penyusutan": "12000603",  # Akumulasi Penyusutan Mesin dan Peralatan
	"beban_penyusutan": "600023",  # Beban Penyusutan Mesin dan Peralatan
	"eiiv": "210215",  # Biaya Masuk Nilai Persediaan (akun baru di file import)
	"grup_kewajiban_lain": "2102",  # Kewajiban Jangka Pendek Lainnya
	"dp_penjualan": "210102",  # Uang Muka Penjualan IDR
	"uang_muka_pembelian": "110302",  # Uang Muka Pembelian IDR
}

# Akun default company. (field Company, nomor akun)
DEFAULT_COMPANY = [
	("default_receivable_account", "110301"),  # Piutang Usaha IDR
	("default_payable_account", "210101"),  # Hutang Usaha IDR
	("default_cash_account", "110102"),  # Kas
	("default_income_account", "400001"),  # Penjualan
	("default_expense_account", "5101"),  # Beban Pokok Penjualan
	("default_inventory_account", "110401"),  # Persediaan
	("stock_received_but_not_billed", "210203"),  # Hutang Pembelian Belum Ditagih
	("stock_adjustment_account", "600041"),  # Penyesuaian Persediaan (akun baru)
	("round_off_account", "720008"),  # Pembulatan (akun baru)
	("capital_work_in_progress_account", "120007"),  # Aset Dalam Penyelesaian
	("asset_received_but_not_billed", "210214"),  # Aset Diterima Belum Ditagih (akun baru)
	("write_off_account", "720002"),  # Beban Adm. Bank: tombol Write Off Difference Amount di Payment Entry
]

# Uang muka (DP) dicatat di akun terpisah dari piutang/hutang dagang (Company: "Book Advance Payments in Separate
# Party Account"). DP diterima dari customer masuk ke kewajiban Uang Muka Penjualan, DP dibayar ke supplier ke aset
# Uang Muka Pembelian; saat dialokasikan ke invoice, ERPNext memindahkan saldonya ke piutang/hutang. ERPNext
# mensyaratkan tipe Receivable (uang muka penjualan) / Payable (uang muka pembelian). File import sengaja membiarkan
# tipe akun ini kosong (importer memilih default piutang/hutang dari akun Receivable/Payable IDR mana saja), jadi
# tipenya diisi di sini untuk semua mata uang. (awalan nama akun, account_type)
AKUN_UANG_MUKA = [("Uang Muka Penjualan", "Receivable"), ("Uang Muka Pembelian", "Payable")]

# Akun yang belum ada di file import: (nomor, nama, kunci grup induk, account_type, mata uang)
AKUN_BARU = [
	# Penampung biaya produksi Crushing (Additional Costs), terpisah dari penampung landed cost 210215.
	("210216", "Biaya Masuk Nilai Persediaan - Produksi", "grup_kewajiban_lain", "Expenses Included In Valuation", None),
]

# Bank utama company (Company.default_bank_account), nomor akun Accurate. None = dikosongkan sampai klien memilih;
# Chart of Accounts Importer mengisinya dengan akun Bank sembarang (di cng.localhost terpilih 110201 Deposito).
BANK_DEFAULT = None

# Akun tanpa nomor yang dibuat ERPNext sendiri saat Chart of Accounts Importer menjalankan install_country_fixtures:
# template pajak Indonesia mencari "PPN Masukan" di root Liability, tidak menemukan 110504 (root Asset), lalu membuat
# "PPN Masukan" baru di grup baru "Duties and Taxes". Rujukannya dipindah ke akun Accurate bernama sama, lalu akun
# ekstranya dihapus. (doctype induk, doctype tabel anak, field akun)
RUJUKAN_AKUN = [
	("Sales Taxes and Charges Template", "Sales Taxes and Charges", "account_head"),
	("Purchase Taxes and Charges Template", "Purchase Taxes and Charges", "account_head"),
	("Item Tax Template", "Item Tax Template Detail", "tax_type"),
]

# Rekening bank perusahaan: (nomor akun GL, nama Bank). Nama Bank Account = nama akun Accurate. Nomor rekening
# (bank_account_no) belum diketahui dan diisi manual. 110201 Deposito Bank tidak dibuat: banknya belum diketahui.
BANK = {
	"Bank Mandiri": ["1101021"],
	"OCBC NISP": ["1101031", "1101032", "1101033", "1101034", "1101035", "1101036", "1101037",
				"1101051", "1101052", "1101053", "1101054", "1101055"],  # fmt: skip
	"BCA": ["1101041", "1101042"],
	"Maybank": ["1101071", "1101072", "1101073", "1101074"],
	"BPR Danus": ["1101061"],
}

# Gudang fisik = gudang Accurate (lihat import_barang.GUDANG), ditambah gudang bawaan ERPNext yang tetap dipakai:
# Goods In Transit (padanan "Transit (AOL System)" Accurate), Work In Progress, dan Waste (baru, untuk residu).
# (nama gudang, warehouse_type)
GUDANG = [(g, None) for g in GUDANG_ACCURATE.values()] + [
	("Goods In Transit", "Transit"),
	("Work In Progress", None),
	("Waste", None),
]
# Alamat gudang dari master gudang Accurate. Gudang lain tidak beralamat di Accurate.
ALAMAT_GUDANG = {
	"CNG Kabil Lot 206 A": "Jl. Pattimura, Kawasan Industri Kabil Lot 206A, Kel. Kabil, Kec. Nongsa",
	"CNG Kabil Lot 206 B": "Jl. Pattimura, Kawasan Industri Kabil Lot 206B, Kel. Kabil, Kec. Nongsa",
}
# Nama lama gudang Accurate (dengan awalan huruf seperti di Accurate) → nama baru; site lama diganti nama.
GUDANG_NAMA_LAMA = {f"{h}. {g}": g for h, g in zip("ABCD", GUDANG_ACCURATE.values(), strict=True)}
# Gudang bawaan ERPNext yang digantikan gudang Accurate: dinonaktifkan selama kosong, tidak dihapus.
GUDANG_NONAKTIF = ["Stores", "Finished Goods"]
# Default Warehouse di Company. Bawaan setup wizard (Stores) ikut dinonaktifkan; tanpa diganti, barang tanpa gudang
# default (jasa, barang umum) mendapat gudang nonaktif itu dan PO/PI/SO/DN gagal disimpan ("Disabled Warehouse").
GUDANG_DEFAULT_COMPANY = "Utama"
# Item Group = daftar group klien (doc/Item.xlsx, lihat import_barang.GRUP_ITEM).
ITEM_GROUP = GRUP_ITEM
# Item Group bawaan setup wizard / initial_config lama dan kategori Accurate yang digantikan ITEM_GROUP: dihapus
# bila sudah tidak dipakai item.
ITEM_GROUP_LAMA = [
	"Raw Material", "Sub Assemblies", "Products", "Consumable", "Services", "Waste",
	"Plastic Scrap", "Granulate", "Metal Scrap", "Bank",
]  # fmt: skip
# Kategori pelanggan Accurate semuanya "Umum"; grup dibagi menurut mata uang (lihat setup/import_pelanggan.py).
CUSTOMER_GROUP = ["Lokal", "Ekspor"]
# Kategori pemasok Accurate (lihat setup/import_pemasok.py).
SUPPLIER_GROUP = ["Umum", "Jasa", "Bahan Baku", "Reimburse", "Bank", "Gaji"]
TAX_CATEGORY = ["Ekspor", "Dalam Kawasan FTZ", "Keluar Kawasan"]
TWC_NAME = "PPh 23 Jasa"
# Tarif PPh 23 berlaku terbuka sampai tanggal ini, supaya tidak berhenti terpotong di pergantian tahun buku.
TWC_SAMPAI = "2099-12-31"
# Kategori aset = empat akun aset tetap Accurate: (nama, akun aset, akumulasi penyusutan, beban penyusutan, umur bulan).
# Umur sementara memakai kelompok harta pajak (bangunan permanen 20 thn, Kelompok 2 8 thn, Kelompok 1 4 thn) sampai
# klien/konsultan pajak memutuskan; disusutkan garis lurus per bulan.
ASSET_CATEGORY = [
	("Gedung", "120002", "12000601", "600021", 240),
	("Kendaraan", "120003", "12000602", "600022", 96),
	("Mesin dan Peralatan", "120004", "12000603", "600023", 96),
	("Peralatan Kantor", "120005", "12000604", "600024", 48),
]
# Kategori lama yang digantikan ASSET_CATEGORY: dihapus bila belum dipakai aset/item.
ASSET_CATEGORY_LAMA = ["Mesin Produksi"]
# Satuan tambahan: (UOM, simbol, ke UOM, 1 UOM = nilai ke UOM, UOM Category). MT (metric ton) = satuan yang dipakai
# CNG untuk ton (keputusan 10 Des 2026).
SATUAN_KONVERSI = [("MT", "MT", "Kg", 1000, "Mass")]
# Location aset tetap (wajib di dokumen Asset dan di baris barang aset pada PR/PI). Keputusan 9 Des 2026.
LOCATION = ["Kantor", "Pabrik"]
# Mode of Payment: satu per rekening di BANK ("Transfer {nama akun}") plus kas berikut: (nama, nomor akun).
MOP_KAS = [("Cash", "110102"), ("Kas Kecil", "110101")]
# Mode of Payment bawaan ERPNext tanpa akun yang digantikan Transfer per rekening: dinonaktifkan.
MOP_NONAKTIF = ["Wire Transfer", "Bank Draft", "Credit Card"]

# Template pajak bawaan setup wizard ("{title} - {abbr}") yang dinonaktifkan. Wizard membuat kedua nama di
# Sales dan Purchase Taxes and Charges Template, dengan akun yang tertukar (template penjualan "Purchase Tax"
# memakai PPN Masukan, template pembelian "Sales Tax" memakai PPN Keluaran). Item Tax Template dengan nama yang
# sama (PPN 11%, tidak dipakai item mana pun) ikut dinonaktifkan. Tidak dihapus.
TEMPLATE_WIZARD_NONAKTIF = ["Sales Tax", "Purchase Tax"]


# ---------------------------------------------------------------------------------------------------------
# Kerangka


class Ctx:
	def __init__(self, mode, tanggal_d=None):
		self.mode = mode  # check | plan | apply
		self.d = getdate(tanggal_d) if tanggal_d else getdate(get_first_day(add_months(nowdate(), -1)))
		self.rows = []
		self.company = frappe.db.get_value("Company", {"abbr": ABBR}, "name")
		self.cost_center = None
		self.fy = None

	@property
	def write(self):
		return self.mode == "apply"

	def acc(self, account_name):
		return f"{account_name} - {ABBR}"

	def add(self, bagian, item, status, ket=""):
		aksi = {
			"check": {"OK": "", "KURANG": "", "BERBEDA": ""},
			"plan": {"OK": "-", "KURANG": "buat", "BERBEDA": "ubah"},
			"apply": {"OK": "-", "KURANG": "dibuat", "BERBEDA": "diubah"},
		}[self.mode].get(status, "")
		self.rows.append((bagian, item, status, aksi, ket))


def _same(actual, expected):
	if isinstance(expected, bool):
		expected = int(expected)
	if isinstance(expected, int | float):
		return abs(flt(actual) - flt(expected)) < 1e-9
	return cstr(actual) == cstr(expected)


def _show(v):
	v = cstr(v)
	return f"'{v}'" if v else "(kosong)"


def _clean(d):
	return {k: (None if v == "" else v) for k, v in d.items()}


class Exact:
	"""Isi tabel anak harus persis `rows` (urutan dan field `fields`)."""

	def __init__(self, table, fields, rows, extra=None):
		self.table, self.fields, self.rows, self.extra = table, fields, rows, extra or {}

	def diff(self, doc):
		actual = doc.get(self.table) or []
		ok = len(actual) == len(self.rows) and all(
			_same(a.get(f), r.get(f)) for a, r in zip(actual, self.rows, strict=False) for f in self.fields
		)
		if ok:
			return []
		fmt = lambda rows: "; ".join("/".join(cstr(r.get(f)) for f in self.fields) for r in rows) or "-"  # noqa: E731
		return [f"{self.table}: [{fmt(actual)}] → [{fmt(self.rows)}]"]

	def describe(self):
		return f"{self.table}=[" + "; ".join("/".join(cstr(r.get(f)) for f in self.fields) for r in self.rows) + "]"

	def apply(self, doc):
		doc.set(self.table, [])
		for r in self.rows:
			doc.append(self.table, _clean({**self.extra, **r}))


class Keyed:
	"""Harus ada baris dengan kunci `key` dan nilai `values`; baris lain dibiarkan."""

	def __init__(self, table, key, values):
		self.table, self.key, self.values = table, key, values

	def _find(self, doc):
		for r in doc.get(self.table) or []:
			if all(_same(r.get(k), v) for k, v in self.key.items()):
				return r

	def diff(self, doc):
		r = self._find(doc)
		label = ", ".join(cstr(v) for v in self.key.values())
		if not r:
			return [f"{self.table}: baris [{label}] belum ada"]
		return [
			f"{self.table}[{label}].{f}: {_show(r.get(f))} → {_show(v)}"
			for f, v in self.values.items()
			if not _same(r.get(f), v)
		]

	def describe(self):
		vals = ", ".join(f"{f}={cstr(v)}" for f, v in self.values.items())
		return f"{self.table}[{', '.join(cstr(v) for v in self.key.values())}]" + (f": {vals}" if vals else "")

	def apply(self, doc):
		r = self._find(doc)
		if r:
			r.update(_clean(self.values))
		else:
			doc.append(self.table, _clean({**self.key, **self.values}))


def ensure_doc(
	ctx, bagian, label, doctype, name=None, values=None, *, lookup=None, insert=None, tables=(), ket_ok=""
):
	values = values or {}
	if not name and lookup:
		name = frappe.db.get_value(doctype, lookup, "name")
	if not (name and frappe.db.exists(doctype, name)):
		desc = [f"{f}={cstr(v)}" for f, v in values.items() if v not in ("", None)]
		desc += [d for d in (t.describe() for t in tables) if d]
		ctx.add(bagian, label, "KURANG", "; ".join(desc))
		if ctx.write:
			doc = frappe.get_doc({"doctype": doctype, **_clean(insert or {}), **_clean(values)})
			for t in tables:
				t.apply(doc)
			doc.insert()
			return doc.name
		return name

	doc = frappe.get_doc(doctype, name)
	diffs = [f"{f}: {_show(doc.get(f))} → {_show(v)}" for f, v in values.items() if not _same(doc.get(f), v)]
	for t in tables:
		diffs += t.diff(doc)
	if not diffs:
		ctx.add(bagian, label, "OK", ket_ok)
		return name
	ctx.add(bagian, label, "BERBEDA", "; ".join(diffs))
	if ctx.write:
		for f, v in values.items():
			doc.set(f, None if v == "" else v)
		for t in tables:
			t.apply(doc)
		doc.save()
	return name


def ensure_fields(ctx, bagian, doctype, name, fields, single_via_db=False):
	"""Satu baris laporan per field. `fields`: [(fieldname, nilai, label)]."""
	if name:
		doc = frappe.get_doc(doctype, name)
	else:
		doc = frappe.get_single(doctype)
	changed = []
	for f, v, label in fields:
		actual = doc.get(f)
		if _same(actual, v):
			ctx.add(bagian, label, "OK", _show(v))
		else:
			ctx.add(bagian, label, "BERBEDA", f"{f}: {_show(actual)} → {_show(v)}")
			changed.append((f, v))
	if not (ctx.write and changed):
		return
	if single_via_db:
		for f, v in changed:
			frappe.db.set_single_value(doctype, f, v)
	else:
		for f, v in changed:
			doc.set(f, v)
		doc.save()


def akun(ctx, nomor):
	"""Nama akun company dari nomornya; berhenti bila tidak ada."""
	name = frappe.db.get_value("Account", {"company": ctx.company, "account_number": nomor}, "name")
	if not name:
		frappe.throw(f"Berhenti: akun nomor {nomor} tidak ada di company {ctx.company}")
	return name


def resolve(ctx, key):
	return akun(ctx, AKUN[key])


def mata_uang_aktif(ctx):
	"""Mata uang akun valas company ditambah mata uang yang kursnya diambil harian (cng_custom/kurs_harian.py)."""
	valas = frappe.get_all(
		"Account",
		filters={"company": ctx.company, "account_currency": ("not in", ["", "IDR"])},
		pluck="account_currency",
		distinct=True,
	)
	return sorted(set(valas) | set(MATA_UANG_KURS_HARIAN))


# ---------------------------------------------------------------------------------------------------------
# Langkah


def step_preflight(ctx):
	problems = []
	if not frappe.is_setup_complete():
		problems.append("setup wizard belum selesai")
	if not ctx.company:
		problems.append(f"company dengan abbr {ABBR} tidak ada")
	elif frappe.db.get_value("Company", ctx.company, "default_currency") != "IDR":
		problems.append(f"mata uang company {ctx.company} bukan IDR")
	if "cng_custom" not in frappe.get_installed_apps():
		problems.append("app cng_custom belum terpasang")
	if not frappe.db.exists("Custom Field", {"dt": "Stock Entry", "fieldname": "cng_qty_susut"}):
		problems.append("custom field Stock Entry.cng_qty_susut tidak ada (jalankan bench migrate)")
	if problems:
		frappe.throw("Berhenti: " + "; ".join(problems))
	ctx.cost_center = frappe.db.get_value("Company", ctx.company, "cost_center")


def step_settings(ctx):
	b = "Settings"
	ensure_fields(
		ctx,
		b,
		"Stock Settings",
		None,
		[
			("valuation_method", "FIFO", "Stock Settings: default valuation method"),
			# Nomor lot (Batch) tidak dipakai (keputusan 7 Des 2026).
			("enable_serial_and_batch_no_for_item", 0, "Stock Settings: Serial/Batch No nonaktif dulu (v16)"),
			("use_serial_batch_fields", 1, "Stock Settings: use_serial_batch_fields"),
			("allow_negative_stock", 0, "Stock Settings: allow negative stock"),
			("do_not_use_batchwise_valuation", 0, "Batch: valuasi per batch untuk batch baru"),
			# Bila aktif, transaksi IDR pertama per item membuat Item Price di Standard Buying/Selling, lalu transaksi
			# berikutnya membaca harga itu sebagai price_list_rate dan mencatat selisihnya sebagai diskon/margin.
			# Field Price List disembunyikan di form, jadi efek ini tidak terlihat oleh user.
			("auto_insert_price_list_rate_if_missing", 0, "Stock Settings: jangan buat Item Price otomatis"),
		],
	)
	ensure_fields(
		ctx,
		b,
		"Buying Settings",
		None,
		[
			("maintain_same_rate", 0, "Buying Settings: maintain same rate"),
			# Dibiarkan default ERPNext (ditagih) atas keputusan 2 Des 2026. Catatan: kombinasi ditagih tetapi bernilai 0
			# meninggalkan saldo debit di akun Stock Received But Not Billed sebesar nilai barang yang ditolak.
			("bill_for_rejected_quantity_in_purchase_invoice", 1, "Buying Settings: barang ditolak tetap ditagih"),
			("set_valuation_rate_for_rejected_materials", 0, "Buying Settings: barang ditolak bernilai 0"),
		],
	)
	ensure_fields(
		ctx,
		b,
		"Company",
		ctx.company,
		[
			("enable_perpetual_inventory", 1, "Company: perpetual inventory"),
			("valuation_method", "FIFO", "Company: default valuation method (v16)"),
		],
	)


def step_fiscal_year(ctx):
	fy = frappe.db.get_value(
		"Fiscal Year",
		{"year_start_date": ("<=", ctx.d), "year_end_date": (">=", ctx.d), "disabled": 0},
		["name", "year_start_date", "year_end_date"],
		as_dict=True,
	)
	start, end = getdate(f"{ctx.d.year}-01-01"), getdate(f"{ctx.d.year}-12-31")
	if fy and (getdate(fy.year_start_date), getdate(fy.year_end_date)) != (start, end):
		frappe.throw(f"Berhenti: fiscal year {fy.name} yang mencakup D bukan Januari–Desember")
	name = ensure_doc(
		ctx,
		"Fiscal Year",
		f"Fiscal year {ctx.d.year} + company {ABBR}",
		"Fiscal Year",
		fy.name if fy else None,
		insert={"year": str(ctx.d.year), "year_start_date": start, "year_end_date": end},
		tables=[Keyed("companies", {"company": ctx.company}, {})],
		ket_ok=f"{start} s.d. {end}",
	)
	ctx.fy = frappe._dict(name=name or str(ctx.d.year), start=start, end=end)


def step_accounts(ctx):
	b = "Akun"
	for key in AKUN:
		ctx.add(b, f"Pakai [{key}]", "OK", resolve(ctx, key))

	for number, account_name, parent_key, account_type, currency in AKUN_BARU:
		parent = resolve(ctx, parent_key)
		values = {"parent_account": parent, "account_type": account_type or ""}
		if currency:
			values["account_currency"] = currency
		ensure_doc(
			ctx,
			b,
			ctx.acc(f"{number} - {account_name}"),
			"Account",
			lookup={"company": ctx.company, "account_number": number, "is_group": 0},
			values=values,
			insert={"account_name": account_name, "account_number": number, "company": ctx.company, "is_group": 0},
			ket_ok=f"di {parent}",
		)

	for prefix, account_type in AKUN_UANG_MUKA:
		names = frappe.get_all(
			"Account",
			filters={"company": ctx.company, "is_group": 0, "account_name": ("like", f"{prefix}%")},
			pluck="name",
			order_by="account_number",
		)
		if not names:
			frappe.throw(f"Berhenti: tidak ada akun '{prefix} ...'")
		for name in names:
			ensure_doc(ctx, b, f"{name} bertipe {account_type}", "Account", name, {"account_type": account_type})

	fields = [
		("exchange_gain_loss_account", resolve(ctx, "selisih_kurs"), "Company: exchange gain/loss account"),
		(
			"unrealized_exchange_gain_loss_account",
			resolve(ctx, "selisih_kurs_belum"),
			"Company: unrealized exchange gain/loss",
		),
		("disposal_account", resolve(ctx, "disposal"), "Company: laba/rugi pelepasan aset"),
		("accumulated_depreciation_account", resolve(ctx, "akum_penyusutan"), "Company: accumulated depreciation"),
		("depreciation_expense_account", resolve(ctx, "beban_penyusutan"), "Company: depreciation expense"),
	]
	fields += [(f, akun(ctx, nomor), f"Company: {f}") for f, nomor in DEFAULT_COMPANY]
	fields.append(
		("default_bank_account", akun(ctx, BANK_DEFAULT) if BANK_DEFAULT else None, "Company: default bank account")
	)
	fields += [
		("book_advance_payments_in_separate_party_account", 1, "Company: uang muka di akun terpisah"),
		("default_advance_received_account", resolve(ctx, "dp_penjualan"), "Company: akun DP penjualan"),
		("default_advance_paid_account", resolve(ctx, "uang_muka_pembelian"), "Company: akun uang muka pembelian"),
	]
	ensure_fields(ctx, "Company", "Company", ctx.company, fields)
	# v16 tidak punya field company "Expenses Included In Valuation"; cukup pastikan akun bertipe itu ada
	eiiv = resolve(ctx, "eiiv")
	ok = frappe.db.get_value("Account", eiiv, "account_type") == "Expenses Included In Valuation"
	ctx.add("Company", "Expenses Included In Valuation (tipe akun)", "OK" if ok else "BERBEDA", eiiv)


def step_akun_ekstra(ctx):
	"""Hapus akun tanpa nomor (bukan dari COA Accurate) setelah rujukannya dipindah; lihat RUJUKAN_AKUN."""
	b = "Akun"
	ekstra = frappe.get_all(
		"Account",
		filters={"company": ctx.company, "account_number": ("is", "not set")},
		fields=["name", "account_name", "is_group", "parent_account"],
		order_by="is_group, lft desc",  # ledger dulu, lalu grup dari yang paling dalam
	)
	if not ekstra:
		ctx.add(b, "Akun tanpa nomor (dibuat importer)", "OK", "tidak ada")
		return
	dihapus = set()
	for a in ekstra:
		label = f"Akun tanpa nomor {a.name}"
		if a.is_group:
			sisa = [c for c in frappe.get_all("Account", {"parent_account": a.name}, pluck="name") if c not in dihapus]
			if sisa:
				ctx.add(b, label, "BERBEDA", f"grup masih berisi {', '.join(sisa)}; periksa manual")
				continue
			ctx.add(b, label, "BERBEDA", "hapus (grup kosong)")
		else:
			if frappe.db.exists("GL Entry", {"account": a.name}):
				ctx.add(b, label, "BERBEDA", "sudah ada GL Entry; tidak dihapus, periksa manual")
				continue
			pengganti = frappe.db.get_value(
				"Account",
				{"company": ctx.company, "account_name": a.account_name, "is_group": 0, "account_number": ("is", "set")},
				"name",
			)
			if not pengganti:
				ctx.add(b, label, "BERBEDA", "tidak ada akun Accurate bernama sama; periksa manual")
				continue
			rujukan = [
				(parent_dt, parent, f)
				for parent_dt, child_dt, f in RUJUKAN_AKUN
				for parent in frappe.get_all(child_dt, {f: a.name, "parenttype": parent_dt}, pluck="parent", distinct=True)
			]
			ket = f"hapus; rujukan → {pengganti}: " + (", ".join(p for _, p, _ in rujukan) or "-")
			ctx.add(b, label, "BERBEDA", ket)
			if ctx.write:
				for parent_dt, parent, f in rujukan:
					doc = frappe.get_doc(parent_dt, parent)
					for t in doc.taxes:
						if t.get(f) == a.name:
							t.set(f, pengganti)
							if t.get("description") == a.name:
								t.description = pengganti
					doc.save()
		dihapus.add(a.name)
		if ctx.write:
			frappe.delete_doc("Account", a.name)


def step_currency(ctx):
	b = "Kurs"
	for cur in mata_uang_aktif(ctx):
		ensure_doc(ctx, b, f"Currency {cur} aktif", "Currency", cur, {"enabled": 1})
	# Kurs diisi job harian cng_custom.kurs_harian (kurs tengah BI) sebagai record Currency Exchange; pengambilan bawaan ERPNext
	# (on-demand, hanya disimpan di cache) dimatikan.
	# disimpan lewat set_single_value: save() dokumen ini memvalidasi ke API kurs di internet
	ensure_fields(
		ctx,
		b,
		"Currency Exchange Settings",
		None,
		[("disabled", 1, "Currency Exchange Settings: ambil kurs otomatis nonaktif")],
		single_via_db=True,
	)


def step_tax(ctx):
	b = "Pajak"
	for cat in TAX_CATEGORY:
		ensure_doc(ctx, b, f"Tax Category {cat}", "Tax Category", cat, {"disabled": 0}, insert={"title": cat})

	ppn_k, ppn_m = resolve(ctx, "ppn_keluaran"), resolve(ctx, "ppn_masukan")
	sales = [
		("Ekspor", "Ekspor", []),
		("Dalam Kawasan FTZ", "Dalam Kawasan FTZ", []),
		(
			"PPN Keluaran 11%",
			"Keluar Kawasan",
			[
				{
					"charge_type": "On Net Total",
					"account_head": ppn_k,
					"rate": 11,
					"description": "PPN 12% × DPP nilai lain 11/12 (efektif 11%)",
				}
			],
		),
	]
	purchase = [
		("Tanpa PPN", "Dalam Kawasan FTZ", []),
		(
			"PPN Masukan 11%",
			"Keluar Kawasan",
			[
				{
					"category": "Total",
					"add_deduct_tax": "Add",
					"charge_type": "On Net Total",
					"account_head": ppn_m,
					"rate": 11,
				}
			],
		),
	]
	templates = []
	for tax_type, doctype, rows_spec, fields, extra in (
		("Sales", "Sales Taxes and Charges Template", sales,
			["charge_type", "account_head", "rate", "description"], {"cost_center": ctx.cost_center}),
		("Purchase", "Purchase Taxes and Charges Template", purchase,
			["category", "add_deduct_tax", "charge_type", "account_head", "rate"],
			{"cost_center": ctx.cost_center, "description": "PPN Masukan 11%"}),
	):  # fmt: skip
		for title, cat, rows in rows_spec:
			name = ensure_doc(
				ctx,
				b,
				f"{tax_type} template {title}",
				doctype,
				ctx.acc(title),
				{"company": ctx.company, "tax_category": cat},
				insert={"title": title},
				tables=[Exact("taxes", fields, rows, extra)],
			)
			templates.append((tax_type, name or ctx.acc(title), cat))

	for tax_type, template, cat in templates:
		tfield = "sales_tax_template" if tax_type == "Sales" else "purchase_tax_template"
		key = {"tax_type": tax_type, tfield: template, "company": ctx.company}
		ensure_doc(
			ctx,
			b,
			f"Tax Rule {tax_type} → {template}",
			"Tax Rule",
			lookup=key,
			values={"tax_category": cat},
			insert=key,
		)

	ensure_doc(
		ctx,
		b,
		f"Tax Withholding Category {TWC_NAME}",
		"Tax Withholding Category",
		TWC_NAME,
		{"category_name": TWC_NAME},
		insert={"name": TWC_NAME},
		tables=[
			Keyed(
				"rates",
				{"from_date": _awal_tarif_pph23(ctx)},
				{"to_date": TWC_SAMPAI, "tax_withholding_rate": 2, "single_threshold": 0, "cumulative_threshold": 0},
			),
			Keyed("accounts", {"company": ctx.company}, {"account": resolve(ctx, "pph23")}),
		],
	)

	for tax_type, doctype in (
		("Sales", "Sales Taxes and Charges Template"),
		("Purchase", "Purchase Taxes and Charges Template"),
		("Item", "Item Tax Template"),
	):
		for title in TEMPLATE_WIZARD_NONAKTIF:
			name = ctx.acc(title)
			label = f"{tax_type} template bawaan {title} nonaktif"
			if frappe.db.exists(doctype, name):
				ensure_fields(ctx, b, doctype, name, [("disabled", 1, label)])
			else:
				ctx.add(b, label, "OK", "tidak ada")


def _awal_tarif_pph23(ctx):
	"""Awal baris tarif PPh 23: baris yang sudah mencakup awal tahun buku dipakai (lalu diperpanjang sampai
	TWC_SAMPAI) agar tidak muncul baris kedua yang tumpang tindih; bila tidak ada, mulai dari awal tahun buku."""
	for r in frappe.get_all(
		"Tax Withholding Rate",
		filters={"parent": TWC_NAME, "parenttype": "Tax Withholding Category"},
		fields=["from_date", "to_date"],
	):
		if getdate(r.from_date) <= getdate(ctx.fy.start) <= getdate(r.to_date):
			return getdate(r.from_date)
	return ctx.fy.start


def step_warehouse_group_uom(ctx):
	parent = ctx.acc("All Warehouses")
	tertunda = set()  # gudang baru yang (di dry-run/check) akan muncul lewat ganti nama
	for lama, baru in GUDANG_NAMA_LAMA.items():
		old, new = ctx.acc(lama), ctx.acc(baru)
		if not frappe.db.exists("Warehouse", old):
			continue
		label = f"{old} → {new}"
		if frappe.db.exists("Warehouse", new):
			ctx.add("Gudang", label, "BERBEDA", "keduanya ada: periksa manual")
			continue
		ctx.add("Gudang", label, "BERBEDA", "ganti nama")
		if ctx.write:
			frappe.rename_doc("Warehouse", old, new, force=True, show_alert=False)
			frappe.db.set_value("Warehouse", new, "warehouse_name", baru)
		else:
			tertunda.add(baru)
	for wh, wh_type in GUDANG:
		if wh in tertunda:
			continue
		values = {"company": ctx.company, "parent_warehouse": parent, "is_group": 0, "disabled": 0}
		if wh_type:
			values["warehouse_type"] = wh_type
		if wh in ALAMAT_GUDANG:
			values.update(address_line_1=ALAMAT_GUDANG[wh], city="Batam", state="Kepulauan Riau")
		ensure_doc(
			ctx,
			"Gudang",
			ctx.acc(wh),
			"Warehouse",
			ctx.acc(wh),
			values,
			insert={"warehouse_name": wh},
		)
	for wh in GUDANG_NONAKTIF:
		name = ctx.acc(wh)
		label = f"{name} nonaktif"
		if not frappe.db.exists("Warehouse", name):
			ctx.add("Gudang", label, "OK", "tidak ada")
		elif frappe.db.exists("Stock Ledger Entry", {"warehouse": name, "is_cancelled": 0}):
			ctx.add("Gudang", label, "BERBEDA", "sudah ada transaksi stok: periksa manual")
		else:
			ensure_fields(ctx, "Gudang", "Warehouse", name, [("disabled", 1, label)])
	ensure_fields(
		ctx,
		"Gudang",
		"Company",
		ctx.company,
		[("default_warehouse", ctx.acc(GUDANG_DEFAULT_COMPANY), "Default Warehouse Company")],
	)
	for g in ITEM_GROUP:
		ensure_doc(
			ctx,
			"Item Group",
			g,
			"Item Group",
			g,
			{"parent_item_group": "All Item Groups", "is_group": 0},
			insert={"item_group_name": g},
		)
	for g in ITEM_GROUP_LAMA:
		label = f"Item Group {g} (lama)"
		if not frappe.db.exists("Item Group", g):
			ctx.add("Item Group", label, "OK", "tidak ada")
		elif frappe.db.exists("Item", {"item_group": g}) or frappe.db.exists("Item Group", {"parent_item_group": g}):
			ctx.add("Item Group", label, "BERBEDA", "masih dipakai item: periksa manual")
		else:
			ctx.add("Item Group", label, "BERBEDA", "hapus: digantikan Item Group klien")
			if ctx.write:
				frappe.delete_doc("Item Group", g)
	ensure_doc(ctx, "UOM", "UOM Kg (boleh desimal)", "UOM", "Kg", {"must_be_whole_number": 0})
	ensure_doc(ctx, "UOM", "UOM Nos", "UOM", "Nos", {}, insert={"uom_name": "Nos"})
	# Satuan Accurate yang belum ada padanannya di ERPNext (lihat setup/import_barang.py)
	for u in SATUAN_BARU:
		ensure_doc(ctx, "UOM", f"UOM {u}", "UOM", u, {"enabled": 1, "must_be_whole_number": 0}, insert={"uom_name": u})
	# Satuan tambahan dan konversi umumnya (UOM Conversion Factor), berlaku untuk semua barang bersatuan stok to_uom
	# walau tabel konversi item tidak memuatnya.
	for u, simbol, ke, nilai, kategori in SATUAN_KONVERSI:
		ensure_doc(
			ctx,
			"UOM",
			f"UOM {u}",
			"UOM",
			u,
			{"enabled": 1, "must_be_whole_number": 0, "symbol": simbol, "category": kategori},
			insert={"uom_name": u},
		)
		ensure_doc(
			ctx,
			"UOM",
			f"Konversi 1 {u} = {nilai:g} {ke}",
			"UOM Conversion Factor",
			lookup={"from_uom": u, "to_uom": ke},
			values={"value": nilai, "category": kategori},
			insert={"from_uom": u, "to_uom": ke},
		)
	for g in CUSTOMER_GROUP:
		ensure_doc(
			ctx,
			"Customer Group",
			g,
			"Customer Group",
			g,
			{"parent_customer_group": "All Customer Groups", "is_group": 0},
			insert={"customer_group_name": g},
		)
	for g in SUPPLIER_GROUP:
		ensure_doc(
			ctx,
			"Supplier Group",
			g,
			"Supplier Group",
			g,
			{"parent_supplier_group": "All Supplier Groups", "is_group": 0},
			insert={"supplier_group_name": g},
		)


def step_asset_category(ctx):
	for nama, aset, akum, beban, bulan in ASSET_CATEGORY:
		ensure_doc(
			ctx,
			"Aset",
			f"Asset Category {nama}",
			"Asset Category",
			nama,
			{"enable_cwip_accounting": 0},
			insert={"asset_category_name": nama},
			tables=[
				Keyed(
					"accounts",
					{"company_name": ctx.company},
					{
						"fixed_asset_account": akun(ctx, aset),
						"accumulated_depreciation_account": akun(ctx, akum),
						"depreciation_expense_account": akun(ctx, beban),
					},
				),
				Exact(
					"finance_books",
					["finance_book", "depreciation_method", "total_number_of_depreciations", "frequency_of_depreciation"],
					[
						{
							"finance_book": "",
							"depreciation_method": "Straight Line",
							"total_number_of_depreciations": bulan,
							"frequency_of_depreciation": 1,
						}
					],
				),
			],
			ket_ok=f"{akun(ctx, aset)}, {bulan // 12} thn",
		)
	for nama in ASSET_CATEGORY_LAMA:
		label = f"Asset Category {nama} (lama)"
		if not frappe.db.exists("Asset Category", nama):
			ctx.add("Aset", label, "OK", "tidak ada")
		elif frappe.db.exists("Asset", {"asset_category": nama}) or frappe.db.exists("Item", {"asset_category": nama}):
			ctx.add("Aset", label, "BERBEDA", "masih dipakai aset/item: periksa manual")
		else:
			ctx.add("Aset", label, "BERBEDA", "hapus: digantikan kategori per akun aset")
			if ctx.write:
				frappe.delete_doc("Asset Category", nama)


def step_location(ctx):
	for nama in LOCATION:
		ensure_doc(ctx, "Aset", f"Location {nama}", "Location", nama, {"is_group": 0}, insert={"location_name": nama})


def step_bank_account(ctx):
	b = "Bank"
	for bank, nomor_list in BANK.items():
		ensure_doc(ctx, b, f"Bank {bank}", "Bank", bank, insert={"bank_name": bank})
		for nomor in nomor_list:
			account = akun(ctx, nomor)
			account_name = frappe.db.get_value("Account", account, "account_name")
			ensure_doc(
				ctx,
				b,
				f"Bank Account {account_name} - {bank}",
				"Bank Account",
				lookup={"account": account},
				values={
					"bank": bank,
					"company": ctx.company,
					"is_company_account": 1,
					"account": account,
					"disabled": 0,
				},
				insert={"account_name": account_name},
				ket_ok=account,
			)


def step_mode_of_payment(ctx):
	"""Satu Mode of Payment per rekening bank (akun terisi otomatis di Payment Entry), plus kas."""
	b = "Mode of Payment"
	daftar = [(nama, nomor, "Cash") for nama, nomor in MOP_KAS]
	for nomor_list in BANK.values():
		for nomor in nomor_list:
			account_name = frappe.db.get_value("Account", akun(ctx, nomor), "account_name")
			daftar.append((f"Transfer {account_name}", nomor, "Bank"))
	for nama, nomor, tipe in daftar:
		ensure_doc(
			ctx,
			b,
			nama,
			"Mode of Payment",
			nama,
			{"type": tipe, "enabled": 1},
			insert={"mode_of_payment": nama},
			tables=[Keyed("accounts", {"company": ctx.company}, {"default_account": akun(ctx, nomor)})],
			ket_ok=akun(ctx, nomor),
		)
	for nama in MOP_NONAKTIF:
		if frappe.db.exists("Mode of Payment", nama):
			ensure_fields(ctx, b, "Mode of Payment", nama, [("enabled", 0, f"{nama} nonaktif")])
		else:
			ctx.add(b, f"{nama} nonaktif", "OK", "tidak ada")


def step_kop(ctx):
	"""Letter Head CNG (kop SVG dari app) sebagai default; letter head generik setup wizard dinonaktifkan."""
	from cng_custom.setup import kop

	sudah = frappe.db.get_value("Letter Head", kop.NAMA, ["is_default", "disabled"], as_dict=True)
	company_ok = frappe.db.get_value("Company", ctx.company, "default_letter_head") == kop.NAMA
	lama_aktif = [n for n in kop.LETTER_HEAD_LAMA if frappe.db.get_value("Letter Head", n, "disabled") == 0]
	if not sudah:
		status = "KURANG"
	elif sudah.is_default and not sudah.disabled and company_ok and not lama_aktif:
		status = "OK"
	else:
		status = "BERBEDA"
	ket = "default company + nonaktifkan " + ", ".join(lama_aktif) if lama_aktif else "default company"
	ctx.add("Kop", f"Letter Head {kop.NAMA}", status, ket)
	if ctx.write and status != "OK":
		kop.pasang()


def step_payment_request(ctx):
	"""DP ke supplier: Purchase mengajukan lewat Payment Request, Accounts membayar (lihat setup/payment_request.py)."""
	from cng_custom.setup import payment_request as prq

	b = "Payment Request"
	doctype, field, nilai = prq.SETTING
	ensure_fields(
		ctx, b, doctype, None,
		[(field, nilai, "Accounts Settings: Amount Payment Request bisa diisi nominal DP")],
		single_via_db=True,
	)
	kurang = dict(prq.kurang())
	for role, hak in prq.HAK.items():
		if role in kurang:
			ctx.add(b, f"Hak {role}", "KURANG", "belum: " + ", ".join(kurang[role]))
		else:
			ctx.add(b, f"Hak {role}", "OK", ", ".join(hak))
	if ctx.write and kurang:
		prq.pasang_hak()


def step_karyawan(ctx):
	"""Master Employee dikelola Accounts: hak baca/ubah/buat (lihat setup/karyawan.py)."""
	from cng_custom.setup import karyawan

	b = "Employee"
	kurang = dict(karyawan.kurang())
	for role, hak in karyawan.HAK.items():
		if role in kurang:
			ctx.add(b, f"Hak {role}", "KURANG", "belum: " + ", ".join(kurang[role]))
		else:
			ctx.add(b, f"Hak {role}", "OK", ", ".join(hak))
	if ctx.write and kurang:
		karyawan.pasang()


STEPS = [
	step_preflight,
	step_settings,
	step_fiscal_year,
	step_currency,
	step_accounts,
	step_akun_ekstra,
	step_tax,
	step_warehouse_group_uom,
	step_asset_category,
	step_location,
	step_bank_account,
	step_mode_of_payment,
	step_payment_request,
	step_karyawan,
	step_kop,
]


def _run(ctx):
	for step in STEPS:
		step(ctx)


def _print(ctx):
	judul = {"check": "CHECK", "plan": "DRY RUN (tidak ada yang ditulis)", "apply": "APPLY"}[ctx.mode]
	print(f"\n=== CNG initial config — {judul} ===")
	print(f"Company : {ctx.company}")
	print(f"Tanggal D: {ctx.d}")
	print()
	w_b = max(len(r[0]) for r in ctx.rows)
	w_i = max(len(r[1]) for r in ctx.rows)
	show_aksi = ctx.mode != "check"
	head = f"{'No':>3}  {'Bagian':<{w_b}}  {'Item':<{w_i}}  {'Status':<8}" + ("  Aksi  " if show_aksi else "") + "  Keterangan"
	print(head)
	print("-" * min(len(head) + 40, 200))
	for i, (bagian, item, status, aksi, ket) in enumerate(ctx.rows, 1):
		line = f"{i:>3}  {bagian:<{w_b}}  {item:<{w_i}}  {status:<8}"
		if show_aksi:
			line += f"  {aksi:<6}"
		print(f"{line}  {ket}")
	counts = {}
	for r in ctx.rows:
		counts[r[2]] = counts.get(r[2], 0) + 1
	print("\nRingkasan: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))


def apply(dry_run=True, tanggal_d=None):
	if isinstance(dry_run, str):
		dry_run = dry_run.strip().lower() not in ("0", "false", "no")
	ctx = Ctx("plan" if dry_run else "apply", tanggal_d)
	try:
		_run(ctx)
	except Exception:
		frappe.db.rollback()
		_print_partial(ctx)
		raise
	if dry_run:
		frappe.db.rollback()
	else:
		frappe.db.commit()
		frappe.clear_cache()
	_print(ctx)


def check(tanggal_d=None):
	ctx = Ctx("check", tanggal_d)
	_run(ctx)
	frappe.db.rollback()
	_print(ctx)


def _print_partial(ctx):
	if ctx.rows:
		print("\n(Gagal di tengah jalan; semua perubahan di-rollback. Langkah yang sudah diproses:)")
		_print(ctx)


# ---------------------------------------------------------------------------------------------------------
# Sebelum Chart of Accounts Importer


def siapkan_import_coa(dry_run=True, company=None):
	"""Bersihkan sisa setup wizard yang membuat Chart of Accounts Importer gagal. Jalankan SEBELUM upload COA.

	Importer (``unset_existing_data``) menghapus semua akun company, tetapi Item Tax Template bawaan wizard
	Indonesia ("Sales Tax"/"Purchase Tax", PPN 11%) tidak ikut dihapus dan masih menunjuk ke akun PPN Masukan /
	PPN Keluaran → "Cannot delete or cancel because Account PPN Masukan - CNG is linked with Item Tax Template".
	Template itu tidak dipakai CNG (lihat ``TEMPLATE_WIZARD_NONAKTIF``), jadi dihapus. Item Tax Template yang sudah
	dipasang di Item/Item Group tidak disentuh dan membuat perintah ini berhenti.

	    bench --site SITE execute cng_custom.setup.initial_config.siapkan_import_coa                          # dry-run
	    bench --site SITE execute cng_custom.setup.initial_config.siapkan_import_coa --kwargs "{'dry_run': False}"
	"""
	if isinstance(dry_run, str):
		dry_run = dry_run.strip().lower() not in ("0", "false", "no")
	company = company or frappe.db.get_value("Company", {"abbr": ABBR}, "name")
	if not company:
		frappe.throw(f"Company dengan abbr {ABBR} tidak ada")
	if frappe.db.exists("GL Entry", {"company": company}):
		frappe.throw(f"Company {company} sudah punya GL Entry; Chart of Accounts Importer tidak bisa dipakai")

	templates = frappe.get_all("Item Tax Template", filters={"company": company}, pluck="name", order_by="name")
	dipakai = {
		r.item_tax_template: f"{r.parenttype} {r.parent}"
		for r in frappe.get_all(
			"Item Tax",
			filters={"item_tax_template": ["in", templates or [""]]},
			fields=["item_tax_template", "parenttype", "parent"],
		)
	}
	if dipakai:
		frappe.throw("Item Tax Template masih dipakai: " + "; ".join(f"{t} ({p})" for t, p in dipakai.items()))

	print(f"\n=== Persiapan Chart of Accounts Importer — {'DRY RUN' if dry_run else 'APPLY'} ===")
	print(f"Company: {company}")
	for name in templates:
		print(f"  Item Tax Template {name}: {'akan dihapus' if dry_run else 'dihapus'}")
		if not dry_run:
			frappe.delete_doc("Item Tax Template", name, ignore_permissions=True)
	if not templates:
		print("  Tidak ada Item Tax Template; siap import COA.")
	if dry_run:
		frappe.db.rollback()
	else:
		frappe.db.commit()
		print("Selesai; lanjut upload COA di Chart of Accounts Importer.")
