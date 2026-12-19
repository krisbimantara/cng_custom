"""Bulatkan kurs yang sudah tersimpan di Currency Exchange ke 2 desimal.

Presisi field kurs diturunkan ke 2 lewat fixtures (hooks._KURS_2_DIGIT). Record lama dari
BI menyimpan kurs tengah sampai 6 desimal (mis. 2752,085); tanpa patch ini tampilan 2752,09
tapi transaksi baru tetap menarik 2752,085. Transaksi yang sudah ada tidak diubah.
"""

import frappe
from frappe.utils import flt


def execute():
	for name, rate in frappe.get_all("Currency Exchange", fields=["name", "exchange_rate"], as_list=True):
		baru = flt(rate, 2)
		if baru != flt(rate, 9):
			frappe.db.set_value("Currency Exchange", name, "exchange_rate", baru, update_modified=False)
