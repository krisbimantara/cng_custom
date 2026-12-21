"""Print format default laporan General Ledger = "General Ledger CNG" (daftar jurnal per voucher), dan
Jurnal Pembayaran = "Jurnal Pembayaran CNG" (tata letak sama, per pembayaran + jurnal selisih kursnya).

Report General Ledger milik ERPNext; kolom default_print_format tidak ditimpa saat sync ERPNext, tetapi hook
ini (after_migrate) tetap memasangnya lagi supaya site baru dan hasil restore ikut. Kolom modified tidak diubah.
Statement of Account (rekening koran satu party) tetap bisa dipilih, dan dibuka langsung dari tombol
Statement of Account di form Customer/Supplier (public/js/statement_of_account.js).
"""

import frappe

DEFAULT_PRINT_FORMAT = {"General Ledger": "General Ledger CNG", "Jurnal Pembayaran": "Jurnal Pembayaran CNG"}


def pasang():
	for report, print_format in DEFAULT_PRINT_FORMAT.items():
		if not frappe.db.exists("Report", report) or not frappe.db.exists("Print Format", print_format):
			continue
		if frappe.db.get_value("Report", report, "default_print_format") != print_format:
			frappe.db.set_value("Report", report, "default_print_format", print_format, update_modified=False)
