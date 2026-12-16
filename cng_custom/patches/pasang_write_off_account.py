"""Company Write Off Account = 720002 Beban Adm. Bank & Buku Cek/Giro (keputusan 15 Des 2026).

Dipakai tombol Write Off Difference Amount di Payment Entry: customer membayar kurang karena dipotong biaya bank,
baris Deductions terisi akun, Cost Center, dan Amount sekaligus. Hanya mengisi yang masih kosong. Idempoten.
"""

import frappe


def execute():
	for company in frappe.get_all("Company", filters={"write_off_account": ("in", ("", None))}, pluck="name"):
		akun = frappe.db.get_value("Account", {"company": company, "account_number": "720002", "is_group": 0})
		if akun:
			frappe.db.set_value("Company", company, "write_off_account", akun)
			print(f"{company}: Write Off Account = {akun}")
