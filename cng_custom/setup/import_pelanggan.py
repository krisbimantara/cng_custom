"""Import master pelanggan dari export Accurate Online ke Customer, Address, dan Contact.

Sumber: workbook export master Accurate ("0 Master Data CNG.xlsx"), sheet "Pelanggan (Master)".

Urutan di site baru (juga production):

    1. bench --site SITE migrate        # pasang custom field cng_kode_accurate (fixture cng_custom)
    2. initial_config.apply             # COA Accurate, Customer Group Lokal/Ekspor, Tax Category
    3. taruh workbook di server: path biasa, atau upload lewat desk (File, Is Private) lalu pakai URL /private/files/...
    4. review  (opsional)  bench --site SITE execute cng_custom.setup.import_pelanggan.review \
                               --kwargs "{'path': '...xlsx', 'out': '.../Pelanggan - Review.xlsx'}"
    5. dry-run             bench --site SITE execute cng_custom.setup.import_pelanggan.run --kwargs "{'path': '...xlsx'}"
    6. import              bench --site SITE execute cng_custom.setup.import_pelanggan.run \
                               --kwargs "{'path': '...xlsx', 'dry_run': False}"

Aturan umum (nama ganda, alamat, kontak, idempotensi, dry-run): lihat ``import_pihak``. Pemetaan khusus pelanggan:

- Kategori Accurate semuanya "Umum", jadi grup dibagi menurut mata uang: IDR → Lokal, valas → Ekspor.
- Territory: Indonesia, atau Rest Of The World untuk valas / alamat luar negeri.
- Tax Category: valas → Ekspor; IDR di Batam (atau tanpa alamat) → Dalam Kawasan FTZ; IDR di luar Batam → Keluar
  Kawasan. Kode pajak Accurate (Detail Transaksi / Jenis Dokumen) tidak konsisten sehingga tidak dipakai.
- Pelanggan valas diberi Party Account: Piutang Usaha {valas} dan Uang Muka Penjualan {valas}. IDR memakai default
  company.
- Tidak diambil: syarat bayar (semua C.O.D), limit piutang (semua 0), kategori harga/diskon, cabang, penjual.
"""

import re

from cng_custom.setup import import_pihak as pihak
from cng_custom.setup.import_pihak import TAX_EKSPOR, TAX_FTZ, TAX_LUAR

GRUP = {True: "Lokal", False: "Ekspor"}  # IDR?
TERRITORY_ID, TERRITORY_LN = "Indonesia", "Rest Of The World"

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


class Pelanggan(pihak.Jenis):
	doctype = "Customer"
	sheet = "Pelanggan (Master)"
	kolom_id = "ID Pelanggan"
	kolom_alamat = "Alamat Penagihan"
	judul = "pelanggan"
	field_nama = "customer_name"
	field_details = "customer_details"
	field_alamat_utama = "customer_primary_address"
	field_kontak_utama = "customer_primary_contact"
	prasyarat = (
		("Customer Group", list(GRUP.values())),
		("Territory", [TERRITORY_ID, TERRITORY_LN]),
		("Tax Category", [TAX_EKSPOR, TAX_FTZ, TAX_LUAR]),
	)
	ringkas = ("customer_group", "default_currency", "tax_category")
	kolom_review = (
		("Tipe", lambda p: p["values"]["customer_type"]),
		("Customer Group", lambda p: p["values"]["customer_group"]),
		("Territory", lambda p: p["values"]["territory"]),
		("Mata Uang", lambda p: p["values"]["default_currency"]),
		("Akun Piutang", lambda p: p["akun"][0] if p["akun"] else "(default 110301)"),
		("Akun Uang Muka", lambda p: p["akun"][1] if p["akun"] else "(default 210102)"),
		("Tax Category", lambda p: p["values"]["tax_category"]),
		("NPWP", lambda p: p["values"]["tax_id"]),
	)

	def khusus(self, d, i):
		cur, negara, nama, cek = i["cur"], i["negara"], i["nama"], i["cek"]
		idr = cur == "IDR"
		if not idr or (negara and negara != "Indonesia"):
			tax_category = TAX_EKSPOR
		elif i["kota"].upper() == "BATAM" or not i["ada_alamat"]:
			tax_category = TAX_FTZ
			if not i["ada_alamat"]:
				cek.append("tanpa alamat: dianggap Batam (FTZ)")
		else:
			tax_category = TAX_LUAR
		if idr and negara and negara != "Indonesia":
			cek.append(f"mata uang IDR tetapi alamat {negara}")
		if idr and re.search(r"HONG ?KONG|\(HK\)|CIXI|LIMITED", nama.upper()):
			cek.append("nama asing, mata uang IDR")
		if not idr and cur not in AKUN_VALAS:
			cek.append(f"akun piutang {cur} tidak ada")
		values = {
			"customer_type": pihak.tipe_usaha(nama),
			"customer_group": GRUP[idr],
			"territory": TERRITORY_ID if (negara or "Indonesia") == "Indonesia" and idr else TERRITORY_LN,
			"default_currency": cur,
			"tax_category": tax_category,
			"tax_id": re.sub(r"\D", "", d["Nomor Wajib Pajak"]) or None,
		}
		return values, (AKUN_VALAS.get(cur) if not idr else None), []


JENIS = Pelanggan()


def run(path, dry_run=True):
	pihak.run(JENIS, path, dry_run)


def review(path, out):
	pihak.review(JENIS, path, out)
