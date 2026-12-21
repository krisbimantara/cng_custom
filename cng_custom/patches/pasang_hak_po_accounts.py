"""Accounts User / Accounts Manager boleh membaca Purchase Order (baca saja), karena Accounts juga membuat
Purchase Deposit dari PO. Lihat cng_custom/setup/purchase_deposit.py (pasang_hak_po). Idempoten.
"""

from cng_custom.setup import purchase_deposit


def execute():
	purchase_deposit.pasang_hak_po()
