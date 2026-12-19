"""Kurs harian otomatis: kurs tengah Kurs Transaksi Bank Indonesia → Currency Exchange.

Sumber satu-satunya adalah web service Kurs Transaksi BI (``wskursbi.asmx``, method ``getSubKursLokal3``). Yang
disimpan adalah **kurs tengah**, yaitu (kurs beli + kurs jual) / 2, dibagi satuan kurs BI (JPY dikutip per 100).
Setiap pasangan ``<valas>→IDR`` di ``MATA_UANG`` disimpan sebagai satu record Currency Exchange per tanggal terbit,
dipakai untuk beli dan jual sekaligus. ERPNext memakai record terakhir pada atau sebelum tanggal transaksi, jadi akhir
pekan dan hari libur otomatis memakai kurs hari kerja sebelumnya. Untuk itu Accounts Settings ``allow_stale`` harus
aktif (bawaannya aktif).

* Hanya menambah, tidak pernah mengubah: bila record untuk tanggal dan pasangan itu sudah ada (termasuk yang diinput
  atau dikoreksi manual), record itu dibiarkan. Untuk mengganti kurs suatu hari, edit record-nya langsung.
* BI menerbitkan Kurs Transaksi setiap hari kerja pukul 08.00 WIB. Scheduler (``hooks.py``) berjalan 08.15 WIB dan
  13.15 WIB sebagai susulan. Setiap jalan mengambil ``JANGKAUAN_HARI`` hari terakhir, sehingga hari yang terlewat
  (server mati, internet putus) terisi pada jalan berikutnya.
* Server BI memutus koneksi bila User-Agent-nya bawaan ``requests``/curl, jadi permintaan memakai User-Agent browser.
* Kegagalan ambil dicatat di Error Log (judul ``Kurs harian BI``), tidak menghentikan pasangan lain.
* Pengambilan kurs bawaan ERPNext (Currency Exchange Settings) tetap dinonaktifkan oleh ``setup/initial_config.py``,
  sehingga tidak ada sumber kurs lain selain record dari job ini (dan yang diinput manual).

Pemakaian manual::

    bench --site cng.localhost execute cng_custom.kurs_harian.ambil_harian
    bench --site cng.localhost execute cng_custom.kurs_harian.isi_mundur --kwargs "{'dari': '2026-01-01'}"
    bench --site cng.localhost execute cng_custom.kurs_harian.ganti_otomatis --kwargs "{'dari': '2026-01-01'}"
"""

import xml.etree.ElementTree as ET

import frappe
import requests
from frappe.utils import add_days, flt, getdate, today

SUMBER = "https://www.bi.go.id/biwebservice/wskursbi.asmx/getSubKursLokal3"
# BI me-reset koneksi untuk User-Agent bawaan requests/curl
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
MATA_UANG = ["USD", "EUR", "JPY", "SGD", "CNY"]
KE = "IDR"
JANGKAUAN_HARI = 10
TIMEOUT = 30
JUDUL_LOG = "Kurs harian BI"
# record yang dibuat job (bukan input manual): dibuat Administrator dan belum pernah diedit
PEMBUAT_OTOMATIS = "Administrator"


def ambil_harian():
	"""Job scheduler: isi kurs ``JANGKAUAN_HARI`` hari terakhir yang belum ada."""
	return _sinkron(add_days(today(), -JANGKAUAN_HARI), today(), cetak=False)


def isi_mundur(dari, sampai=None):
	"""Isi kurs untuk rentang tanggal lampau (backfill). ``sampai`` bawaan hari ini."""
	return _sinkron(dari, sampai or today(), cetak=True)


def ganti_otomatis(dari, sampai=None):
	"""Ganti record kurs otomatis lama (mis. dari Frankfurter/ECB) dalam rentang tanggal dengan kurs BI.

	Record otomatis = dibuat Administrator dan belum pernah diedit. Record yang diinput atau dikoreksi manual tidak
	disentuh. Per mata uang: kurs BI diambil dulu; hanya bila berhasil dan ada datanya, record otomatis di rentang itu
	dihapus lalu diisi ulang dari BI. Tanggal yang tidak ada di BI (hari libur nasional) jadi kosong dan ERPNext
	memakai kurs hari kerja sebelumnya. Aman dijalankan ulang.
	"""
	dari, sampai = _rentang(dari, sampai or today())
	hasil = {}
	for cur in _mata_uang_aktif(hasil):
		try:
			kurs = _ambil(cur, dari, sampai)
		except Exception:
			frappe.log_error(JUDUL_LOG, reference_doctype="Currency Exchange")
			hasil[cur] = "gagal ambil (lihat Error Log), record lama dibiarkan"
			continue
		if not kurs:
			hasil[cur] = "BI tidak mengembalikan data, record lama dibiarkan"
			continue
		lama = frappe.get_all(
			"Currency Exchange",
			filters={
				"from_currency": cur,
				"to_currency": KE,
				"date": ("between", (dari, sampai)),
				"owner": PEMBUAT_OTOMATIS,
			},
			fields=["name", "creation", "modified"],
		)
		hapus = [r.name for r in lama if r.creation == r.modified]
		if hapus:
			frappe.db.delete("Currency Exchange", {"name": ("in", hapus)})
		dibuat = [tgl for tgl, rate in sorted(kurs.items()) if _simpan(cur, tgl, rate)]
		hasil[cur] = f"{len(hapus)} record lama dihapus, {len(dibuat)} kurs BI dibuat" + _terakhir(kurs)

	print(f"Ganti kurs otomatis {KE} {dari} s.d. {sampai} dengan kurs tengah BI")
	for cur, ket in hasil.items():
		print(f"  {cur}→{KE}: {ket}")
	return hasil


def _sinkron(dari, sampai, cetak):
	dari, sampai = _rentang(dari, sampai)
	hasil = {}
	for cur in _mata_uang_aktif(hasil):
		if dari > sampai:
			hasil[cur] = "belum ada kurs (rentang di masa depan)"
			continue
		try:
			kurs = _ambil(cur, dari, sampai)
		except Exception:
			frappe.log_error(JUDUL_LOG, reference_doctype="Currency Exchange")
			hasil[cur] = "gagal ambil (lihat Error Log)"
			continue
		dibuat = [tgl for tgl, rate in sorted(kurs.items()) if _simpan(cur, tgl, rate)]
		hasil[cur] = f"{len(dibuat)} dibuat, {len(kurs) - len(dibuat)} sudah ada" + _terakhir(kurs)

	if cetak:
		print(f"Kurs {KE} {dari} s.d. {sampai} (kurs tengah Kurs Transaksi BI)")
		for cur, ket in hasil.items():
			print(f"  {cur}→{KE}: {ket}")
	return hasil


def _rentang(dari, sampai):
	dari, sampai = getdate(dari), getdate(sampai)
	if dari > sampai:
		frappe.throw(f"Tanggal 'dari' ({dari}) setelah 'sampai' ({sampai})")
	# kurs masa depan belum ada
	return dari, min(sampai, getdate(today()))


def _mata_uang_aktif(hasil):
	for cur in MATA_UANG:
		if frappe.db.get_value("Currency", cur, "enabled"):
			yield cur
		else:
			hasil[cur] = "dilewati: mata uang tidak ada / nonaktif"


def _terakhir(kurs):
	if not kurs:
		return ""
	tgl = max(kurs)
	return f" (terakhir {tgl} = {kurs[tgl]:,})"


def _ambil(cur, dari, sampai):
	"""``{"YYYY-MM-DD": kurs_tengah}`` untuk ``cur→IDR`` dari Kurs Transaksi BI.

	BI hanya mengembalikan hari kerja; rentang tanpa data (akhir pekan, masa depan, kode tak dikenal) menghasilkan
	``{}``. Balasan berupa XML .NET DataSet dengan satu ``<Table>`` per tanggal."""
	resp = requests.get(
		SUMBER,
		params={"mts": cur, "startdate": str(dari), "enddate": str(sampai)},
		headers=HEADERS,
		timeout=TIMEOUT,
	)
	resp.raise_for_status()
	akar = ET.fromstring(resp.content)
	if not akar.tag.endswith("DataSet"):
		raise ValueError(f"Balasan BI tidak dikenal: <{akar.tag}>")

	kurs = {}
	for baris in akar.iter("Table"):
		nilai = {kolom.tag: (kolom.text or "").strip() for kolom in baris}
		if nilai.get("mts_subkurslokal") != cur:
			continue
		satuan = flt(nilai.get("nil_subkurslokal")) or 1
		beli, jual = flt(nilai.get("beli_subkurslokal")), flt(nilai.get("jual_subkurslokal"))
		tgl = (nilai.get("tgl_subkurslokal") or "")[:10]
		if not tgl or beli <= 0 or jual <= 0:
			continue
		# 2 desimal seperti tampilan kurs di sistem (Currency Exchange presisi 2).
		kurs[tgl] = flt((beli + jual) / 2 / satuan, 2)
	return kurs


def _simpan(cur, tgl, rate):
	"""Buat record bila belum ada record apa pun (beli/jual) untuk tanggal dan pasangan ini. True bila dibuat."""
	if frappe.db.exists("Currency Exchange", {"date": tgl, "from_currency": cur, "to_currency": KE}):
		return False
	frappe.get_doc(
		{
			"doctype": "Currency Exchange",
			"date": tgl,
			"from_currency": cur,
			"to_currency": KE,
			"exchange_rate": rate,
			"for_buying": 1,
			"for_selling": 1,
		}
	).insert(ignore_permissions=True)
	return True
