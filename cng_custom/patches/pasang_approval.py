"""Workflow approval dokumen (SO, DN, SI, PO, PR, PI, Stock Entry, Purchase Deposit) ke Sales/Purchase/Stock Manager dan hak
penyetuju atas DN/SI/PR/PI, plus notifikasi lonceng Pending Approval ke penyetuju. Lihat
cng_custom/setup/approval.py. Idempoten.
"""

from cng_custom.setup import approval


def execute():
	approval.pasang()
	print(f"Approval: {len(approval.ALUR)} workflow dipasang")
