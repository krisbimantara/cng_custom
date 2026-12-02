"""Kerangka import master pihak (pelanggan / pemasok) dari export master Accurate Online.

Dipakai oleh ``import_pelanggan`` dan ``import_pemasok``; masing-masing hanya mendefinisikan ``Jenis`` (sheet, kolom,
doctype, dan pemetaan khusus seperti grup, pajak, dan akun). Bagian umum di sini:

- baca sheet workbook export Accurate; path biasa atau URL File (/private/files/...)
- nama ganda (tanpa beda huruf besar/kecil): ID Accurate terkecil memakai nama asli; sisanya diberi akhiran mata
  uang bila mata uangnya berbeda, atau akhiran ID Accurate bila sama. Nama tampilan tetap nama asli.
- teks alamat: baris kontak (Email, Tel, Contact Person, Attn, PIC, Name:) dipindah ke Contact; nomor registrasi
  (TIN, TRN, ROC, Tax ID, nomor dalam kurung) dan teks alamat asli disimpan di field details
- negara/kota ditebak dari kolom Negara/Kota, lalu dari teks alamat
- simpan idempoten: pihak dicari lewat Kode Accurate (``cng_kode_accurate``), atau lewat nama bila record dibuat
  sebelum import dan belum punya kode. Field hasil pemetaan diperbarui bila berbeda, tetapi nilai kosong dari
  Accurate tidak menghapus isian yang sudah ada. Address/Contact hanya dibuat bila pihak belum punya.
- dry-run benar-benar menyimpan (validasi ERPNext ikut jalan) lalu di-rollback
"""

import os
import re
from collections import defaultdict

import frappe
from frappe.utils import cstr, validate_email_address

ABBR = "CNG"
TAX_EKSPOR, TAX_FTZ, TAX_LUAR = "Ekspor", "Dalam Kawasan FTZ", "Keluar Kawasan"

NEGARA = {  # isi kolom Negara Accurate → Country ERPNext
	"INDONESIA": "Indonesia",
	"CHINA": "China",
	"HONGKONG": "Hong Kong",
	"HONG KONG": "Hong Kong",
	"MALAYSIA": "Malaysia",
	"KOREA": "Korea, Republic of",
	"SINGAPORE": "Singapore",
	"NETHERLANDS": "Netherlands",
	"NETHERLAND": "Netherlands",
	"BELGIUM": "Belgium",
	"GERMANY": "Germany",
	"GERMAN": "Germany",
	"USA": "United States",
	"UNITED STATES": "United States",
	"AUSTRALIA": "Australia",
	"CANADA": "Canada",
	"SLOVENIA": "Slovenia",
	"JAPAN": "Japan",
	"UEA": "United Arab Emirates",
	"UAE": "United Arab Emirates",
}

# Tebakan negara dari teks alamat + kota (+ nama untuk pihak valas) bila kolom Negara kosong. Urutan penting.
NEGARA_KATA = [
	("Hong Kong", r"HONG ?KONG|KOWLOON|NEW TERRITORIES|KWAI CHUNG|KWUN TONG|WAN CHAI|YUEN LONG|SHEUNG SHUI|FANLING|DES VOEUX|\(HK\s?\)"),
	("Malaysia", r"MALAYSIA|SELANGOR|KLANG|PULAU PINANG|PENANG|PERAK|SHAH ALAM|PETALING|SDN\.? ?BHD"),
	("Singapore", r"SINGAPORE|PTE\.? LTD"),
	("China", r"CHINA|GUANGDONG|ZHEJIANG|JIANGSU|JIANGXI|SHANGHAI|SHENZHEN|DONGGUAN|FOSHAN|NINGBO|CIXI|TAIZHOU|WENZHOU|ZHONGSHAN|YUYAO"),
	("Thailand", r"THAILAND|CHONBURI"),
	("Philippines", r"PHILIPPINES|SUBIC"),
	("United Arab Emirates", r"\bUAE\b|\bUEA\b|SHARJAH|DUBAI|AJMAN"),
	("Spain", r"SPAIN|SEVILLA"),
	("Korea, Republic of", r"KOREA"),
	("Netherlands", r"NETHERLAND|ROTTERDAM|HENGELO|DORDRECHT"),
	("Belgium", r"BELGIUM|ANTWERP|HERENTHOUT"),
	("Germany", r"GERMANY|\bGERMAN\b|GMBH"),
	("Slovenia", r"SLOVENIA|LJUBLJANA|KOPER"),
	("Denmark", r"DENMARK|COPENHAGEN"),
	("Japan", r"JAPAN|CHIBA"),
	("Australia", r"AUSTRALIA"),
	("Canada", r"CANADA"),
	("United States", r"UNITED\s*\|?\s*STATES|\bUSA\b"),
	("Indonesia", r"INDONESIA|BATAM|KABIL|NONGSA|SEKUPANG|BATU AJI|MUKA KUNING|TANGERANG|BANDUNG|MEDAN|GRESIK|SEMARANG|JAKARTA"),
]

# Tebakan kota dari teks alamat bila kolom Kota kosong: (kota, pola). Kota Batam dikenali dari kelurahan/kawasannya.
KOTA_KATA = [
	("Batam", r"BATAM|KABIL|NONGSA|SEKUPANG|BATU AJI|MUKA KUNING|TANJUNG UNCANG|PUNGGUR|SUNGAI PANAS|SEI PANAS|BALOI|"
		r"NAGOYA|NAGOA|NAGIYA|BATU AMPAR|LUBUK BAJA|BENGKONG|SAGULUNG|TIBAN|SEI BEDUK|BATU BESAR|BATU MERAH|"
		r"MEGA LEGENDA|CENTRE POIN|INTI SAKTI|DC MALL"),  # fmt: skip
	("Jakarta Selatan", r"CILANDAK|JAKARTA SELATAN"),
	("Tangerang Selatan", r"TANGERANG SELATAN"),
	("Tangerang", r"TANGG?ERANG"),
	("Bandung", r"BANDUNG"),
	("Medan", r"MEDAN"),
	("Gresik", r"GRESIK"),
	("Semarang", r"SEMARANG"),
	("Pekanbaru", r"PEKANBARU"),
	("Hong Kong", r"HONG ?KONG|KOWLOON|NEW TERRITORIES|KWAI CHUNG|KWUN TONG|WAN CHAI|YUEN LONG|SHEUNG SHUI|FANLING|DES VOEUX"),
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
	("Ajman", r"AJMAN"),
	("Sevilla", r"SEVILLA"),
	("Subic", r"SUBIC"),
	("Chonburi", r"CHONBURI"),
	("Pyeongtaek", r"PYEONGTAEK"),
	("Rotterdam", r"ROTTERDAM"),
	("Hengelo", r"HENGELO"),
	("Dordrecht", r"DORDRECHT"),
	("Volendam", r"VOLENDAM"),
	("Antwerp", r"ANTWERP"),
	("Herenthout", r"HERENTHOUT"),
	("Ljubljana", r"LJUBLJANA"),
	("Koper", r"KOPER"),
	("Copenhagen", r"COPENHAGEN"),
	("Aukrug", r"AUKRUG"),
	("Stockelsdorf", r"STOCKELSDORF"),
	("Chiba", r"CHIBA"),
	("New Brunswick", r"NEW BRUNSWICK"),
	("Norcross", r"NORCROSS"),
	("Brea", r"\bBREA\b"),
	("City of Industry", r"CITY OF INDUSTRY"),
	("Saint-Laurent", r"SAINT-LAURENT"),
	("Brisbane", r"MT GRAVATT|CAPALABA"),
]

BENTUK_USAHA = re.compile(
	r"\b(PT|CV|UD|LTD|LIMITED|SDN|BHD|CO|COMPANY|CORP|CORPORATION|INC|PTE|LLP|S\.L|B\.?V|N\.?V|GMBH|D\.O\.O|FZC|"
	r"TBK|KSO|TOKO|TRADING|TRADE|TRADERS|INDUSTR\w*|LOGISTIC\w*|SCRAP|PLAST\w*|ENTERPRISE|INTERNATIONAL|INTL|"
	r"ENGINEERING|USAHA|TELECOM|MATERIAL\w*|ELECTRONIC\w*|TECHNOLOG\w*|METAL\w*|SUPPLY|EXPRESS|SOLUTIONS?|"
	r"MARKETING|RECYCL\w*|SOLAR|ENERGY|DEVICES|NETWORK|TRANSPORT|PRINTING|COMPUTER|MOTOR|BANGUNAN)\b",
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


class Jenis:
	"""Konfigurasi satu jenis pihak. Subclass mengisi atribut dan ``khusus``."""

	doctype = sheet = kolom_id = kolom_alamat = judul = ""
	field_nama = field_details = field_alamat_utama = field_kontak_utama = ""
	prasyarat = ()  # [(doctype, [nama])] yang harus ada (dibuat initial_config)
	ringkas = ()  # field values yang ditampilkan di laporan dan dihitung di sheet Ringkasan
	kolom_review = ()  # [(judul kolom, fungsi(p))] khusus jenis ini

	def khusus(self, d, i):
		"""Pemetaan khusus. ``i``: dict info umum (kode, nama, cur, negara, kota, ada_alamat, cek).
		Mengembalikan (values dict, (nomor akun pihak, nomor akun uang muka) atau None, baris details tambahan)."""
		raise NotImplementedError

	def detail_alamat_sumber(self, d):
		return d[self.kolom_alamat]


# ---------------------------------------------------------------------------------------------------------
# Baca dan petakan


def _path(path):
	path = cstr(path).strip()
	if path.startswith(("/private/files/", "/files/")):
		return frappe.get_site_path(path.lstrip("/") if path.startswith("/private") else "public" + path)
	return path


def baca(jenis, path):
	import openpyxl

	path = _path(path)
	if not os.path.exists(path):
		frappe.throw(f"File tidak ditemukan: {path}")
	wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
	if jenis.sheet not in wb.sheetnames:
		frappe.throw(f"Sheet '{jenis.sheet}' tidak ada di {path}")
	rows = list(wb[jenis.sheet].iter_rows(values_only=True))
	head = [cstr(h).strip() for h in rows[0]]
	data = []
	for r in rows[1:]:
		d = {h: (cstr(v).replace("\xa0", " ").strip() if v is not None else "") for h, v in zip(head, r, strict=False)}
		if d.get(jenis.kolom_id) and d.get("Nama"):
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
			telp += [m.group(0) for m in POLA_TELP.finditer(isi)]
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


def _mata_uang(d):
	cur = d["Mata Uang Utama"] or "IDR"
	return "CNY" if cur == "CNH" else cur  # ERPNext tidak punya CNH


def tipe_usaha(nama):
	return "Company" if BENTUK_USAHA.search(nama) else "Individual"


def petakan(jenis, data):
	"""Baris Accurate → rencana record. Mengembalikan daftar dict, urut ID Accurate."""
	kid = jenis.kolom_id
	data = sorted(data, key=lambda d: d[kid])
	pertama, mirip = {}, defaultdict(list)
	for d in data:
		d["Nama"] = re.sub(r"\s+", " ", d["Nama"]).strip()
		pertama.setdefault(d["Nama"].lower(), d)
		mirip[_kunci_mirip(d["Nama"])].append(d[kid])

	hasil = []
	for d in data:
		kode, nama, cur = d[kid], d["Nama"], _mata_uang(d)
		cek = []

		utama = pertama[nama.lower()]
		if utama is d:
			docname = nama
		elif _mata_uang(utama) != cur:
			docname = f"{nama} - {cur}"
			cek.append(f"nama sama dengan {utama[kid]} (mata uang beda)")
		else:
			docname = f"{nama} - {kode}"
			cek.append(f"nama sama dengan {utama[kid]}: duplikat?")
		lain = [k for k in mirip[_kunci_mirip(nama)] if k != kode and utama[kid] != k]
		if lain and utama is d:
			cek.append("mirip " + ", ".join(lain))

		teks_alamat = d[jenis.kolom_alamat]
		alamat, emails, telp, orang, reg = _pecah_alamat(teks_alamat)
		# Nama ikut dipakai menebak negara hanya untuk pihak valas; pihak IDR bernama asing tetap dianggap lokal.
		teks_cari = " ".join([teks_alamat, d["Kota"], d["Provinsi"], d["Negara"], "" if cur == "IDR" else nama]).upper()

		kolom_negara = d["Negara"].upper().strip(" ,")
		negara = NEGARA.get(kolom_negara) or _cocok(NEGARA_KATA, kolom_negara) or _cocok(NEGARA_KATA, teks_cari)
		if not negara:
			negara = "Indonesia" if cur == "IDR" else None
		kota = re.sub(r"^(kota|kab\.?|kabupaten)\s+", "", d["Kota"].strip(" ,"), flags=re.I)
		if kota.upper() in NEGARA and kota.upper() not in ("SINGAPORE", "HONG KONG", "HONGKONG"):
			kota = ""  # kolom Kota berisi nama negara
		kota = _cocok(KOTA_KATA, kota.upper()) or kota.title()
		if not kota:
			kota = _cocok(KOTA_KATA, teks_cari) or ""

		info = {"kode": kode, "nama": nama, "cur": cur, "negara": negara, "kota": kota, "ada_alamat": bool(alamat), "cek": cek}
		values, akun, detail_khusus = jenis.khusus(d, info)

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
		detail += detail_khusus
		if d["Catatan"]:
			detail.append("Catatan Accurate: " + d["Catatan"])
		if teks_alamat:
			detail.append("Alamat Accurate:\n" + teks_alamat)

		hasil.append(
			{
				"kode": kode,
				"docname": docname,
				"nama": nama,
				"values": values,
				"details": "\n".join(detail) or None,
				"akun": akun,
				"address": address,
				"contact": contact,
				"cek": cek,
				"sumber": d,
			}
		)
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


def _preflight(ctx, jenis):
	masalah = []
	if not ctx.company:
		masalah.append(f"company dengan abbr {ABBR} tidak ada")
	if not frappe.get_meta(jenis.doctype).has_field("cng_kode_accurate"):
		masalah.append(f"custom field {jenis.doctype}.cng_kode_accurate belum ada (jalankan bench migrate)")
	for dt, names in jenis.prasyarat:
		for n in names:
			if not frappe.db.exists(dt, n):
				masalah.append(f"{dt} '{n}' belum ada (jalankan initial_config)")
	if masalah:
		frappe.throw("Berhenti: " + "; ".join(masalah))


def _same(a, b):
	return cstr(a) == cstr(b)


def _pihak(ctx, jenis, p):
	dt = jenis.doctype
	values = {
		jenis.field_nama: p["nama"],
		**p["values"],
		jenis.field_details: p["details"],
		"cng_kode_accurate": p["kode"],
	}
	akun = None
	if p["akun"]:
		akun = {"company": ctx.company, "account": _akun(ctx, p["akun"][0]), "advance_account": _akun(ctx, p["akun"][1])}
	label = f"{p['kode']} {p['docname']}"

	name = frappe.db.get_value(dt, {"cng_kode_accurate": p["kode"]})
	if not name:
		ada = frappe.db.get_value(dt, p["docname"], ["name", "cng_kode_accurate"], as_dict=True)
		if ada and ada.cng_kode_accurate:
			frappe.throw(f"Berhenti: {dt} '{p['docname']}' sudah dipakai kode {ada.cng_kode_accurate}")
		name = ada.name if ada else None

	if not name:
		ket = ", ".join(cstr(v) for f, v in p["values"].items() if f in jenis.ringkas and v)
		ctx.add(dt, label, "KURANG", ket + (f", akun {akun['account']}" if akun else ""))
		doc = frappe.get_doc({"doctype": dt, **values})
		if akun:
			doc.append("accounts", akun)
		doc.insert(set_name=p["docname"])
		return doc.name

	doc = frappe.get_doc(dt, name)
	# Nilai kosong dari Accurate tidak menghapus isian yang sudah ada (mis. tax_id yang diisi manual).
	values = {f: v for f, v in values.items() if v not in (None, "") or not doc.get(f)}
	beda = [
		f"{f}: '{cstr(doc.get(f))}' → '{cstr(v)}'"
		for f, v in values.items()
		if f != jenis.field_details and not _same(doc.get(f), v)
	]
	if jenis.field_details in values and not _same(doc.get(jenis.field_details), values[jenis.field_details]):
		beda.append(jenis.field_details)
	baris = next((r for r in doc.accounts if r.company == ctx.company), None)
	if akun and not (baris and baris.account == akun["account"] and baris.advance_account == akun["advance_account"]):
		beda.append(f"accounts: {akun['account']} / {akun['advance_account']}")
	if not beda:
		ctx.add(dt, label, "OK")
		return name
	ctx.add(dt, label, "BERBEDA", "; ".join(beda))
	doc.update(values)
	if akun:
		if baris:
			baris.update(akun)
		else:
			doc.append("accounts", akun)
	doc.save()
	return name


def _terhubung(doctype, link_doctype, name):
	return frappe.db.get_value(
		"Dynamic Link",
		{"parenttype": doctype, "link_doctype": link_doctype, "link_name": name},
		"parent",
	)


def _utama(ctx, jenis, bagian, label, name, nilai):
	"""Isi field utama pihak (alamat/kontak utama) yang masih kosong; isian yang sudah ada tidak ditimpa."""
	sekarang = frappe.db.get_value(jenis.doctype, name, list(nilai), as_dict=True)
	isi = {f: v for f, v in nilai.items() if v and not sekarang.get(f)}
	if isi:
		ctx.add(bagian, label, "BERBEDA", f"{jenis.doctype}: " + ", ".join(f"{f}={v}" for f, v in isi.items()))
		frappe.db.set_value(jenis.doctype, name, isi, update_modified=False)
	return bool(isi)


def _address(ctx, jenis, p, name):
	a = p["address"]
	if not a:
		return
	label = f"{p['kode']} {a['city']}, {a['country']}"
	ada = _terhubung("Address", jenis.doctype, name)
	if ada:
		if not _utama(ctx, jenis, "Address", label, name, {jenis.field_alamat_utama: ada}):
			ctx.add("Address", label, "OK", ada)
		return
	ctx.add("Address", label, "KURANG", a["address_line1"][:60])
	doc = frappe.get_doc(
		{
			"doctype": "Address",
			"address_title": p["nama"],
			"address_type": "Billing",
			"is_primary_address": 1,
			"is_shipping_address": 1,
			**{k: v for k, v in a.items() if v},
			"links": [{"link_doctype": jenis.doctype, "link_name": name}],
		}
	)
	doc.insert()
	frappe.db.set_value(jenis.doctype, name, jenis.field_alamat_utama, doc.name, update_modified=False)


def _contact(ctx, jenis, p, name):
	c = p["contact"]
	if not c:
		return
	label = f"{p['kode']} {c['first_name'][:40]}"
	ada = _terhubung("Contact", jenis.doctype, name)
	baru = not ada
	if baru:
		ctx.add("Contact", label, "KURANG", ", ".join(c["phones"] + c["emails"])[:80])
		doc = frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": c["first_name"],
				"is_primary_contact": 1,
				"links": [{"link_doctype": jenis.doctype, "link_name": name}],
			}
		)
		for i, e in enumerate(c["emails"]):
			doc.append("email_ids", {"email_id": e, "is_primary": int(i == 0)})
		for i, t in enumerate(c["phones"]):
			doc.append("phone_nos", {"phone": t, "is_primary_phone": int(i == 0), "is_primary_mobile_no": int(i == 0)})
		doc.insert()
		ada = doc.name
	kontak = frappe.db.get_value("Contact", ada, ["email_id", "mobile_no"], as_dict=True)
	nilai = {jenis.field_kontak_utama: ada, "email_id": kontak.email_id, "mobile_no": kontak.mobile_no}
	if baru:  # kontak baru: isi field utama tanpa baris laporan tambahan
		frappe.db.set_value(jenis.doctype, name, {k: v for k, v in nilai.items() if v}, update_modified=False)
	elif not _utama(ctx, jenis, "Contact", label, name, nilai):
		ctx.add("Contact", label, "OK", ada)


def _print(ctx, jenis, rencana):
	judul = "DRY RUN (disimpan lalu di-rollback)" if ctx.dry_run else "IMPORT"
	print(f"\n=== Import {jenis.judul} Accurate — {judul} ===")
	print(f"Company: {ctx.company}\n")
	w_b = max(len(r[0]) for r in ctx.rows)
	w_i = max(len(r[1]) for r in ctx.rows)
	for i, (bagian, item, status, aksi, ket) in enumerate(ctx.rows, 1):
		print(f"{i:>4}  {bagian:<{w_b}}  {item:<{w_i}}  {status:<8}  {aksi:<6}  {ket}")
	hitung = defaultdict(int)
	for r in ctx.rows:
		hitung[(r[0], r[2])] += 1
	print("\nRingkasan: " + ", ".join(f"{b} {s} {n}" for (b, s), n in sorted(hitung.items())))
	cek = [p for p in rencana if p["cek"]]
	if cek:
		print(f"\nPerlu dicek ({len(cek)}):")
		for p in cek:
			print(f"  {p['kode']} {p['docname']}: " + "; ".join(p["cek"]))


def run(jenis, path, dry_run=True):
	if isinstance(dry_run, str):
		dry_run = dry_run.strip().lower() not in ("0", "false", "no")
	ctx = Ctx(dry_run)
	_preflight(ctx, jenis)
	rencana = petakan(jenis, baca(jenis, path))
	try:
		for p in rencana:
			name = _pihak(ctx, jenis, p)
			_address(ctx, jenis, p, name)
			_contact(ctx, jenis, p, name)
	except Exception:
		frappe.db.rollback()
		if ctx.rows:
			print("\n(Gagal; semua perubahan di-rollback. Sudah diproses:)")
			_print(ctx, jenis, rencana)
		raise
	if dry_run:
		frappe.db.rollback()
	else:
		frappe.db.commit()
	_print(ctx, jenis, rencana)


# ---------------------------------------------------------------------------------------------------------
# File review


def review(jenis, path, out):
	"""Tulis hasil pemetaan ke Excel untuk diperiksa sebelum import. Tidak menulis ke database."""
	import openpyxl
	from openpyxl.styles import Alignment, Font, PatternFill

	rencana = petakan(jenis, baca(jenis, path))
	kolom = [
		("Kode Accurate", lambda p: p["kode"]),
		("Nama di ERPNext (ID)", lambda p: p["docname"]),
		("Nama", lambda p: p["nama"]),
		*jenis.kolom_review,
		("Alamat 1", lambda p: (p["address"] or {}).get("address_line1")),
		("Alamat 2", lambda p: (p["address"] or {}).get("address_line2")),
		("Kota", lambda p: (p["address"] or {}).get("city")),
		("Provinsi", lambda p: (p["address"] or {}).get("state")),
		("Negara (alamat)", lambda p: (p["address"] or {}).get("country")),
		("Kontak", lambda p: (p["contact"] or {}).get("first_name")),
		("Telepon", lambda p: ", ".join((p["contact"] or {}).get("phones") or [])),
		("Email", lambda p: ", ".join((p["contact"] or {}).get("emails") or [])),
		("Details", lambda p: p["details"]),
		("Perlu Dicek", lambda p: "; ".join(p["cek"])),
		("Alamat Asli Accurate", lambda p: p["sumber"][jenis.kolom_alamat]),
	]
	wb = openpyxl.Workbook()
	ws = wb.active
	ws.title = jenis.judul.title()
	ws.append([k for k, _ in kolom])
	kuning = PatternFill("solid", fgColor="FFF2CC")
	for p in rencana:
		ws.append([f(p) for _, f in kolom])
		if p["cek"]:
			for cell in ws[ws.max_row]:
				cell.fill = kuning
	for cell in ws[1]:
		cell.font = Font(bold=True)
	lebar = {"Nama di ERPNext (ID)": 34, "Nama": 34, "Alamat 1": 40, "Alamat 2": 40, "Details": 40, "Perlu Dicek": 45,
		"Alamat Asli Accurate": 50}  # fmt: skip
	bungkus = {"Details", "Alamat Asli Accurate"}
	for i, (k, _) in enumerate(kolom, 1):
		huruf = openpyxl.utils.get_column_letter(i)
		ws.column_dimensions[huruf].width = lebar.get(k, 15)
		for (cell,) in ws.iter_rows(min_row=2, min_col=i, max_col=i):
			cell.alignment = Alignment(vertical="top", wrap_text=k in bungkus)
	ws.freeze_panes = "C2"
	ws.auto_filter.ref = ws.dimensions

	ring = wb.create_sheet("Ringkasan")
	ring.append(["Hal", "Jumlah"])
	hitung = defaultdict(int)
	for p in rencana:
		for f in jenis.ringkas:
			hitung[f"{f}: {p['values'].get(f) or '(kosong)'}"] += 1
		hitung["Dengan alamat" if p["address"] else "Tanpa alamat"] += 1
		hitung["Dengan kontak" if p["contact"] else "Tanpa kontak"] += 1
		hitung["Perlu dicek" if p["cek"] else "Tidak perlu dicek"] += 1
	ring.append([f"Total {jenis.judul}", len(rencana)])
	for k in sorted(hitung):
		ring.append([k, hitung[k]])
	ring.column_dimensions["A"].width = 40
	wb.save(out)
	print(f"Review: {out} ({len(rencana)} {jenis.judul}, {sum(1 for p in rencana if p['cek'])} perlu dicek)")
