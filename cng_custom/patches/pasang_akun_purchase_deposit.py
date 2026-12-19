"""Akun Uang Jaminan Kontainer (110513, per mata uang) dan Beban Klaim Kontainer (600042) untuk doctype Deposit
Pembelian. Akun yang nomornya sudah ada dilewati. Lihat cng_custom/setup/purchase_deposit.py.
"""

from cng_custom.setup import purchase_deposit


def execute():
	purchase_deposit.run(apply=1)
