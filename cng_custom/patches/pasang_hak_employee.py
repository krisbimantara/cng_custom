"""Master Employee dikelola Accounts (keputusan 21 Des 2026): Accounts Manager baca/ubah/buat, Accounts User baca.
Lihat cng_custom/setup/karyawan.py. Idempoten.
"""

from cng_custom.setup import karyawan


def execute():
	karyawan.pasang()
	print("Employee: hak Accounts Manager (baca/ubah/buat) dan Accounts User (baca) dipasang")
