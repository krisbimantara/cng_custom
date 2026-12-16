"""Saldo awal dari export laporan Accurate → file siap upload ke ERPNext, beserta rekonsiliasinya.

Dipakai untuk saldo awal sementara (data uji per 30 Nov 2026) dan nanti saldo awal final per 31 Des 2026. Skrip
ini tidak menulis apa pun ke database; ia hanya membaca master (akun, pihak, barang, gudang, kurs) untuk
memetakan data Accurate, lalu menulis file ke ``<folder>/Import ERPNext/Saldo Awal <tanggal>/``:

- ``A Stok - Stock Reconciliation.xlsx``: tabel item Stock Reconciliation (Purpose Opening Stock), lewat tombol Upload.
- ``B Piutang - Opening Invoice Sales.xlsx`` dan ``C Utang - Opening Invoice Purchase.xlsx``: tabel Opening Invoice
  Creation Tool, lewat tombol Upload.
- ``D Uang Muka - Journal Entry.xlsx`` dan ``E Saldo Akun - Journal Entry.xlsx``: Data Import Journal Entry.
- ``Rekonsiliasi.xlsx``: saldo Accurate vs saldo yang akan terbentuk di ERPNext per akun, serta baris yang dilewati.

Semua dokumen memakai lawan akun bertipe Temporary (110512 Pembukaan Sementara). Setelah semua langkah selesai,
saldo akun itu harus sama dengan total kolom Selisih di Rekonsiliasi; bila semua keputusan saldo awal sudah
diambil, saldonya nol.

Pakai (dari folder bench)::

	bench --site cng.localhost execute cng_custom.setup.saldo_awal.buat \
		--kwargs "{'folder': '/mnt/d/Proyek Pribadi/Cakra Niaga Gunatama/Master Data', 'tanggal': '2026-11-30'}"
"""

import os
import re
from collections import defaultdict

import frappe
from frappe.utils import cstr, flt, getdate

from cng_custom.setup import import_barang

COMPANY = "Cakra Niaga Gunatama"
CUR = {
	"Indonesian Rupiah": "IDR",
	"US Dollar": "USD",
	"Euro": "EUR",
	"Chinese Yuan Renminbi": "CNY",
	"Chinese Yuan Renminbi Offshore": "CNY",
	"Singapore Dollar": "SGD",
	"Japan Yen": "JPY",
}
FILE = {
	"np": "04 Neraca Percobaan.xlsx",
	"kas": "05 Daftar Kas.xlsx",
	"piutang": "07 Piutang Belum Lunas.xlsx",
	"utang": "08 Utang Belum Lunas.xlsx",
	"dp_jual": "09 Uang Muka Penjualan.xlsx",
	"dp_beli": "10 Uang Muka Pembelian.xlsx",
	"stok": "11 Nilai Persediaan.xlsx",
	"gudang": "12 Umur Persediaan per Gudang.xlsx",
}
# Baris kop/footer laporan Accurate yang bukan data.
KOP = re.compile(
	r"^(PT CAKRA NIAGA GUNATAMA|Faktur Belum Lunas|Uang Muka Penjualan|Uang Muka Pembelian|Per Tgl\.|Dari \d|Cabang :|"
	r"Nomor #|ACCURATE Accounting|Tercetak pada|Halaman )"
)
# Pihak yang belum ada di master ERPNext dan sengaja ditahan: {nama Accurate (huruf kecil): alasan}
TAHAN_DP = {
	"pegaunihan technology indonesia pt": "DP Rp 820,55 juta tidak tercermin di akun Uang Muka Pembelian (Keputusan no. 10)",
}


# ------------------------------------------------------------------ util
def _rapi(s):
	return re.sub(r"\s+", " ", cstr(s).replace("\xa0", " ")).strip()


def _baris(path):
	import openpyxl

	ws = openpyxl.load_workbook(path, data_only=True).worksheets[0]
	out = []
	for r in ws.iter_rows(values_only=True):
		v = [x for x in r if x not in (None, "")]
		if v:
			out.append(v)
	return out


def _tgl(v):
	return getdate(v) if v else None


def _akun_nomor():
	rows = frappe.get_all(
		"Account",
		filters={"company": COMPANY},
		fields=["name", "account_number", "account_name", "is_group", "account_type", "account_currency", "root_type", "report_type"],
	)
	return {r.account_number: r for r in rows if r.account_number}


def _akun_sementara():
	akun = frappe.get_all("Account", filters={"company": COMPANY, "account_type": "Temporary", "is_group": 0}, pluck="name")
	if len(akun) != 1:
		frappe.throw(f"Harus ada tepat satu akun bertipe Temporary, ditemukan: {akun}")
	return akun[0]


def _kurs(tanggal):
	"""{mata uang: kurs ke IDR} dari Currency Exchange terakhir s.d. tanggal."""
	hasil = {"IDR": 1.0}
	for cur in ("USD", "EUR", "CNY", "SGD", "JPY"):
		r = frappe.get_all(
			"Currency Exchange",
			filters={"from_currency": cur, "to_currency": "IDR", "date": ["<=", tanggal]},
			fields=["date", "exchange_rate"],
			order_by="date desc",
			limit=1,
		)
		if r:
			hasil[cur] = flt(r[0].exchange_rate)
	return hasil


def _pihak(doctype):
	"""{nama Accurate (huruf kecil, spasi rapi): [(name ERPNext, mata uang)]}."""
	field = "customer_name" if doctype == "Customer" else "supplier_name"
	hasil = defaultdict(list)
	for r in frappe.get_all(doctype, fields=["name", field, "default_currency"]):
		dasar = re.sub(r" - ([A-Z]{3}|[CV]\.\d+)$", "", _rapi(r[field]))
		hasil[dasar.lower()].append((r.name, r.default_currency or "IDR"))
	return hasil


def _cari_pihak(peta, nama, cur=None):
	calon = peta.get(_rapi(nama).lower(), [])
	if cur:
		pas = [c for c in calon if c[1] == cur]
		if len(pas) == 1:
			return pas[0]
	return calon[0] if len(calon) == 1 else None


def _alasan_pihak(peta, nama):
	calon = peta.get(_rapi(nama).lower(), [])
	if not calon:
		return "pihak belum ada di master ERPNext"
	return "nama ganda di master (" + " / ".join(c[0] for c in calon) + "): laporan Accurate tidak memuat kode, pilih manual"


# ------------------------------------------------------------------ pembaca laporan
def baca_np(path):
	"""Neraca Percobaan: {nomor akun: saldo akhir (debit − kredit)}; baris induk ikut terbaca, disaring belakangan."""
	hasil = {}
	for v in _baris(path):
		if len(v) == 8 and re.fullmatch(r"\s*\d+", cstr(v[0])):
			hasil[cstr(v[0]).strip()] = flt(v[6]) - flt(v[7])
	return hasil


def baca_kas(path):
	"""Daftar Kas: {nomor akun: (saldo valas, saldo IDR)}."""
	hasil = {}
	for v in _baris(path):
		if len(v) == 4 and re.fullmatch(r"\s*\d+", cstr(v[0])):
			hasil[cstr(v[0]).strip()] = (flt(v[2], 2), flt(v[3], 2))
	return hasil


def baca_faktur(path, awalan):
	"""Piutang/Utang Belum Lunas: daftar faktur {pihak, mata uang, nomor, tanggal, jatuh tempo, total, sisa}."""
	hasil, cur, pihak, sambung = [], "IDR", None, False
	for v in _baris(path):
		a = v[0]
		if isinstance(a, str) and a.startswith(awalan + "."):
			hasil.append(
				{
					"pihak": pihak,
					"cur": cur,
					"nomor": a.strip(),
					"tanggal": _tgl(v[1]),
					"jatuh_tempo": _tgl(v[2]),
					"total": flt(v[3]),
					"sisa": flt(flt(v[4]) + flt(v[5]), 2),
				}
			)
			sambung = False
			continue
		if not isinstance(a, str):
			sambung = False  # baris subtotal memutus sambungan nama; kop halaman tidak (nama bisa terpotong pindah halaman)
			continue
		if KOP.match(a.strip()):
			continue
		if a.strip() in CUR:
			cur, sambung = CUR[a.strip()], False
			continue
		if len(v) == 1 or (len(v) > 1 and v[1] == "Sisa Kredit"):
			# Nama pihak yang terpotong dua baris disambung (mis. "PEGAUNIHAN TECHNOLOGY" + "INDONESIA PT").
			pihak = f"{pihak} {_rapi(a)}" if sambung else _rapi(a)
			sambung = True
	return hasil


def baca_dp(path, awalan):
	"""Uang Muka Penjualan/Pembelian: daftar uang muka yang masih bersisa {pihak, nomor, tanggal, total, sisa}."""
	hasil, pihak, sambung = [], None, False
	for v in _baris(path):
		a = v[0]
		if isinstance(a, str) and a.startswith(awalan + ".") and len(v) >= 5:
			if flt(v[4]):
				hasil.append({"pihak": pihak, "nomor": a.strip(), "tanggal": _tgl(v[1]), "total": flt(v[2]), "sisa": flt(v[4], 2)})
			sambung = False
			continue
		if not isinstance(a, str):
			sambung = False  # baris subtotal memutus sambungan nama; kop halaman tidak
			continue
		if KOP.match(a.strip()) or len(v) != 1:
			continue
		pihak = f"{pihak} {_rapi(a)}" if sambung else _rapi(a)
		sambung = True
	return hasil


def baca_stok(path):
	"""Nilai Persediaan: {kode: (nama, qty akhir, nilai akhir)}."""
	hasil = {}
	for v in _baris(path):
		if len(v) == 10 and isinstance(v[1], str) and v[1].strip().isdigit():
			hasil[v[1].strip()] = (_rapi(v[0]), flt(v[8]), flt(v[9]))
	return hasil


# ------------------------------------------------------------------ rencana
class Rencana:
	def __init__(self, folder, tanggal):
		self.folder = folder
		self.tanggal = getdate(tanggal)
		self.akun = _akun_nomor()
		self.sementara = _akun_sementara()
		self.kurs = _kurs(self.tanggal)
		self.pelanggan = _pihak("Customer")
		self.pemasok = _pihak("Supplier")
		self.dilewati = []  # (bagian, data, nilai IDR, alasan)
		self.lebih_bayar = []  # faktur bersisa minus: masuk jurnal Langkah D, bukan Opening Invoice
		self.erp = defaultdict(float)  # nomor akun -> saldo IDR yang akan terbentuk
		self.sumber = {}  # nomor akun -> langkah
		self.np = baca_np(self._f("np"))
		self.kas = baca_kas(self._f("kas"))

	def _f(self, kunci):
		path = os.path.join(self.folder, FILE[kunci])
		if not os.path.exists(path):
			frappe.throw(f"File tidak ditemukan: {path}")
		return path

	def nomor(self, account_name):
		return frappe.db.get_value("Account", account_name, "account_number")

	def idr(self, nilai, cur):
		if cur not in self.kurs:
			frappe.throw(f"Kurs {cur} per {self.tanggal} belum ada di Currency Exchange")
		return flt(nilai * self.kurs[cur], 2)

	def akun_pihak(self, party_type, party, uang_muka=False):
		"""Akun piutang/utang (atau uang muka) milik pihak, seperti yang akan dipakai dokumen ERPNext."""
		from erpnext.accounts.party import get_party_account, get_party_advance_account

		nama = get_party_advance_account(party_type, party, COMPANY) if uang_muka else get_party_account(party_type, party, COMPANY)
		return next(a for a in self.akun.values() if a.name == nama)

	# --- A. stok
	def stok(self):
		stok = baca_stok(self._f("stok"))
		gudang = import_barang.baca_gudang(self._f("gudang"))
		nama_ke_kode = defaultdict(list)
		for kode, (nama, _q, _n) in stok.items():
			nama_ke_kode[nama.lower()].append(kode)
		baris = []
		for kode, (nama, qty, nilai) in sorted(stok.items()):
			if not qty and not nilai:
				continue
			if qty <= 0:
				self.dilewati.append(("A Stok", f"{kode} {nama}", nilai, f"qty {qty:,.2f}: ERPNext tidak menerima stok minus/nol (Keputusan no. 4)"))
				continue
			if nilai <= 0:
				self.dilewati.append(("A Stok", f"{kode} {nama}", nilai, f"qty {qty:,.2f} tetapi nilai {nilai:,.2f} (Keputusan no. 5)"))
				continue
			if not frappe.db.get_value("Item", kode, "is_stock_item"):
				self.dilewati.append(("A Stok", f"{kode} {nama}", nilai, "barang tidak ada / bukan barang stok di ERPNext"))
				continue
			if len(nama_ke_kode[nama.lower()]) > 1:
				frappe.throw(f"Nama barang ganda di laporan persediaan: {nama}")
			rate = nilai / qty
			per_gudang = [(g, q) for g, q in gudang.get(nama, []) if q > 0]
			total_plus = sum(q for _g, q in per_gudang)
			if abs(total_plus - qty) > 0.001:
				# Ada gudang bersaldo minus: qty per gudang plus diskalakan supaya totalnya sama dengan qty barang.
				skala = qty / total_plus if total_plus else 0
				per_gudang = [(g, q * skala) for g, q in per_gudang]
				self.dilewati.append(("A Stok", f"{kode} {nama}", 0, f"qty per gudang (plus {total_plus:,.2f}) ≠ total {qty:,.2f}; qty gudang diskalakan"))
			if not per_gudang:
				frappe.throw(f"Barang {kode} {nama}: tidak ada gudang bersaldo plus")
			for g, q in per_gudang:
				wh = import_barang._gudang(g)
				if not wh:
					frappe.throw(f"Gudang Accurate '{g}' (barang {kode}) tidak dipetakan")
				baris.append({"item_code": kode, "warehouse": f"{wh} - CNG", "qty": round(q, 4), "valuation_rate": rate, "_nama": nama})
			self.erp["110401"] += nilai
		self.sumber["110401"] = "A Stok"
		return baris

	# --- B/C. piutang dan utang
	def faktur(self, jenis):
		sales = jenis == "piutang"
		data = baca_faktur(self._f(jenis), "SI" if sales else "PI")
		peta = self.pelanggan if sales else self.pemasok
		baris, nomor_ada = [], set()
		for d in data:
			p = _cari_pihak(peta, d["pihak"], d["cur"])
			bagian = "B Piutang" if sales else "C Utang"
			if not p:
				self.dilewati.append((bagian, f"{d['nomor']} {d['pihak']}", self.idr(d["sisa"], d["cur"]), f"{_alasan_pihak(peta, d['pihak'])} ({d['cur']})"))
				continue
			if d["nomor"] in nomor_ada:
				frappe.throw(f"Nomor faktur ganda: {d['nomor']}")
			nomor_ada.add(d["nomor"])
			akun = self.akun_pihak("Customer" if sales else "Supplier", p[0])
			if akun.account_currency != d["cur"]:
				self.dilewati.append((bagian, f"{d['nomor']} {d['pihak']}", self.idr(d["sisa"], d["cur"]), f"faktur {d['cur']} tetapi akun {p[0]} {akun.account_currency}: satu pihak hanya boleh satu mata uang"))
				continue
			self.erp[akun.account_number] += self.idr(d["sisa"], d["cur"]) * (1 if sales else -1)
			self.sumber[akun.account_number] = bagian
			if d["sisa"] < 0:
				# Lebih bayar: Opening Invoice menolak Grand Total minus, jadi dicatat sebagai uang muka di akun pihaknya.
				self.lebih_bayar.append(dict(d, party=p[0], akun=akun, sales=sales))
				continue
			if not d["sisa"]:
				continue
			r = {
				"party": p[0],
				"posting_date": self.tanggal,
				# Sales Invoice menolak jatuh tempo sebelum Posting Date; tanggal asli disimpan di Item Name.
				"due_date": self.tanggal if sales else max(d["jatuh_tempo"] or d["tanggal"], d["tanggal"]),
				"invoice_number": d["nomor"],
				"currency": d["cur"],
				"outstanding_amount": d["sisa"],
				"item_name": f"Saldo awal {d['nomor']} tgl {d['tanggal']:%d-%m-%Y} JT {(d['jatuh_tempo'] or d['tanggal']):%d-%m-%Y}",
				"temporary_opening_account": self.sementara,
			}
			if not sales:
				r["supplier_invoice_date"] = d["tanggal"]
			baris.append(r)
		return baris

	# --- D. uang muka
	def uang_muka(self):
		baris = []
		for jenis, kunci, awalan in (("piutang", "dp_jual", "SI"), ("utang", "dp_beli", "PI")):
			sales = jenis == "piutang"
			peta = self.pelanggan if sales else self.pemasok
			per_pihak = defaultdict(float)
			for d in baca_dp(self._f(kunci), awalan):
				per_pihak[d["pihak"]] = flt(per_pihak[d["pihak"]] + d["sisa"], 2)
			for nama, sisa in sorted(per_pihak.items()):
				p = _cari_pihak(peta, nama)
				bagian = "D Uang Muka " + ("Penjualan" if sales else "Pembelian")
				if nama.lower() in TAHAN_DP:
					self.dilewati.append((bagian, nama, sisa, TAHAN_DP[nama.lower()]))
					continue
				if not p:
					self.dilewati.append((bagian, nama, sisa, _alasan_pihak(peta, nama)))
					continue
				akun = self.akun_pihak("Customer" if sales else "Supplier", p[0], uang_muka=True)
				cur = akun.account_currency
				nilai_idr = self.idr(sisa, cur)
				# Uang muka penjualan = kewajiban (kredit), uang muka pembelian = aset (debit).
				self.erp[akun.account_number] += -nilai_idr if sales else nilai_idr
				self.sumber[akun.account_number] = bagian
				baris.append(
					{
						"account": akun.name,
						"party_type": "Customer" if sales else "Supplier",
						"party": p[0],
						"exchange_rate": self.kurs[cur],
						"debit": 0 if sales else sisa,
						"credit": sisa if sales else 0,
						"is_advance": "Yes",
						"user_remark": f"Saldo awal uang muka {nama}",
					}
				)
		for d in self.lebih_bayar:
			sisa = -d["sisa"]
			baris.append(
				{
					"account": d["akun"].name,
					"party_type": "Customer" if d["sales"] else "Supplier",
					"party": d["party"],
					"exchange_rate": self.kurs[d["cur"]],
					"debit": 0 if d["sales"] else sisa,
					"credit": sisa if d["sales"] else 0,
					"is_advance": "Yes",
					"user_remark": f"Saldo awal lebih bayar faktur {d['nomor']}",
				}
			)
		return baris

	# --- E. saldo akun lain
	def saldo_akun(self):
		laba = 0.0
		baris = []
		for nomor, saldo in sorted(self.np.items()):
			a = self.akun.get(nomor)
			if not a:
				frappe.throw(f"Akun {nomor} di Neraca Percobaan tidak ada di ERPNext")
			if a.is_group or abs(saldo) < 0.005:
				continue
			if a.report_type == "Profit and Loss":
				laba = flt(laba + saldo, 2)
				continue
			if a.account_type in ("Receivable", "Payable", "Stock"):
				continue  # lewat langkah A–D
			if a.account_currency != "IDR":
				valas, idr_acc = self.kas.get(nomor, (0.0, saldo))
				if not valas:
					self.dilewati.append(("E Saldo Akun", f"{nomor} {a.account_name}", saldo, f"saldo {a.account_currency} 0 tetapi Rp {saldo:,.2f} (Keputusan no. 2)"))
					continue
				nilai, rate = valas, self.kurs[a.account_currency]
				self.erp[nomor] += self.idr(valas, a.account_currency)
			else:
				nilai, rate = flt(saldo, 2), 1
				self.erp[nomor] += saldo
			self.sumber[nomor] = "E Saldo Akun"
			baris.append(self._baris_je(a, nilai, rate))
		# Laba tahun berjalan (akun laba rugi tidak boleh di saldo awal) digabung ke Laba Ditahan.
		ld = self.akun["300002"]
		baris.append(dict(self._baris_je(ld, laba, 1), user_remark="Laba tahun berjalan s.d. tanggal saldo awal"))
		self.erp["300002"] += laba
		self.laba = laba
		return baris

	def _baris_je(self, a, nilai, rate):
		return {
			"account": a.name,
			"party_type": "",
			"party": "",
			"exchange_rate": rate,
			"debit": nilai if nilai > 0 else 0,
			"credit": -nilai if nilai < 0 else 0,
			"is_advance": "No",
			"user_remark": "",
		}

	def penyeimbang(self, baris):
		"""Baris lawan ke akun Temporary supaya Journal Entry seimbang."""
		# Dibulatkan per baris seperti ERPNext menghitung Debit/Credit (Company Currency).
		total = sum(flt(flt(b["debit"]) * b["exchange_rate"], 2) - flt(flt(b["credit"]) * b["exchange_rate"], 2) for b in baris)
		total = flt(total, 2)
		return {
			"account": self.sementara,
			"party_type": "",
			"party": "",
			"exchange_rate": 1,
			"debit": -total if total < 0 else 0,
			"credit": total if total > 0 else 0,
			"is_advance": "No",
			"user_remark": "Lawan saldo awal",
		}


# ------------------------------------------------------------------ penulis file
def _hdr(doctype, fieldname):
	df = frappe.get_meta(doctype).get_field(fieldname)
	return f"{df.label} ({fieldname})"


def _angka_teks(v):
	"""Angka sebagai teks dengan pemisah desimal format angka site, tanpa pemisah ribuan.

	Tombol Upload tabel anak membaca angka di browser dengan format angka site (#.###,## di CNG), sehingga angka
	Excel 17140.08 terbaca 1714008. Teks "17140,08" terbaca benar di browser maupun di validasi server.
	"""
	from frappe.locale import get_number_format

	teks = f"{v:.10f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)
	return teks.replace(".", get_number_format().decimal_separator or ".")


def _tulis_tabel(path, doctype, kolom, baris):
	"""File untuk tombol Upload di tabel anak (header "Label (fieldname)")."""
	import openpyxl

	meta = frappe.get_meta(doctype)
	angka = {k for k in kolom if meta.get_field(k).fieldtype in ("Int", "Float", "Currency", "Percent")}
	wb = openpyxl.Workbook()
	ws = wb.active
	ws.append([_hdr(doctype, k) for k in kolom])
	for b in baris:
		ws.append([_angka_teks(b[k]) if k in angka and b.get(k) is not None else b.get(k) for k in kolom])
	_lebar(ws)
	wb.save(path)


def _tulis_je(path, tanggal, judul, baris):
	"""File Data Import Journal Entry: baris pertama berisi kolom induk, baris berikutnya hanya kolom akun."""
	import openpyxl

	induk = ["Entry Type", "Company", "Posting Date", "Is Opening", "Multi Currency", "Remark"]
	anak = ["Account", "Party Type", "Party", "Exchange Rate", "Debit", "Credit", "Is Advance", "User Remark"]
	kunci = ["account", "party_type", "party", "exchange_rate", "debit", "credit", "is_advance", "user_remark"]
	wb = openpyxl.Workbook()
	ws = wb.active
	ws.append(induk + [f"{k} (Accounting Entries)" for k in anak])
	for i, b in enumerate(baris):
		kepala = ["Opening Entry", COMPANY, tanggal, "Yes", 1, judul] if i == 0 else [None] * len(induk)
		ws.append(kepala + [b.get(k) for k in kunci])
	_lebar(ws)
	wb.save(path)


def _lebar(ws):
	for col in ws.columns:
		ws.column_dimensions[col[0].column_letter].width = min(60, max(10, max(len(cstr(c.value)) for c in col) + 2))


def _tulis_rekon(path, r, ringkas):
	import openpyxl
	from openpyxl.styles import Font, PatternFill

	wb = openpyxl.Workbook()
	ws = wb.active
	ws.title = "Per Akun"
	ws.append(["Nomor", "Akun", "Langkah", "Saldo Accurate (IDR)", "Saldo ERPNext (IDR)", "Selisih (ERPNext − Accurate)", "Keterangan"])
	nomor_semua = {n for n, a in r.akun.items() if not a.is_group and a.report_type == "Balance Sheet"}
	total_selisih = 0.0
	for nomor in sorted(nomor_semua, key=lambda n: r.akun[n].name):
		acc = 0.0 if nomor in ("300002",) else r.np.get(nomor, 0.0)
		if nomor == "300002":
			acc = r.np.get("300002", 0.0) + r.laba
		erp = flt(r.erp.get(nomor, 0.0), 2)
		if abs(acc) < 0.005 and abs(erp) < 0.005:
			continue
		sel = flt(erp - acc, 2)
		total_selisih += sel
		ket = ""
		if nomor == "300002":
			ket = f"termasuk laba tahun berjalan Rp {-r.laba:,.2f}"
		elif abs(sel) >= 0.01:
			a = r.akun[nomor]
			ket = "selisih kurs: valas dinilai dengan kurs per tanggal saldo awal" if a.account_currency != "IDR" else "lihat sheet Dilewati"
		ws.append([nomor, r.akun[nomor].account_name, r.sumber.get(nomor, ""), round(acc, 2), erp, sel, ket])
	ws.append([])
	ws.append(["", "Total selisih = saldo akhir akun Temporary (110512) setelah semua langkah", "", "", "", flt(-total_selisih, 2), ""])
	ws.cell(ws.max_row, 2).font = Font(bold=True)
	for c in ws[1]:
		c.font = Font(bold=True)
		c.fill = PatternFill("solid", fgColor="D9EAD3")
	for row in ws.iter_rows(min_row=2):
		for c in row[3:6]:
			c.number_format = "#,##0.00;[Red]-#,##0.00"
	_lebar(ws)

	ws = wb.create_sheet("Dilewati")
	ws.append(["Langkah", "Data", "Nilai", "Alasan"])
	for d in r.dilewati:
		ws.append(list(d))
	for c in ws[1]:
		c.font = Font(bold=True)
	_lebar(ws)

	ws = wb.create_sheet("Ringkasan")
	ws.append(["Tanggal saldo awal", cstr(r.tanggal)])
	ws.append(["Akun lawan (Temporary)", r.sementara])
	for cur, k in r.kurs.items():
		if cur != "IDR":
			ws.append([f"Kurs {cur}", k])
	for k, v in ringkas.items():
		ws.append([k, v])
	_lebar(ws)
	wb.save(path)
	return flt(-total_selisih, 2)


def buat(folder, tanggal):
	r = Rencana(folder, tanggal)
	out = os.path.join(folder, "Import ERPNext", f"Saldo Awal {getdate(tanggal)}")
	os.makedirs(out, exist_ok=True)

	stok = r.stok()
	piutang = r.faktur("piutang")
	utang = r.faktur("utang")
	dp = r.uang_muka()
	akun = r.saldo_akun()
	dp.append(r.penyeimbang(dp))
	akun.append(r.penyeimbang(akun))

	_tulis_tabel(os.path.join(out, "A Stok - Stock Reconciliation.xlsx"), "Stock Reconciliation Item",
		["item_code", "warehouse", "qty", "valuation_rate"], stok)
	kolom = ["party", "posting_date", "due_date", "invoice_number", "currency", "outstanding_amount", "item_name", "temporary_opening_account"]
	_tulis_tabel(os.path.join(out, "B Piutang - Opening Invoice Sales.xlsx"), "Opening Invoice Creation Tool Item", kolom, piutang)
	_tulis_tabel(os.path.join(out, "C Utang - Opening Invoice Purchase.xlsx"), "Opening Invoice Creation Tool Item",
		[*kolom, "supplier_invoice_date"], utang)
	_tulis_je(os.path.join(out, "D Uang Muka - Journal Entry.xlsx"), r.tanggal, "Saldo awal uang muka", dp)
	_tulis_je(os.path.join(out, "E Saldo Akun - Journal Entry.xlsx"), r.tanggal, "Saldo awal akun neraca", akun)

	ringkas = {
		"A Stok: baris": len(stok),
		"B Piutang: faktur": len(piutang),
		"C Utang: faktur": len(utang),
		"D Uang Muka: baris (termasuk lawan)": len(dp),
		"E Saldo Akun: baris (termasuk lawan)": len(akun),
		"Laba tahun berjalan (kredit = laba)": r.laba,
	}
	sisa = _tulis_rekon(os.path.join(out, "Rekonsiliasi.xlsx"), r, ringkas)
	print(f"Folder: {out}")
	for k, v in ringkas.items():
		print(f"  {k}: {v:,.2f}" if isinstance(v, float) else f"  {k}: {v}")
	print(f"  Dilewati: {len(r.dilewati)} baris")
	print(f"  Saldo akhir {r.sementara} yang diharapkan: {sisa:,.2f}")
	return out
