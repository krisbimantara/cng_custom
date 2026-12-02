"""Import master pemasok dari export Accurate Online ke Supplier, Address, dan Contact.

Sumber: workbook export master Accurate ("0 Master Data CNG.xlsx"), sheet "Pemasok (Master)". Urutan dan perintahnya
sama dengan ``import_pelanggan`` (migrate → initial_config → review → dry-run → import), dengan modul
``cng_custom.setup.import_pemasok``.

Aturan umum (nama ganda, alamat, kontak, idempotensi, dry-run): lihat ``import_pihak``. Pemetaan khusus pemasok:

- Supplier Group = kategori pemasok Accurate (Umum, Jasa, Bahan Baku, Reimburse; Bank dan Gaji ikut dibuat).
- Supplier Type: kolom Tipe Pemasok bila diisi, selain itu ditebak dari bentuk usaha di nama.
- Tax Category menentukan template pajak pembelian lewat Tax Rule, dan diambil dari kode Detail Transaksi Accurate
  karena lokasi tidak bisa dipakai (banyak pemasok jasa di Batam menerbitkan faktur ber-PPN):
    CTAS_KEPADA_SELAIN_PEMUNGUT_PPN, PRLHNDLMNEGERI_PPN → Keluar Kawasan (PPN Masukan 11%)
    PRLHNDLMNEGERI_BKN_PPN, kosong                  → Dalam Kawasan FTZ (Tanpa PPN)
    pemasok valas (luar negeri)                      → kosong (impor: PPN dibayar lewat PIB, bukan di faktur)
    CTAS_IMPOR_BARANG_KENA_PAJAK untuk pemasok IDR   → kosong, ditandai
- tax_id = NPWP, atau NIK bila NPWP kosong. Kode pajak Accurate dan NIK disimpan di Supplier Details.
- Country diisi dari alamat (Indonesia untuk pemasok IDR tanpa alamat).
- Pemasok valas diberi Party Account: Hutang Usaha {valas} dan Uang Muka Pembelian {valas}. IDR memakai default
  company.
- Tidak diambil: syarat bayar (semua C.O.D), cabang, "Default Faktur sudah termasuk Pajak" (diatur di template).
"""

import re

from cng_custom.setup import import_pihak as pihak
from cng_custom.setup.import_pihak import TAX_FTZ, TAX_LUAR

# Kategori pemasok Accurate → Supplier Group
GRUP = {
	"Umum": "Umum",
	"Jasa": "Jasa",
	"Bahan Baku": "Bahan Baku",
	"REIMBURSE": "Reimburse",
	"Bank": "Bank",
	"Gaji": "Gaji",
}

KODE_PPN = ("CTAS_KEPADA_SELAIN_PEMUNGUT_PPN", "PRLHNDLMNEGERI_PPN")
KODE_BUKAN_PPN = ("PRLHNDLMNEGERI_BKN_PPN", "")
KODE_IMPOR = "CTAS_IMPOR_BARANG_KENA_PAJAK"

# Party Account per mata uang: (hutang usaha, uang muka pembelian), nomor COA Accurate. CNH dicatat sebagai CNY.
AKUN_VALAS = {
	"USD": ("210103", "110304"),
	"GBP": ("210105", "110306"),
	"CNY": ("210107", "110308"),
	"EUR": ("210109", "110310"),
	"JPY": ("210111", "110312"),
	"SGD": ("210113", "110314"),
	"AUD": ("210115", "110316"),
	"HKD": ("210117", "110318"),
}


class Pemasok(pihak.Jenis):
	doctype = "Supplier"
	sheet = "Pemasok (Master)"
	kolom_id = "ID Pemasok"
	kolom_alamat = "Alamat Pembayaran"
	judul = "pemasok"
	field_nama = "supplier_name"
	field_details = "supplier_details"
	field_alamat_utama = "supplier_primary_address"
	field_kontak_utama = "supplier_primary_contact"
	prasyarat = (
		("Supplier Group", sorted(set(GRUP.values()))),
		("Tax Category", [TAX_FTZ, TAX_LUAR]),
	)
	ringkas = ("supplier_group", "default_currency", "tax_category")
	kolom_review = (
		("Tipe", lambda p: p["values"]["supplier_type"]),
		("Supplier Group", lambda p: p["values"]["supplier_group"]),
		("Negara", lambda p: p["values"]["country"]),
		("Mata Uang", lambda p: p["values"]["default_currency"]),
		("Akun Hutang", lambda p: p["akun"][0] if p["akun"] else "(default 210101)"),
		("Akun Uang Muka", lambda p: p["akun"][1] if p["akun"] else "(default 110302)"),
		("Tax Category", lambda p: p["values"]["tax_category"]),
		("Kode Pajak Accurate", lambda p: p["sumber"]["Detail Transaksi"]),
		("NPWP / NIK", lambda p: p["values"]["tax_id"]),
	)

	def khusus(self, d, i):
		cur, negara, nama, cek = i["cur"], i["negara"], i["nama"], i["cek"]
		idr = cur == "IDR"
		# Pemasok IDR beralamat luar negeri (pelayaran, dsb.) menagih lewat agen Indonesia: ikuti kode pajak Accurate.
		luar_negeri = not idr
		kode_pajak = d["Detail Transaksi"]

		if luar_negeri:
			tax_category = None
			if kode_pajak in KODE_PPN:
				cek.append(f"kode PPN Accurate ({kode_pajak}) untuk pemasok luar negeri: dianggap impor")
		elif kode_pajak in KODE_PPN:
			tax_category = TAX_LUAR
		elif kode_pajak in KODE_BUKAN_PPN:
			tax_category = TAX_FTZ
			if not kode_pajak:
				cek.append("kode pajak Accurate kosong: dianggap tanpa PPN")
		else:
			tax_category = None
			cek.append(f"kode pajak Accurate {kode_pajak} untuk pemasok IDR: Tax Category dikosongkan")
		if idr and negara and negara != "Indonesia":
			cek.append(f"mata uang IDR tetapi alamat {negara}")
		if not idr and cur not in AKUN_VALAS:
			cek.append(f"akun hutang {cur} tidak ada")

		kategori = d["Kategori"] or "Umum"
		if kategori not in GRUP:
			cek.append(f"kategori Accurate '{kategori}' tidak dikenal: masuk Umum")
		tipe = {"COMPANY": "Company", "INDIVIDUAL": "Individual"}.get(d["Tipe Pemasok"].upper()) or pihak.tipe_usaha(nama)

		npwp = re.sub(r"\D", "", d["NPWP"])
		nik = re.sub(r"\D", "", d["NIK"])
		detail = []
		pajak = [f"Detail Transaksi={kode_pajak}" if kode_pajak else "", f"Jenis Dokumen={d['Jenis Dokumen']}" if d["Jenis Dokumen"] else ""]
		if d["Default Faktur sudah termasuk Pajak"]:
			pajak.append(f"Faktur termasuk pajak={d['Default Faktur sudah termasuk Pajak']}")
		if any(pajak):
			detail.append("Pajak Accurate: " + ", ".join(x for x in pajak if x))
		if nik and nik != npwp:
			detail.append(f"NIK: {nik}")

		values = {
			"supplier_type": tipe,
			"supplier_group": GRUP.get(kategori, "Umum"),
			"country": negara or ("Indonesia" if idr else None),
			"default_currency": cur,
			"tax_category": tax_category,
			"tax_id": npwp or nik or None,
		}
		return values, (AKUN_VALAS.get(cur) if not idr else None), detail


JENIS = Pemasok()


def run(path, dry_run=True):
	pihak.run(JENIS, path, dry_run)


def review(path, out):
	pihak.review(JENIS, path, out)
