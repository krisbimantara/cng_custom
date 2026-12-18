"""Nama Customer dan Supplier dirapikan saat dibuat (atau saat namanya diubah).

- Spasi ganda dibuang; awalan badan usaha "PT.", "PT.ABC", "P.T." → "PT ABC" (juga CV, UD, PD).
- Nama yang diketik SEMUA HURUF BESAR diubah ke Title Case:
  "DONGGUAN FEIHONG TRADING CO.,LTD" → "Dongguan Feihong Trading Co.,Ltd".
  Singkatan tanpa huruf vokal (SCM, LJM, LLC, HK) dan daftar HURUF_BESAR tetap huruf besar.
- Selain itu hanya kata yang huruf kecil semua yang dikapitalkan; kata yang sudah memuat huruf
  besar dianggap disengaja ("PT Bank BCA", "eBay"). Singkatan yang terlanjur ter-Title-Case
  ("Bca") bisa dikoreksi manual dengan mengubah Customer Name lalu simpan.

Karena Customer/Supplier dinamai dari Customer Name/Supplier Name, nama yang sudah rapi ini juga menjadi ID-nya.
"""

import re

# Singkatan yang tetap huruf besar saat Title Case.
HURUF_BESAR = {
	"PT", "CV", "UD", "PD",
	"LLC", "LLP", "JSC", "PLC", "NV", "BV",
	"USA", "UK", "UAE", "HK", "PRC",
	"II", "III", "IV",
	"SA", "AG", "BCA", "BNI", "BRI", "BTN", "BSI", "PLN", "PDAM", "SPBU", "KPR", "ATK", "CMA", "SITC",
}
# Ejaan khusus.
KHUSUS = {"gmbh": "GmbH"}
# Kata sambung huruf kecil bila bukan kata pertama.
HURUF_KECIL = {"and", "of", "the", "dan", "for", "de"}
# Kata tanpa vokal yang BUKAN singkatan, jadi tetap Title Case.
BUKAN_SINGKATAN = {"ltd", "sdn", "bhd", "pty", "tbk", "mr", "mrs", "ms", "dr", "jr", "sr", "st"}
BADAN_USAHA = ("PT", "CV", "UD", "PD")

_AWALAN = re.compile(r"^(P\.?\s*T|C\.?\s*V|U\.?\s*D|P\.?\s*D)\s*\.\s*|^(PT|CV|UD|PD)\s+", re.IGNORECASE)
_KATA = re.compile(r"[^\W\d_]+")  # huruf, termasuk huruf beraksen (Ž, é)


def rapikan_nama(nama):
	nama = re.sub(r"\s+", " ", (nama or "")).strip()
	if not nama:
		return nama

	# Awalan badan usaha: "PT.ABC" / "PT. ABC" / "P.T. ABC" / "pt abc" → "PT ABC".
	sisa = nama
	m = _AWALAN.match(nama)
	if m:
		awalan = re.sub(r"[^A-Za-z]", "", m.group(0)).upper()
		if awalan in BADAN_USAHA and nama[m.end() :].strip():
			sisa = nama[m.end() :].strip()
			nama = f"{awalan} {sisa}"

	# Huruf besar semua (awalan badan usaha tidak dihitung) → Title Case penuh;
	# selain itu hanya kata huruf kecil yang dikapitalkan.
	huruf_besar_semua = not any(c.islower() for c in sisa)

	pertama = [True]

	def ubah(m):
		kata = m.group(0)
		sebelum = nama[m.start() - 1] if m.start() else ""
		awal = pertama[0]
		pertama[0] = False
		if not huruf_besar_semua and not kata.islower():
			return kata  # sudah memuat huruf besar: disengaja
		if kata.lower() in KHUSUS:
			return KHUSUS[kata.lower()]
		if kata.upper() in HURUF_BESAR:
			return kata.upper()
		if sebelum.isdigit():  # "3M" tetap, "650jt" tetap, "2ND" → "2nd"
			return kata.lower() if kata.lower() in ("st", "nd", "rd", "th") else kata
		if (
			huruf_besar_semua
			and len(kata) > 1
			and not set(kata.lower()) & set("aeiouy")
			and kata.lower() not in BUKAN_SINGKATAN
		):
			return kata.upper()  # "SCM", "LJM", "HK"
		if sebelum in ("'", "’") and len(kata) == 1:  # "JOHN'S" → "John's"
			return kata.lower()
		if not awal and kata.lower() in HURUF_KECIL:
			return kata.lower()
		return kata.capitalize()

	return _KATA.sub(ubah, nama)


FIELD_NAMA = {"Customer": "customer_name", "Supplier": "supplier_name"}


def before_insert(doc, method=None):
	field = FIELD_NAMA[doc.doctype]
	doc.set(field, rapikan_nama(doc.get(field)))


def validate(doc, method=None):
	field = FIELD_NAMA[doc.doctype]
	if not doc.is_new() and doc.has_value_changed(field):
		doc.set(field, rapikan_nama(doc.get(field)))
