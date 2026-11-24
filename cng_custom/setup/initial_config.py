"""Konfigurasi awal ERPNext v16 untuk PT Cakra Niaga Gunatama (CNG).

Pemakaian (dari folder bench):

    bench --site cng.localhost execute cng_custom.setup.initial_config.apply --kwargs "{'dry_run': True}"
    bench --site cng.localhost execute cng_custom.setup.initial_config.apply --kwargs "{'dry_run': False}"
    bench --site cng.localhost execute cng_custom.setup.initial_config.check

Opsional: ``'tanggal_d': '2026-10-01'`` (default: tanggal 1 bulan sebelumnya).

Semua langkah idempoten: record dicari berdasarkan nama atau kunci, dibuat bila belum ada, dan bila sudah ada
dengan nilai berbeda hanya field yang disebut di spesifikasi yang diperbarui. Pemetaan akun ke chart of accounts
site dan perbedaan dari spesifikasi dicatat di ``docs/v16_findings.md`` bagian 10 (app cng_poc).

Tidak membuat Item, Supplier, Customer, atau Territory: master data itu diisi terpisah.
"""

import frappe
from frappe.utils import add_days, add_months, cstr, flt, get_first_day, getdate, nowdate

ABBR = "CNG"

# Kurs USD -> IDR: (selisih hari dari D, kurs)
KURS_USD_IDR = [(0, 16500), (6, 16500), (7, 16500), (8, 16550), (10, 16600)]

# Akun yang dipakai ulang dari "Indonesia - Chart of Accounts" (chart site ini, dipilih di setup wizard).
# Ditulis tanpa akhiran " - CNG". Berbentuk list agar kandidat cadangan bisa ditambah bila chart berbeda.
AKUN = {
	"grup_piutang_usd": ["1131.000 - Piutang Dagang"],
	"grup_bank_usd": ["1122.000 - Bank Other Currency"],
	"grup_pajak_hutang": ["2140.000 - Hutang Pajak"],
	"grup_pajak_aset": ["1152.000 - Pajak Dibayar di Muka"],
	"ppn_keluaran": ["2142.000 - PPN Keluaran"],
	"ppn_masukan": ["1152.001 - PPN Masukan"],
	"selisih_kurs": ["5510.010 - Selisih Kurs"],
	"aset_tetap": ["1211.001 - Aktiva"],
	"akum_penyusutan": ["1212.001 - Akumulasi Penyusutan Aktiva"],
	"beban_penyusutan": ["5310.001 - By Peny Aktiva"],
	"eiiv": ["2132.001 - Biaya Yang Akan di Bayar - Freight"],
	"grup_biaya_yad": ["2130.000 - Biaya Yang Akan di Bayar"],
	"grup_bank_idr": ["1121.000 - Bank Rupiah"],
	"dp_penjualan": ["2121.001 - Dp Penjualan"],
	"uang_muka_pembelian": ["1142.001 - Uang Muka Pembelian"],
}

# Default hutang/piutang company untuk pihak IDR ("Default" di spesifikasi). Di site ini default bawaan
# setup wizard menunjuk ke "2141.000 - Hutang Pajak" dan "1132.001 - Piutang Lain-lain 1".
# Kosongkan dict ini bila default company tidak boleh diubah.
DEFAULT_PIHAK = {
	"default_payable_account": "2111.001 - Hutang Dagang Dalam Negeri",
	"default_receivable_account": "1131.0010 - Piutang Dagang",
}

# Default bank company. Setup wizard mengisinya dengan "2121.001 - Dp Penjualan" (akun uang muka penjualan), sehingga
# Payment Entry / Bank Entry tanpa akun eksplisit memakai akun uang muka sebagai bank.
DEFAULT_BANK = "1121.001 - Bank BCA 662"

# Uang muka (DP) dicatat di akun terpisah dari piutang/hutang dagang (Company: "Book Advance Payments in Separate
# Party Account"). DP diterima dari customer masuk ke kewajiban Dp Penjualan, DP dibayar ke supplier ke aset Uang Muka
# Pembelian; saat dialokasikan ke invoice, ERPNext memindahkan saldonya ke piutang/hutang. ERPNext mensyaratkan tipe
# Receivable (uang muka penjualan) / Payable (uang muka pembelian). Setup wizard membuat kedua akun bertipe "Bank",
# sehingga sempat tampil sebagai pilihan bank/kas; tipe di bawah sekaligus menggantinya. (akun, account_type)
AKUN_UANG_MUKA = [("2121.001 - Dp Penjualan", "Receivable"), ("1142.001 - Uang Muka Pembelian", "Payable")]

AKUN_HUTANG_USD = "2112.001 - Hutang Dagang Luar Negeri (USD)"
AKUN_PPH23 = "2143.000 - Hutang PPh 23"
AKUN_UNREALIZED = "5510.011 - Selisih Kurs Belum Terealisasi"
AKUN_DP_PENJUALAN_USD = "2121.002 - Dp Penjualan (USD)"
AKUN_UANG_MUKA_PEMBELIAN_USD = "1142.002 - Uang Muka Pembelian (USD)"
# Akun bawaan chart yang berlabel valas tetapi dibuat setup wizard dengan mata uang IDR. Mata uangnya diubah
# (hanya bisa selama akun belum punya GL Entry). (akun, mata uang)
AKUN_VALAS = [
	("1112.001 - Kas USD", "USD"),
	(AKUN_HUTANG_USD, "USD"),
	("2112.002 - Hutang Dagang Luar Negeri (SGD)", "SGD"),
	("2112.003 - Hutang Dagang Biaya Kirim Luar Negeri (USD)", "USD"),
	("2112.004 - Hutang Dagang Biaya Kirim Luar Negeri (SGD)", "SGD"),
]
MATA_UANG_AKTIF = sorted({cur for _, cur in AKUN_VALAS})

# Akun yang belum ada di chart: (nomor, nama, kunci grup induk atau "induk:<kunci akun>", account_type, mata uang)
AKUN_BARU = [
	("1131.002", "Piutang Dagang Luar Negeri (USD)", "grup_piutang_usd", "Receivable", "USD"),
	("1122.001", "Bank USD", "grup_bank_usd", "Bank", "USD"),
	("1121.001", "Bank BCA 662", "grup_bank_idr", "Bank", "IDR"),
	("1152.003", "PPh 22 Dibayar di Muka", "grup_pajak_aset", "Tax", None),
	("2143.000", "Hutang PPh 23", "grup_pajak_hutang", "Tax", None),
	("5510.011", "Selisih Kurs Belum Terealisasi", "induk:selisih_kurs", None, None),
	# Penampung biaya produksi Crushing (Additional Costs), terpisah dari penampung landed cost 2132.001;
	# sejajar grup 2131.000 dan 2132.000.
	("2133.000", "Biaya Yang Akan di Bayar - Produksi", "grup_biaya_yad", "Expenses Included In Valuation", None),
	("2121.002", "Dp Penjualan (USD)", "induk:dp_penjualan", "Receivable", "USD"),
	("1142.002", "Uang Muka Pembelian (USD)", "induk:uang_muka_pembelian", "Payable", "USD"),
]

# Empat gudang pertama dan lima item group pertama adalah bawaan ERPNext (dibuat saat company / setup wizard);
# script hanya memastikan ada. "Waste" baru, untuk residu.
# (nama gudang, warehouse_type)
GUDANG = [
	("Stores", None),
	("Finished Goods", None),
	("Work In Progress", None),
	("Goods In Transit", "Transit"),
	("Waste", None),
]
ITEM_GROUP = ["Raw Material", "Sub Assemblies", "Products", "Consumable", "Services", "Waste"]
TAX_CATEGORY = ["Ekspor", "Dalam Kawasan FTZ", "Keluar Kawasan"]
QC_TEMPLATE = "QC Scrap Masuk"
QC_PARAMETER = [
	# parameter, numerik, min, max, nilai diterima
	("Kadar Air (%)", 1, 0, 5, ""),
	("Impurity (%)", 1, 0, 6, ""),
	("Jenis Polymer Sesuai", 0, 0, 0, "Sesuai"),
]

TWC_NAME = "PPh 23 Jasa"
ASSET_CATEGORY = "Mesin Produksi"

# Template pajak bawaan setup wizard ("{title} - {abbr}") yang dinonaktifkan. Wizard membuat kedua nama di
# Sales dan Purchase Taxes and Charges Template, dengan akun yang tertukar (template penjualan "Purchase Tax"
# memakai PPN Masukan, template pembelian "Sales Tax" memakai PPN Keluaran). Tidak dihapus.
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


def resolve(ctx, key):
	for cand in AKUN[key]:
		name = ctx.acc(cand)
		if frappe.db.exists("Account", {"name": name, "company": ctx.company}):
			return name
	return None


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
	if not frappe.db.exists("Custom Field", {"dt": "Item", "fieldname": "cng_jenis_output"}):
		problems.append("custom field Item.cng_jenis_output tidak ada")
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
			("valuation_method", "Moving Average", "Stock Settings: default valuation method"),
			("enable_serial_and_batch_no_for_item", 1, "Stock Settings: aktifkan Serial/Batch No (v16)"),
			("use_serial_batch_fields", 1, "Stock Settings: use_serial_batch_fields"),
			("action_if_quality_inspection_is_rejected", "Stop", "Stock Settings: aksi QI ditolak"),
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
			# Rejected qty di Purchase Receipt tidak ditagih supplier (klaim / retur lewat Purchase Return dari gudang
			# rejected) dan bernilai 0. Kombinasi default (ditagih tetapi bernilai 0) meninggalkan saldo debit di akun
			# Stock Received But Not Billed sebesar nilai barang yang ditolak.
			("bill_for_rejected_quantity_in_purchase_invoice", 0, "Buying Settings: barang ditolak tidak ditagih"),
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
			("valuation_method", "Moving Average", "Company: default valuation method (v16)"),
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
	for key in ("ppn_keluaran", "ppn_masukan", "selisih_kurs", "aset_tetap", "akum_penyusutan",
				"beban_penyusutan", "eiiv"):  # fmt: skip
		name = resolve(ctx, key)
		if name:
			ctx.add(b, f"Pakai ulang [{key}]", "OK", name)
		else:
			frappe.throw(f"Berhenti: tidak ada akun untuk [{key}] (kandidat: {AKUN[key]})")

	for account, currency in AKUN_VALAS:
		name = ctx.acc(account)
		if not frappe.db.exists("Account", {"name": name, "company": ctx.company}):
			frappe.throw(f"Berhenti: akun {name} tidak ditemukan")
		ensure_doc(ctx, b, f"{name} bermata uang {currency}", "Account", name, {"account_currency": currency})

	for number, account_name, parent_key, account_type, currency in AKUN_BARU:
		if parent_key.startswith("induk:"):
			parent = frappe.db.get_value("Account", resolve(ctx, parent_key[6:]), "parent_account")
		else:
			parent = resolve(ctx, parent_key)
		if not parent:
			frappe.throw(f"Berhenti: grup induk untuk akun {number} {account_name} tidak ditemukan")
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

	for account, account_type in AKUN_UANG_MUKA:
		name = ctx.acc(account)
		if not frappe.db.exists("Account", {"name": name, "company": ctx.company}):
			frappe.throw(f"Berhenti: akun uang muka {name} tidak ditemukan")
		ensure_doc(ctx, b, f"{name} bertipe {account_type}", "Account", name, {"account_type": account_type})

	fields = [
		("exchange_gain_loss_account", resolve(ctx, "selisih_kurs"), "Company: exchange gain/loss account"),
		(
			"unrealized_exchange_gain_loss_account",
			ctx.acc(AKUN_UNREALIZED),
			"Company: unrealized exchange gain/loss",
		),
		("accumulated_depreciation_account", resolve(ctx, "akum_penyusutan"), "Company: accumulated depreciation"),
		("depreciation_expense_account", resolve(ctx, "beban_penyusutan"), "Company: depreciation expense"),
	]
	for f, acc in DEFAULT_PIHAK.items():
		fields.append((f, ctx.acc(acc), f"Company: {f} (usulan)"))
	fields.append(("default_bank_account", ctx.acc(DEFAULT_BANK), "Company: default bank account"))
	fields += [
		("book_advance_payments_in_separate_party_account", 1, "Company: uang muka di akun terpisah"),
		("default_advance_received_account", ctx.acc(AKUN_UANG_MUKA[0][0]), "Company: akun DP penjualan"),
		("default_advance_paid_account", ctx.acc(AKUN_UANG_MUKA[1][0]), "Company: akun uang muka pembelian"),
	]
	ensure_fields(ctx, "Company", "Company", ctx.company, fields)
	# v16 tidak punya field company "Expenses Included In Valuation"; cukup pastikan akun bertipe itu ada
	eiiv = resolve(ctx, "eiiv")
	ok = frappe.db.get_value("Account", eiiv, "account_type") == "Expenses Included In Valuation"
	ctx.add("Company", "Expenses Included In Valuation (tipe akun)", "OK" if ok else "BERBEDA", eiiv)


def step_currency(ctx):
	b = "Kurs"
	for cur in MATA_UANG_AKTIF:
		ensure_doc(ctx, b, f"Currency {cur} aktif", "Currency", cur, {"enabled": 1})
	# disimpan lewat set_single_value: save() dokumen ini memvalidasi ke API kurs di internet
	ensure_fields(
		ctx,
		b,
		"Currency Exchange Settings",
		None,
		[("disabled", 1, "Currency Exchange Settings: ambil kurs otomatis nonaktif")],
		single_via_db=True,
	)
	wanted = set()
	for offset, rate in KURS_USD_IDR:
		date = add_days(ctx.d, offset)
		wanted.add(cstr(getdate(date)))
		key = {"date": date, "from_currency": "USD", "to_currency": "IDR", "for_buying": 1, "for_selling": 1}
		ensure_doc(
			ctx,
			b,
			f"USD→IDR {date} (D+{offset})",
			"Currency Exchange",
			lookup=key,
			values={"exchange_rate": rate},
			insert=key,
			ket_ok=f"{rate:,}".replace(",", "."),
		)
	others = [
		r.name
		for r in frappe.get_all(
			"Currency Exchange",
			filters={"from_currency": "USD", "to_currency": "IDR", "date": ("between", [ctx.d, add_days(ctx.d, 30)])},
			fields=["name", "date", "for_buying", "for_selling"],
		)
		if cstr(r.date) not in wanted or not (r.for_buying and r.for_selling)
	]
	# hanya dilaporkan, tidak dihapus (data lain di site tidak diubah)
	ctx.add(b, "Tidak ada kurs USD→IDR lain di D..D+30", "BERBEDA" if others else "OK", ", ".join(others))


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
				{"from_date": ctx.fy.start, "to_date": ctx.fy.end},
				{"tax_withholding_rate": 2, "single_threshold": 0, "cumulative_threshold": 0},
			),
			Keyed("accounts", {"company": ctx.company}, {"account": ctx.acc(AKUN_PPH23)}),
		],
	)

	for tax_type, doctype in (
		("Sales", "Sales Taxes and Charges Template"),
		("Purchase", "Purchase Taxes and Charges Template"),
	):
		for title in TEMPLATE_WIZARD_NONAKTIF:
			name = ctx.acc(title)
			label = f"{tax_type} template bawaan {title} nonaktif"
			if frappe.db.exists(doctype, name):
				ensure_fields(ctx, b, doctype, name, [("disabled", 1, label)])
			else:
				ctx.add(b, label, "OK", "tidak ada")


def step_warehouse_group_uom(ctx):
	parent = ctx.acc("All Warehouses")
	for wh, wh_type in GUDANG:
		values = {"company": ctx.company, "parent_warehouse": parent, "is_group": 0}
		if wh_type:
			values["warehouse_type"] = wh_type
		ensure_doc(
			ctx,
			"Gudang",
			ctx.acc(wh),
			"Warehouse",
			ctx.acc(wh),
			values,
			insert={"warehouse_name": wh},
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
	ensure_doc(ctx, "UOM", "UOM Kg (boleh desimal)", "UOM", "Kg", {"must_be_whole_number": 0})
	ensure_doc(ctx, "UOM", "UOM Nos", "UOM", "Nos", {}, insert={"uom_name": "Nos"})


def step_qc(ctx):
	b = "QC"
	for p, *_ in QC_PARAMETER:
		ensure_doc(ctx, b, f"QI Parameter {p}", "Quality Inspection Parameter", p, insert={"parameter": p})
	rows = [
		{"specification": p, "numeric": num, "min_value": lo, "max_value": hi, "value": val}
		for p, num, lo, hi, val in QC_PARAMETER
	]
	ensure_doc(
		ctx,
		b,
		f"QI Template {QC_TEMPLATE}",
		"Quality Inspection Template",
		QC_TEMPLATE,
		insert={"quality_inspection_template_name": QC_TEMPLATE},
		tables=[
			Exact(
				"item_quality_inspection_parameter",
				["specification", "numeric", "min_value", "max_value", "value"],
				rows,
			)
		],
	)


def step_asset_category(ctx):
	ensure_doc(
		ctx,
		"Aset",
		f"Asset Category {ASSET_CATEGORY}",
		"Asset Category",
		ASSET_CATEGORY,
		{"enable_cwip_accounting": 0},
		insert={"asset_category_name": ASSET_CATEGORY},
		tables=[
			Keyed(
				"accounts",
				{"company_name": ctx.company},
				{
					"fixed_asset_account": resolve(ctx, "aset_tetap"),
					"accumulated_depreciation_account": resolve(ctx, "akum_penyusutan"),
					"depreciation_expense_account": resolve(ctx, "beban_penyusutan"),
				},
			),
			Exact(
				"finance_books",
				["finance_book", "depreciation_method", "total_number_of_depreciations", "frequency_of_depreciation"],
				[
					{
						"finance_book": "",
						"depreciation_method": "Straight Line",
						"total_number_of_depreciations": 96,
						"frequency_of_depreciation": 1,
					}
				],
			),
		],
	)


STEPS = [
	step_preflight,
	step_settings,
	step_fiscal_year,
	step_currency,
	step_accounts,
	step_tax,
	step_warehouse_group_uom,
	step_qc,
	step_asset_category,
]


def _run(ctx):
	for step in STEPS:
		step(ctx)


def _print(ctx):
	judul = {"check": "CHECK", "plan": "DRY RUN (tidak ada yang ditulis)", "apply": "APPLY"}[ctx.mode]
	print(f"\n=== CNG initial config — {judul} ===")
	print(f"Company : {ctx.company}")
	print(f"Tanggal D: {ctx.d}")
	print("Kurs USD→IDR: " + ", ".join(f"{add_days(ctx.d, o)}={r}" for o, r in KURS_USD_IDR))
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
