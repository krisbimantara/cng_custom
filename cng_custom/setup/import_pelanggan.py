"""Import master pelanggan dari export Accurate Online ke Customer, Address, dan Contact.

Sumber: workbook export master Accurate ("0 Master Data CNG.xlsx"), sheet "Pelanggan (Master)".

Urutan di site baru (juga production):

    1. bench --site SITE migrate        # pasang custom field Customer.cng_kode_accurate (fixture cng_custom)
    2. initial_config.apply             # COA Accurate, Customer Group Lokal/Ekspor, Tax Category
    3. taruh workbook di server: path biasa, atau upload lewat desk (File) lalu pakai URL /private/files/...
    4. review  (opsional)  bench --site SITE execute cng_custom.setup.import_pelanggan.review \
                               --kwargs "{'path': '...xlsx', 'out': '.../Pelanggan - Review.xlsx'}"
    5. dry-run             bench --site SITE execute cng_custom.setup.import_pelanggan.run --kwargs "{'path': '...xlsx'}"
    6. import              bench --site SITE execute cng_custom.setup.import_pelanggan.run \
                               --kwargs "{'path': '...xlsx', 'dry_run': False}"

Dry-run benar-benar menyimpan dokumen (validasi ERPNext ikut jalan) lalu di-rollback, jadi error muncul sebelum import.

Idempoten: customer dicari lewat Kode Accurate, atau lewat nama bila record dibuat sebelum import dan belum punya
kode. Field hasil pemetaan diperbarui bila berbeda. Address dan Contact hanya dibuat bila customer belum punya,
sehingga perubahan manual setelah import tidak ditimpa.

Pemetaan:
- Kategori Accurate semuanya "Umum", jadi grup dibagi menurut mata uang: IDR → Lokal, valas → Ekspor.
- Territory: Indonesia, atau Rest Of The World untuk alamat luar negeri / valas.
- Tax Category: valas → Ekspor; IDR di Batam (atau tanpa alamat) → Dalam Kawasan FTZ; IDR di luar Batam → Keluar
  Kawasan. Kode pajak Accurate (Detail Transaksi / Jenis Dokumen) tidak konsisten sehingga tidak dipakai.
- Pelanggan valas diberi Party Account: Piutang Usaha {valas} dan Uang Muka Penjualan {valas}. IDR memakai default
  company.
- Nama ganda (tanpa beda huruf besar/kecil): ID Accurate terkecil memakai nama asli; sisanya diberi akhiran mata
  uang bila mata uangnya berbeda, atau akhiran ID Accurate bila sama. customer_name tetap nama asli.
- Baris kontak di dalam teks alamat (Email, Tel, Contact Person, Attn, PIC) dipindah ke Contact; nomor registrasi
  (TIN, ROC, Tax ID, nomor dalam kurung) dan teks alamat asli disimpan di Customer Details.
- Tidak diambil: syarat bayar (semua C.O.D), limit piutang (semua 0), kategori harga/diskon, cabang, penjual.
"""

import os
import re
from collections import defaultdict

import frappe
from frappe.utils import cstr, validate_email_address

ABBR = "CNG"
SHEET = "Pelanggan (Master)"
GRUP = {True: "Lokal", False: "Ekspor"}  # IDR?
TERRITORY_ID, TERRITORY_LN = "Indonesia", "Rest Of The World"
TAX_EKSPOR, TAX_FTZ, TAX_LUAR = "Ekspor", "Dalam Kawasan FTZ", "Keluar Kawasan"

# Party Account per mata uang: (piutang usaha, uang muka penjualan), nomor COA Accurate. CNH dicatat sebagai CNY.
AKUN_VALAS = {
	"USD": ("110303", "210104"),
	"GBP": ("110305", "210106"),
	"CNY": ("110307", "210108"),
	"EUR": ("110309", "210110"),
	"JPY": ("110311", "210112"),
	"SGD": ("110313", "210114"),
	"AUD": ("110315", "210116"),
	"HKD": ("110317", "210118"),
}

NEGARA = {  # isi kolom Negara Accurate → Country ERPNext
	"INDONESIA": "Indonesia",
	"CHINA": "China",
	"HONGKONG": "Hong Kong",
	"HONG KONG": "Hong Kong",
	"MALAYSIA": "Malaysia",
	"KOREA": "Korea, Republic of",
	"SINGAPORE": "Singapore",
}

# Tebakan negara dari teks alamat + kota + nama bila kolom Negara kosong. Urutan penting (Hong Kong sebelum China).
NEGARA_KATA = [
	("Hong Kong", r"HONG ?KONG|KOWLOON|NEW TERRITORIES|KWAI CHUNG|KWUN TONG|WAN CHAI|YUEN LONG|SHEUNG SHUI|FANLING|\(HK\s?\)"),
	("Malaysia", r"MALAYSIA|SELANGOR|KLANG|PULAU PINANG|PENANG|PERAK|SHAH ALAM|PETALING|SDN\.? ?BHD"),
	("Singapore", r"SINGAPORE|PTE\.? LTD"),
	("China", r"CHINA|GUANGDONG|ZHEJIANG|JIANGSU|JIANGXI|SHANGHAI|SHENZHEN|DONGGUAN|FOSHAN|NINGBO|CIXI|TAIZHOU|WENZHOU|ZHONGSHAN|YUYAO"),
	("Thailand", r"THAILAND|CHONBURI"),
	("Philippines", r"PHILIPPINES|SUBIC"),
	("United Arab Emirates", r"\bUAE\b|SHARJAH|DUBAI"),
	("Spain", r"SPAIN|SEVILLA"),
	("Korea, Republic of", r"KOREA"),
	("Indonesia", r"INDONESIA|BATAM|KABIL|NONGSA|SEKUPANG|BATU AJI|MUKA KUNING|TANGERANG|BANDUNG|MEDAN|GRESIK|SEMARANG"),
]

# Tebakan kota dari teks alamat bila kolom Kota kosong: (kota, pola). Kota Batam dikenali dari kelurahan/kawasannya.
KOTA_KATA = [
	("Batam", r"BATAM|KABIL|NONGSA|SEKUPANG|BATU AJI|MUKA KUNING|TANJUNG UNCANG|PUNGGUR|SUNGAI PANAS|BALOI"),
	("Tangerang", r"TANGERANG"),
	("Bandung", r"BANDUNG"),
	("Medan", r"MEDAN"),
	("Gresik", r"GRESIK"),
	("Semarang", r"SEMARANG"),
	("Hong Kong", r"HONG ?KONG|KOWLOON|NEW TERRITORIES|KWAI CHUNG|KWUN TONG|WAN CHAI|YUEN LONG|SHEUNG SHUI|FANLING"),
	("Singapore", r"SINGAPORE"),
	("Dongguan", r"DONGGUAN"),
	("Foshan", r"FOSHAN"),
	("Shenzhen", r"SHENZHEN"),
	("Ningbo", r"NINGBO|CIXI"),
	("Shanghai", r"SHANGHAI"),
	("Taizhou", r"TAIZHOU"),
	("Wenzhou", r"WENZHOU"),
	("Zhongshan", r"ZHONGSHAN"),
	("Yuyao", r"YUYAO"),
	("Shangrao", r"SHANGRAO"),
	("Zhangjiagang", r"ZHANGJIAGANG"),
	("Guangzhou", r"CONGHUA"),
	("Wenling", r"WENLING"),
	("Shah Alam", r"SHAH ALAM"),
	("Petaling Jaya", r"PETALING JAYA"),
	("Klang", r"KLANG"),
	("Rawang", r"RAWANG"),
	("Semenyih", r"SEMENYIH"),
	("Gelugor", r"GELUGOR"),
	("Lahat", r"LAHAT"),
	("Kapar", r"KAPAR"),
	("Pulau Indah", r"PULAU INDAH"),
	("Bukit Mertajam", r"BUKIT MINYAK"),
	("Sharjah", r"SHARJAH"),
	("Sevilla", r"SEVILLA"),
	("Subic", r"SUBIC"),
	("Chonburi", r"CHONBURI"),
	("Pyeongtaek", r"PYEONGTAEK"),
]

BENTUK_USAHA = re.compile(
	r"\b(PT|CV|UD|LTD|LIMITED|SDN|BHD|CO|COMPANY|CORP|INC|PTE|S\.L|TRADING|TRADE|INDUSTR\w*|LOGISTIC\w*|"
	r"SCRAP|PLAST\w*|ENTERPRISE|INTERNATIONAL|ENGINEERING|USAHA|TELECOM|MATERIAL\w*|ELECTRONIC\w*|"
	r"TECHNOLOG\w*|METAL\w*|SUPPLY|EXPRESS|SOLUTIONS|MARKETING|RECYCLE|SOLAR|ENERGY|DEVICES)\b",
	re.I,
)

LABEL_KONTAK = re.compile(r"^(contact person|contact information|contact|attn|pic|name(?=\s*[:：]))\s*[.:：]?\s*", re.I)
LABEL_TELP = re.compile(r"^(tel+|tlp|telp|phone|fax|mobile|hp)\b\s*[.:：]?\s*", re.I)
LABEL_REG = re.compile(r"^(tin|trn|roc|tax (id|number)|npwp)\b", re.I)
POLA_TELP_SAJA = re.compile(r"^[0+][\d\s\-()]{7,}$")  # baris berisi nomor telepon tanpa label
LABEL_ALAMAT = re.compile(r"^address\s*[.:：]\s*", re.I)
POLA_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
POLA_TELP = re.compile(r"\+?\d[\d\s\-().]{5,}\d")
POLA_REG = re.compile(r"^\(?[A-Z]{0,3}[-\s]?[A-Z]?\d[\d\-]{4,}[A-Z]?\)?;?$")  # (930273-T), ES-B90383167


# ---------------------------------------------------------------------------------------------------------
# Baca dan petakan


def _path(path):
	path = cstr(path).strip()
	if path.startswith(("/private/files/", "/files/")):
		return frappe.get_site_path(path.lstrip("/") if path.startswith("/private") else "public" + path)
	return path


def baca(path):
	import openpyxl

	path = _path(path)
	if not os.path.exists(path):
		frappe.throw(f"File tidak ditemukan: {path}")
	wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
	if SHEET not in wb.sheetnames:
		frappe.throw(f"Sheet '{SHEET}' tidak ada di {path}")
	rows = list(wb[SHEET].iter_rows(values_only=True))
	head = [cstr(h).strip() for h in rows[0]]
	data = []
	for r in rows[1:]:
		d = {h: (cstr(v).replace("\xa0", " ").strip() if v is not None else "") for h, v in zip(head, r, strict=False)}
		if d.get("ID Pelanggan") and d.get("Nama"):
			data.append(d)
	return data


def _rapikan(s):
	s = s.replace("：", ":").replace("，", ", ").replace("­", "")
	return re.sub(r"\s+", " ", s).strip(" ,|")


def _pecah_alamat(teks):
	"""Pisahkan teks alamat Accurate menjadi baris alamat, kontak, dan nomor registrasi."""
	alamat, emails, telp, orang, reg = [], [], [], [], []
	for baris in teks.splitlines():
		baris = _rapikan(baris)
		if not baris:
			continue
		for m in POLA_EMAIL.finditer(baris):
			emails.append(m.group(0))
		sisa = _rapikan(re.sub(r"(e-?mail|mail)\s*[.:]?\s*", "", POLA_EMAIL.sub("", baris), flags=re.I))
		if baris != sisa and not sisa:
			continue
		if LABEL_TELP.match(sisa) or POLA_TELP_SAJA.match(sisa):
			telp += [m.group(0) for m in POLA_TELP.finditer(sisa)]
			continue
		if LABEL_KONTAK.match(sisa):
			isi = LABEL_KONTAK.sub("", sisa)
			nomor = [m.group(0) for m in POLA_TELP.finditer(isi)]
			telp += nomor
			nama = _rapikan(re.sub(r"\b(contact number|tel|phone|hp|mobile)\b.*$", "", POLA_TELP.sub("", isi), flags=re.I))
			if nama:
				orang.append(nama)
			continue
		if LABEL_REG.match(sisa) or POLA_REG.match(sisa.upper()):
			reg.append(sisa)
			continue
		sisa = LABEL_ALAMAT.sub("", sisa)
		# "(930273-T); NO.22A ..." → nomor registrasi di depan baris alamat
		m = re.match(r"^(\([0-9A-Z\-\s]{5,}\))\s*;?\s*(.+)$", sisa)
		if m:
			reg.append(m.group(1))
			sisa = m.group(2)
		alamat.append(sisa)
	return alamat, emails, telp, orang, reg


def _cocok(daftar, teks):
	for nilai, pola in daftar:
		if re.search(pola, teks):
			return nilai


def _telp_valid(nomor):
	nomor = _rapikan(nomor)
	return nomor if len(re.sub(r"\D", "", nomor)) >= 6 and re.fullmatch(r"\+?[\d\s\-().]+", nomor) else None


def _kunci_mirip(nama):
	n = re.sub(r"[^A-Z0-9 ]", " ", nama.upper())
	n = re.sub(r"\b(PT|CV|UD|CO|LTD|LIMITED|SDN|BHD|PTE|INC)\b", " ", n)
	return re.sub(r"\s+", "", n)


def petakan(data, ctx_company=None):
	"""Baris Accurate → rencana Customer. Mengembalikan daftar dict, urut ID Accurate."""
	data = sorted(data, key=lambda d: d["ID Pelanggan"])
	pertama, mirip = {}, defaultdict(list)
	for d in data:
		d["Nama"] = re.sub(r"\s+", " ", d["Nama"]).strip()
		pertama.setdefault(d["Nama"].lower(), d)
		mirip[_kunci_mirip(d["Nama"])].append(d["ID Pelanggan"])

	hasil = []
	for d in data:
		kode, nama, cur = d["ID Pelanggan"], d["Nama"], d["Mata Uang Utama"] or "IDR"
		cur = "CNY" if cur == "CNH" else cur
		cek = []

		utama = pertama[nama.lower()]
		if utama is d:
			docname = nama
		elif (utama["Mata Uang Utama"] or "IDR") != cur:
			docname = f"{nama} - {cur}"
			cek.append(f"nama sama dengan {utama['ID Pelanggan']} (mata uang beda)")
		else:
			docname = f"{nama} - {kode}"
			cek.append(f"nama sama dengan {utama['ID Pelanggan']}: duplikat?")
		lain = [k for k in mirip[_kunci_mirip(nama)] if k != kode and pertama[nama.lower()]["ID Pelanggan"] != k]
		if lain and utama is d:
			cek.append("mirip " + ", ".join(lain))

		alamat, emails, telp, orang, reg = _pecah_alamat(d["Alamat Penagihan"])
		# Nama ikut dipakai menebak negara hanya untuk pelanggan valas; pelanggan IDR bernama asing tanpa alamat
		# tetap dianggap lokal (ditandai di bawah).
		teks_cari = " ".join([d["Alamat Penagihan"], d["Kota"], d["Provinsi"], d["Negara"], "" if cur == "IDR" else nama])
		teks_cari = teks_cari.upper()

		negara = NEGARA.get(d["Negara"].upper()) or _cocok(NEGARA_KATA, teks_cari)
		if not negara:
			negara = "Indonesia" if cur == "IDR" else None
		kota = re.sub(r"^(kota|kab\.?|kabupaten)\s+", "", d["Kota"].strip(" ,"), flags=re.I)
		kota = _cocok(KOTA_KATA, kota.upper()) or kota.title()
		if not kota:
			kota = _cocok(KOTA_KATA, teks_cari) or ""

		idr = cur == "IDR"
		di_batam = kota.upper() == "BATAM"
		if not idr or (negara and negara != "Indonesia"):
			tax_category = TAX_EKSPOR
		elif di_batam or not alamat:
			tax_category = TAX_FTZ
			if not alamat:
				cek.append("tanpa alamat: dianggap Batam (FTZ)")
		else:
			tax_category = TAX_LUAR
		if idr and negara and negara != "Indonesia":
			cek.append(f"mata uang IDR tetapi alamat {negara}")
		if idr and re.search(r"HONG ?KONG|\(HK\)|CIXI|LIMITED", nama.upper()):
			cek.append("nama asing, mata uang IDR")

		address = None
		if alamat:
			if not negara:
				cek.append("negara tidak diketahui")
			if not kota:
				cek.append("kota tidak diketahui")
			line1, rest = alamat[0], alamat[1:]
			if len(line1) > 140:
				potong = line1[:140].rfind(",")
				potong = potong if potong > 40 else 140
				line1, rest = line1[:potong].strip(" ,"), [line1[potong:].strip(" ,"), *rest]
			line2 = ", ".join(x for x in rest if x)
			if len(line2) > 240:
				cek.append("alamat terpotong")
				line2 = line2[:240]
			address = {
				"address_line1": line1,
				"address_line2": line2 or None,
				"city": kota or "-",
				"state": d["Provinsi"].title() or None,
				"pincode": d["Kode Pos"] or None,
				"country": negara or "Indonesia",
			}

		telp_semua = []
		for t in [d["No. Telp. Bisnis"], d["Handphone"], *telp]:
			bagian_telp = []
			for b in re.split(r"[,;/]| {2,}|。", t):
				token = b.split()
				# "31580658 31580967" = dua nomor; "0778 4802047" = satu nomor
				bagian_telp += token if len(token) > 1 and all(len(x) >= 8 for x in token) else [b]
			for bagian in bagian_telp:
				v = _telp_valid(bagian)
				if v and v not in telp_semua:
					telp_semua.append(v)
		emails = list(dict.fromkeys(e for e in [d["Email"], *emails] if e and validate_email_address(e)))
		nama_kontak = d["Kontak"] or (orang[0] if orang else "")
		contact = None
		if nama_kontak or telp_semua or emails:
			contact = {"first_name": (nama_kontak or nama)[:140], "phones": telp_semua, "emails": emails}

		detail = []
		if reg:
			detail.append("Registrasi: " + "; ".join(reg))
		if d["Catatan"]:
			detail.append("Catatan Accurate: " + d["Catatan"])
		if d["Alamat Penagihan"]:
			detail.append("Alamat Accurate:\n" + d["Alamat Penagihan"])

		npwp = re.sub(r"\D", "", d["Nomor Wajib Pajak"]) or None
		hasil.append(
			{
				"kode": kode,
				"docname": docname,
				"customer_name": nama,
				"customer_type": "Company" if BENTUK_USAHA.search(nama) else "Individual",
				"customer_group": GRUP[idr],
				"territory": TERRITORY_ID if (negara or "Indonesia") == "Indonesia" and idr else TERRITORY_LN,
				"default_currency": cur,
				"tax_category": tax_category,
				"tax_id": npwp,
				"customer_details": "\n".join(detail) or None,
				"akun": AKUN_VALAS.get(cur) if not idr else None,
				"address": address,
				"contact": contact,
				"cek": cek,
				"sumber": d,
			}
		)
		if not idr and cur not in AKUN_VALAS:
			cek.append(f"akun piutang {cur} tidak ada")
	return hasil


# ---------------------------------------------------------------------------------------------------------
# Tulis ke ERPNext


class Ctx:
	def __init__(self, dry_run):
		self.dry_run = dry_run
		self.company = frappe.db.get_value("Company", {"abbr": ABBR}, "name")
		self.rows = []

	def add(self, bagian, item, status, ket=""):
		aksi = {"OK": "-", "KURANG": "buat", "BERBEDA": "ubah"}[status]
		if not self.dry_run:
			aksi = {"buat": "dibuat", "ubah": "diubah"}.get(aksi, aksi)
		self.rows.append((bagian, item, status, aksi, ket))


def _akun(ctx, nomor):
	name = frappe.db.get_value("Account", {"company": ctx.company, "account_number": nomor}, "name")
	if not name:
		frappe.throw(f"Berhenti: akun nomor {nomor} tidak ada di company {ctx.company}")
	return name


def _preflight(ctx):
	masalah = []
	if not ctx.company:
		masalah.append(f"company dengan abbr {ABBR} tidak ada")
	if not frappe.get_meta("Customer").has_field("cng_kode_accurate"):
		masalah.append("custom field Customer.cng_kode_accurate belum ada (jalankan bench migrate)")
	for dt, names in (
		("Customer Group", GRUP.values()),
		("Territory", (TERRITORY_ID, TERRITORY_LN)),
		("Tax Category", (TAX_EKSPOR, TAX_FTZ, TAX_LUAR)),
	):
		for n in names:
			if not frappe.db.exists(dt, n):
				masalah.append(f"{dt} '{n}' belum ada (jalankan initial_config)")
	if masalah:
		frappe.throw("Berhenti: " + "; ".join(masalah))


def _same(a, b):
	return cstr(a) == cstr(b)


def _customer(ctx, p):
	values = {
		"customer_name": p["customer_name"],
		"customer_type": p["customer_type"],
		"customer_group": p["customer_group"],
		"territory": p["territory"],
		"default_currency": p["default_currency"],
		"tax_category": p["tax_category"],
		"tax_id": p["tax_id"],
		"customer_details": p["customer_details"],
		"cng_kode_accurate": p["kode"],
	}
	akun = None
	if p["akun"]:
		akun = {"company": ctx.company, "account": _akun(ctx, p["akun"][0]), "advance_account": _akun(ctx, p["akun"][1])}
	label = f"{p['kode']} {p['docname']}"

	name = frappe.db.get_value("Customer", {"cng_kode_accurate": p["kode"]})
	if not name:
		ada = frappe.db.get_value("Customer", p["docname"], ["name", "cng_kode_accurate"], as_dict=True)
		if ada and ada.cng_kode_accurate:
			frappe.throw(f"Berhenti: customer '{p['docname']}' sudah dipakai kode {ada.cng_kode_accurate}")
		name = ada.name if ada else None

	if not name:
		ket = f"{p['customer_group']}, {p['default_currency']}, {p['tax_category']}"
		ctx.add("Customer", label, "KURANG", ket + (f", akun {akun['account']}" if akun else ""))
		doc = frappe.get_doc({"doctype": "Customer", **values})
		if akun:
			doc.append("accounts", akun)
		doc.insert(set_name=p["docname"])
		return doc.name, True

	doc = frappe.get_doc("Customer", name)
	# Nilai kosong dari Accurate tidak menghapus isian yang sudah ada (mis. tax_id yang diisi manual).
	values = {f: v for f, v in values.items() if v not in (None, "") or not doc.get(f)}
	beda = [f"{f}: '{cstr(doc.get(f))}' → '{cstr(v)}'" for f, v in values.items() if f != "customer_details" and not _same(doc.get(f), v)]
	if "customer_details" in values and not _same(doc.customer_details, values["customer_details"]):
		beda.append("customer_details")
	baris = next((r for r in doc.accounts if r.company == ctx.company), None)
	if akun and not (baris and baris.account == akun["account"] and baris.advance_account == akun["advance_account"]):
		beda.append(f"accounts: {akun['account']} / {akun['advance_account']}")
	if not beda:
		ctx.add("Customer", label, "OK")
		return name, False
	ctx.add("Customer", label, "BERBEDA", "; ".join(beda))
	doc.update(values)
	if akun:
		if baris:
			baris.update(akun)
		else:
			doc.append("accounts", akun)
	doc.save()
	return name, False


def _terhubung(doctype, customer):
	return frappe.db.get_value(
		"Dynamic Link",
		{"parenttype": doctype, "link_doctype": "Customer", "link_name": customer},
		"parent",
	)


def _utama(ctx, bagian, label, customer, nilai):
	"""Isi field utama Customer (alamat/kontak utama) yang masih kosong; isian yang sudah ada tidak ditimpa."""
	sekarang = frappe.db.get_value("Customer", customer, list(nilai), as_dict=True)
	isi = {f: v for f, v in nilai.items() if v and not sekarang.get(f)}
	if isi:
		ctx.add(bagian, label, "BERBEDA", "Customer: " + ", ".join(f"{f}={v}" for f, v in isi.items()))
		frappe.db.set_value("Customer", customer, isi, update_modified=False)
	return bool(isi)


def _address(ctx, p, customer):
	a = p["address"]
	if not a:
		return
	label = f"{p['kode']} {a['city']}, {a['country']}"
	ada = _terhubung("Address", customer)
	if ada:
		if not _utama(ctx, "Address", label, customer, {"customer_primary_address": ada}):
			ctx.add("Address", label, "OK", ada)
		return
	ctx.add("Address", label, "KURANG", a["address_line1"][:60])
	doc = frappe.get_doc(
		{
			"doctype": "Address",
			"address_title": p["customer_name"],
			"address_type": "Billing",
			"is_primary_address": 1,
			"is_shipping_address": 1,
			**{k: v for k, v in a.items() if v},
			"links": [{"link_doctype": "Customer", "link_name": customer}],
		}
	)
	doc.insert()
	frappe.db.set_value("Customer", customer, "customer_primary_address", doc.name, update_modified=False)


def _contact(ctx, p, customer):
	c = p["contact"]
	if not c:
		return
	label = f"{p['kode']} {c['first_name'][:40]}"
	ada = _terhubung("Contact", customer)
	if not ada:
		ctx.add("Contact", label, "KURANG", ", ".join(c["phones"] + c["emails"])[:80])
		doc = frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": c["first_name"],
				"is_primary_contact": 1,
				"links": [{"link_doctype": "Customer", "link_name": customer}],
			}
		)
		for i, e in enumerate(c["emails"]):
			doc.append("email_ids", {"email_id": e, "is_primary": int(i == 0)})
		for i, t in enumerate(c["phones"]):
			doc.append("phone_nos", {"phone": t, "is_primary_phone": int(i == 0), "is_primary_mobile_no": int(i == 0)})
		doc.insert()
		ada = doc.name
		label = None
	kontak = frappe.db.get_value("Contact", ada, ["email_id", "mobile_no"], as_dict=True)
	nilai = {"customer_primary_contact": ada, "email_id": kontak.email_id, "mobile_no": kontak.mobile_no}
	if label is None:  # kontak baru: isi field utama tanpa baris laporan tambahan
		frappe.db.set_value("Customer", customer, {k: v for k, v in nilai.items() if v}, update_modified=False)
	elif not _utama(ctx, "Contact", label, customer, nilai):
		ctx.add("Contact", label, "OK", ada)


def _print(ctx, rencana):
	judul = "DRY RUN (disimpan lalu di-rollback)" if ctx.dry_run else "IMPORT"
	print(f"\n=== Import pelanggan Accurate — {judul} ===")
	print(f"Company: {ctx.company}\n")
	w_i = max(len(r[1]) for r in ctx.rows)
	for i, (bagian, item, status, aksi, ket) in enumerate(ctx.rows, 1):
		print(f"{i:>4}  {bagian:<8}  {item:<{w_i}}  {status:<8}  {aksi:<6}  {ket}")
	hitung = defaultdict(int)
	for r in ctx.rows:
		hitung[(r[0], r[2])] += 1
	print("\nRingkasan: " + ", ".join(f"{b} {s} {n}" for (b, s), n in sorted(hitung.items())))
	cek = [p for p in rencana if p["cek"]]
	if cek:
		print(f"\nPerlu dicek ({len(cek)}):")
		for p in cek:
			print(f"  {p['kode']} {p['docname']}: " + "; ".join(p["cek"]))


def run(path, dry_run=True):
	if isinstance(dry_run, str):
		dry_run = dry_run.strip().lower() not in ("0", "false", "no")
	ctx = Ctx(dry_run)
	_preflight(ctx)
	rencana = petakan(baca(path))
	try:
		for p in rencana:
			customer, _baru = _customer(ctx, p)
			_address(ctx, p, customer)
			_contact(ctx, p, customer)
	except Exception:
		frappe.db.rollback()
		if ctx.rows:
			print("\n(Gagal; semua perubahan di-rollback. Sudah diproses:)")
			_print(ctx, rencana)
		raise
	if dry_run:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	_print(ctx, rencana)


# ---------------------------------------------------------------------------------------------------------
# File review


KOLOM_REVIEW = [
	("Kode Accurate", lambda p: p["kode"]),
	("Nama di ERPNext (ID)", lambda p: p["docname"]),
	("Nama Pelanggan", lambda p: p["customer_name"]),
	("Tipe", lambda p: p["customer_type"]),
	("Customer Group", lambda p: p["customer_group"]),
	("Territory", lambda p: p["territory"]),
	("Mata Uang", lambda p: p["default_currency"]),
	("Akun Piutang", lambda p: p["akun"][0] if p["akun"] else "(default 110301)"),
	("Akun Uang Muka", lambda p: p["akun"][1] if p["akun"] else "(default 210102)"),
	("Tax Category", lambda p: p["tax_category"]),
	("NPWP", lambda p: p["tax_id"]),
	("Alamat 1", lambda p: (p["address"] or {}).get("address_line1")),
	("Alamat 2", lambda p: (p["address"] or {}).get("address_line2")),
	("Kota", lambda p: (p["address"] or {}).get("city")),
	("Provinsi", lambda p: (p["address"] or {}).get("state")),
	("Negara", lambda p: (p["address"] or {}).get("country")),
	("Kontak", lambda p: (p["contact"] or {}).get("first_name")),
	("Telepon", lambda p: ", ".join((p["contact"] or {}).get("phones") or [])),
	("Email", lambda p: ", ".join((p["contact"] or {}).get("emails") or [])),
	("Customer Details", lambda p: p["customer_details"]),
	("Perlu Dicek", lambda p: "; ".join(p["cek"])),
	("Alamat Asli Accurate", lambda p: p["sumber"]["Alamat Penagihan"]),
]


def review(path, out):
	"""Tulis hasil pemetaan ke Excel untuk diperiksa sebelum import. Tidak menulis ke database."""
	import openpyxl
	from openpyxl.styles import Alignment, Font, PatternFill

	rencana = petakan(baca(path))
	wb = openpyxl.Workbook()
	ws = wb.active
	ws.title = "Pelanggan"
	ws.append([k for k, _ in KOLOM_REVIEW])
	kuning = PatternFill("solid", fgColor="FFF2CC")
	for p in rencana:
		ws.append([f(p) for _, f in KOLOM_REVIEW])
		if p["cek"]:
			for cell in ws[ws.max_row]:
				cell.fill = kuning
	for cell in ws[1]:
		cell.font = Font(bold=True)
	lebar = {"Nama di ERPNext (ID)": 34, "Nama Pelanggan": 34, "Alamat 1": 40, "Alamat 2": 40, "Customer Details": 40,
		"Perlu Dicek": 45, "Alamat Asli Accurate": 50}  # fmt: skip
	for i, (k, _) in enumerate(KOLOM_REVIEW, 1):
		ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = lebar.get(k, 15)
	for row in ws.iter_rows(min_row=2):
		for cell in row:
			cell.alignment = Alignment(vertical="top", wrap_text=cell.column_letter in ("T", "V"))
	ws.freeze_panes = "C2"
	ws.auto_filter.ref = ws.dimensions

	ring = wb.create_sheet("Ringkasan")
	ring.append(["Hal", "Jumlah"])
	hitung = defaultdict(int)
	for p in rencana:
		hitung[f"Group {p['customer_group']}"] += 1
		hitung[f"Mata uang {p['default_currency']}"] += 1
		hitung[f"Tax Category {p['tax_category']}"] += 1
		hitung["Dengan alamat" if p["address"] else "Tanpa alamat"] += 1
		hitung["Dengan kontak" if p["contact"] else "Tanpa kontak"] += 1
		hitung["Perlu dicek" if p["cek"] else "Tidak perlu dicek"] += 1
	ring.append(["Total pelanggan", len(rencana)])
	for k in sorted(hitung):
		ring.append([k, hitung[k]])
	ring.column_dimensions["A"].width = 32
	wb.save(out)
	print(f"Review: {out} ({len(rencana)} pelanggan, {sum(1 for p in rencana if p['cek'])} perlu dicek)")
