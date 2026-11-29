"""Kurs harian otomatis: Frankfurter (kurs referensi ECB) → Currency Exchange.

Setiap pasangan ``<valas>→IDR`` di ``MATA_UANG`` disimpan sebagai satu record Currency Exchange per tanggal terbit
(beli dan jual sekaligus). ERPNext memakai record terakhir pada atau sebelum tanggal transaksi, jadi akhir pekan
dan hari libur ECB otomatis memakai kurs hari kerja sebelumnya (Accounts Settings ``allow_stale`` harus aktif,
bawaannya aktif).

* Hanya menambah, tidak pernah mengubah: bila record untuk tanggal dan pasangan itu sudah ada (termasuk yang diinput
  atau dikoreksi manual), record itu dibiarkan. Untuk mengganti kurs suatu hari, edit record-nya langsung.
* Scheduler (``hooks.py``) berjalan 23:30 WIB, setelah ECB menerbitkan kurs (±16:00 CET), dan 07:30 WIB sebagai
  susulan. Setiap jalan mengambil ``JANGKAUAN_HARI`` hari terakhir, sehingga hari yang terlewat (server mati,
  internet putus) terisi pada jalan berikutnya.
* Kegagalan ambil dicatat di Error Log (judul ``Kurs harian Frankfurter``), tidak menghentikan pasangan lain.
* Pengambilan kurs bawaan ERPNext (Currency Exchange Settings) tetap dinonaktifkan oleh ``setup/initial_config.py``.

Catatan: ini kurs referensi ECB, bukan kurs tengah BI maupun Kurs Pajak (KMK).

Pemakaian manual::

    bench --site cng.localhost execute cng_custom.kurs_harian.ambil_harian
    bench --site cng.localhost execute cng_custom.kurs_harian.isi_mundur --kwargs "{'dari': '2026-01-01'}"
"""

import frappe
import requests
from frappe.utils import add_days, getdate, today

SUMBER = "https://api.frankfurter.dev/v1"
MATA_UANG = ["USD", "EUR", "JPY", "SGD", "CNY"]
KE = "IDR"
JANGKAUAN_HARI = 10
TIMEOUT = 20
JUDUL_LOG = "Kurs harian Frankfurter"


def ambil_harian():
	"""Job scheduler: isi kurs ``JANGKAUAN_HARI`` hari terakhir yang belum ada."""
	return _sinkron(add_days(today(), -JANGKAUAN_HARI), today(), cetak=False)


def isi_mundur(dari, sampai=None):
	"""Isi kurs untuk rentang tanggal lampau (backfill). ``sampai`` bawaan hari ini."""
	return _sinkron(dari, sampai or today(), cetak=True)


def _sinkron(dari, sampai, cetak):
	dari, sampai = getdate(dari), getdate(sampai)
	if dari > sampai:
		frappe.throw(f"Tanggal 'dari' ({dari}) setelah 'sampai' ({sampai})")
	# kurs masa depan belum ada; Frankfurter menjawab 404 untuk rentang yang seluruhnya di masa depan
	sampai = min(sampai, getdate(today()))

	hasil = {}
	for cur in MATA_UANG:
		if dari > sampai:
			hasil[cur] = "belum ada kurs (rentang di masa depan)"
			continue
		if not frappe.db.get_value("Currency", cur, "enabled"):
			hasil[cur] = "dilewati: mata uang tidak ada / nonaktif"
			continue
		try:
			kurs = _ambil(cur, dari, sampai)
		except Exception:
			frappe.log_error(JUDUL_LOG, reference_doctype="Currency Exchange")
			hasil[cur] = "gagal ambil (lihat Error Log)"
			continue
		dibuat = [tgl for tgl, rate in sorted(kurs.items()) if _simpan(cur, tgl, rate)]
		hasil[cur] = f"{len(dibuat)} dibuat, {len(kurs) - len(dibuat)} sudah ada" + (
			f" (terakhir {max(kurs)} = {kurs[max(kurs)]:,})" if kurs else ""
		)

	if cetak:
		print(f"Kurs {KE} {dari} s.d. {sampai} (Frankfurter/ECB)")
		for cur, ket in hasil.items():
			print(f"  {cur}→{KE}: {ket}")
	return hasil


def _ambil(cur, dari, sampai):
	"""``{tanggal: kurs}`` untuk ``cur→IDR``. Rentang tanpa hari kerja ECB mengembalikan kurs hari kerja sebelumnya.

	Frankfurter menjawab 404 untuk rentang yang belum ada datanya (mis. hari ini sebelum kurs terbit)."""
	resp = requests.get(f"{SUMBER}/{dari}..{sampai}", params={"base": cur, "symbols": KE}, timeout=TIMEOUT)
	if resp.status_code == 404:
		return {}
	resp.raise_for_status()
	kurs = {}
	for tgl, nilai in (resp.json().get("rates") or {}).items():
		rate = nilai.get(KE)
		if isinstance(rate, int | float) and not isinstance(rate, bool) and rate > 0:
			kurs[tgl] = rate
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
