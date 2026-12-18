"""Sumber kurs harian pindah dari Frankfurter (kurs referensi ECB) ke kurs tengah Kurs Transaksi BI (16 Des 2026).

Record Currency Exchange otomatis lama (dibuat Administrator, belum pernah diedit) untuk mata uang kurs harian
diganti kurs BI sejak tanggal record otomatis tertua. Record manual tidak disentuh. Bila BI tidak bisa dihubungi
saat migrate, record lama dibiarkan dan penggantian bisa diulang manual::

    bench --site <site> execute cng_custom.kurs_harian.ganti_otomatis --kwargs "{'dari': '<tanggal>'}"
"""

import frappe

from cng_custom.kurs_harian import KE, MATA_UANG, PEMBUAT_OTOMATIS, ganti_otomatis


def execute():
	tertua = frappe.get_all(
		"Currency Exchange",
		filters={"from_currency": ("in", MATA_UANG), "to_currency": KE, "owner": PEMBUAT_OTOMATIS},
		pluck="date",
		order_by="date asc",
		limit=1,
	)
	if tertua:
		ganti_otomatis(tertua[0])
