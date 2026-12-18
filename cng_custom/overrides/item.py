"""Item Name dirapikan dan tidak boleh sama dengan item lain (keputusan 18 Des 2026). ID tetap Item Code.

Perapian (rapikan_item_name), dijalankan saat item baru atau Item Name diubah:
- Spasi ganda/di tepi dibuang; kata huruf kecil dikapitalkan: "PP Plastic scrap hitam" → "PP Plastic Scrap Hitam".
- Singkatan di AKRONIM (kode jenis plastik, PC, FR, GF, LPG, BBM, …) selalu huruf besar: "fr" → "FR";
  kata huruf besar tanpa vokal juga dianggap singkatan.
- Kata huruf besar lain di nama campuran diseragamkan: "PP Plastic Scrap BENING" → "PP Plastic Scrap Bening".
  Nama yang seluruhnya huruf besar ikut dirapikan dengan aturan yang sama ("PCB PAPAN" → "PCB Papan").
- Satuan tetap huruf kecil bila mengikuti angka ("25 mm", "5,5 kg"); "dan", "dll" huruf kecil; teks yang menempel
  pada angka ("4800PSI", "6mm", "Campur2"), huruf tunggal ("( T )", "x") dan kata campuran ("iPhone") tidak diubah.
- Item dengan Jenis Plastik (cng_jenis_plastik) tetap diawali kode jenisnya, persis seperti kodenya ("PC/ABS …",
  "PP.I …"); lihat setup/jenis_plastik.py.

Keunikan: dibandingkan tanpa membedakan huruf besar/kecil dan spasi; item nonaktif ikut dihitung.
"""

import re

import frappe
from frappe import _
from frappe.utils import get_link_to_form

# Dibekukan dari data item 18 Des 2026 (kata yang lebih sering ditulis huruf besar), tanpa kata biasa/merek.
AKRONIM = {
	# jenis plastik
	"ABS", "AS", "EVA", "GPPS", "HDPE", "HIPS", "LCP", "LDPE", "MBS", "MS", "PA", "PARA", "PBT", "PC", "PE", "PEI",
	"PET", "PEX", "PMMA", "POM", "PP", "PPA", "PPE", "PPO", "PPS", "PS", "PVC", "SMMA",
	# lain-lain di master item
	"AAA", "ABC", "AC", "AGC", "AJ", "AK", "ART", "AV", "AW", "BB", "BBM", "BM", "BPJS", "CACO", "CCTV", "CF", "CR",
	"DF", "EP", "ESD", "FE", "FR", "FW", "GF", "GIH", "GIV", "HD", "HP", "HS", "HT", "IC", "II", "JNE", "KARA",
	"KNYY", "KOP", "KSO", "LCD", "LG", "LOLO", "LPG", "MBO", "MCCB", "MHF", "MI", "MP", "MU", "NLGI", "NM", "NZP",
	"OPC", "PAM", "PF", "PH", "PK", "PM", "PPFTZ", "PPH", "PPN", "SIWTG", "SKA", "SKF", "SPX", "TD", "TN", "USA",
	"ZL", "VAT", "NPWP",
}
SATUAN = {
	"kg", "gr", "g", "mg", "ml", "l", "lt", "ltr", "mm", "cm", "m", "km", "mtr", "inch", "in", "pcs", "mic", "micron",
	"w", "kw", "kva", "v", "hp", "rpm", "psi", "cc", "ton", "oz", "ft", "yd", "bar", "mpa",
}
SAMBUNG = {"dll", "dsb", "dan", "atau", "untuk", "dengan", "di", "ke", "dari", "of", "and", "the", "for", "with", "per"}
_KATA = re.compile(r"[^\W\d_]+")  # huruf, termasuk huruf beraksen


def rapikan_item_name(nama, jenis=None):
	nama = re.sub(r"\s+", " ", nama or "").strip()
	if not nama:
		return nama
	besar_semua = not any(c.islower() for c in nama)
	pertama = [True]

	def ubah(m):
		kata = m.group(0)
		awal = pertama[0]
		pertama[0] = False
		sebelum = nama[m.start() - 1] if m.start() else ""
		if len(kata) == 1 or sebelum.isdigit() or (sebelum and sebelum in "'’"):
			return kata  # "( T )", "x", "10ml", "4800PSI", "5/8''"
		if kata.upper() in AKRONIM:
			return kata.upper()
		setelah_angka = re.search(r"\d\s*$", nama[: m.start()])
		if kata.lower() in SATUAN and setelah_angka:
			return kata.lower()
		if kata.isupper() and not set(kata.lower()) & set("aeiouy"):
			return kata  # singkatan tanpa vokal yang belum terdaftar ("SKF", "TNT")
		if kata.isupper() or (len(kata) > 3 and kata[:2].isupper() and not kata[2:].isupper()):
			kata = kata.lower()  # "BENING" → "Bening"; salah ketik "PLastic" → "Plastic"
		elif not besar_semua and not kata.islower():
			return kata  # campuran besar-kecil ("iPhone"): disengaja
		if not awal and kata in SAMBUNG:
			return kata
		return kata.capitalize()

	nama = _KATA.sub(ubah, nama)

	# Kode jenis plastik di depan, persis seperti kodenya (termasuk grade "PP.I").
	if jenis and jenis != "CAMPURAN":
		m = re.match(re.escape(jenis) + r"(?=[ .]|$)", nama, re.I)
		if m:
			nama = jenis + nama[m.end() :]
	return nama


def before_validate(doc, method=None):
	if not (doc.is_new() or doc.has_value_changed("item_name")):
		return
	masuk = doc.item_name
	doc.item_name = rapikan_item_name(masuk, doc.get("cng_jenis_plastik"))
	# Description yang diawali Item Name (bawaan ERPNext) ikut nama baru.
	lama = (doc.get_doc_before_save() or frappe._dict()).get("item_name")
	desc = doc.description or ""
	for awalan in filter(None, {masuk, lama}):
		if awalan != doc.item_name and desc.startswith(awalan):
			doc.description = doc.item_name + desc[len(awalan) :]
			break


def validate(doc, method=None):
	if doc.is_new() or doc.has_value_changed("item_name"):
		cek_item_name_unik(doc)


def cek_item_name_unik(doc):
	nama = re.sub(r"\s+", " ", doc.item_name or "").strip()
	if not nama:
		return
	doc.item_name = nama
	sama = frappe.db.sql(
		"""select name, disabled from `tabItem`
		where lower(trim(regexp_replace(item_name, '[[:space:]]+', ' '))) = lower(%(nama)s)
			and name != %(name)s
		limit 1""",
		{"nama": nama, "name": doc.name or ""},
		as_dict=True,
	)
	if sama:
		frappe.throw(
			_("Item Name {0} sudah dipakai item {1}{2}. Gunakan Item Name lain.").format(
				frappe.bold(nama),
				get_link_to_form("Item", sama[0].name),
				_(" (nonaktif)") if sama[0].disabled else "",
			),
			title=_("Item Name Ganda"),
		)
