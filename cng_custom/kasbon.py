"""Potongan kasbon (advance) karyawan di Journal Entry.

Kasbon dan gaji dicatat lewat Journal Entry (tanpa HRMS). Potongan kasbon di jurnal gaji adalah baris kredit akun
kasbon (110319 Piutang Karyawan) dengan Party karyawan dan Reference ke jurnal kasbonnya; tanpa Reference, Sisa di
laporan Advance Karyawan tidak berkurang.

- kasbon_bersisa: isi dialog tombol Quick Entry → Deduct Employee Advance (public/js/journal_entry.js).
- periksa_potongan: dipanggil saat validate Journal Entry (overrides/journal_entry.py).
"""

import frappe
from frappe import _
from frappe.utils import flt, fmt_money, getdate

from cng_custom.cng_custom.report.advance_karyawan.advance_karyawan import AdvanceKaryawan

# Sisa dihitung dari semua potongan, termasuk yang bertanggal sesudah jurnal ini, agar tidak dipotong dua kali.
SEMUA_TANGGAL = "2999-12-31"


def _kasbon(company, employee=None):
	filters = frappe._dict(company=company, employee=employee, report_date=SEMUA_TANGGAL)
	# Reference di Journal Entry memakai nomor Journal Entry kasbonnya.
	return [r for r in AdvanceKaryawan(filters).run()[1] if r.voucher_type == "Journal Entry"]


@frappe.whitelist()
def kasbon_bersisa(company: str, posting_date: str | None = None):
	"""Kasbon yang masih bersisa, untuk kasbon bertanggal sampai posting_date."""
	frappe.has_permission("Journal Entry", "create", throw=True)
	frappe.has_permission("Employee", "read", throw=True)
	batas = getdate(posting_date)
	return [
		{
			"employee": r.employee,
			"employee_name": r.employee_name,
			"reference_name": r.voucher_no,
			"advance_date": r.posting_date,
			"account": r.account,
			"account_currency": r.currency,
			"advance_amount": r.kasbon,
			"outstanding": r.sisa,
			"remark": r.keterangan,
		}
		for r in _kasbon(company)
		if r.sisa > 0 and r.posting_date <= batas
	]


def periksa_potongan(doc):
	"""Tolak potongan melebihi sisa kasbon; ingatkan bila baris potongan tidak punya Reference."""
	baris = [
		d
		for d in doc.accounts
		if d.party_type == "Employee"
		and d.party
		and flt(d.credit) > 0
		and frappe.get_cached_value("Account", d.account, "account_type") == "Receivable"
	]
	# Reverse Journal Entry atas jurnal kasbon memang mengkredit akun kasbon tanpa Reference.
	if not baris or doc.is_system_generated or doc.reversal_of:
		return

	sisa, nama = {}, {}
	for employee in {d.party for d in baris}:
		for r in _kasbon(doc.company, employee):
			sisa[(r.account, r.employee, r.voucher_no)] = r.sisa
			nama[r.employee] = r.employee_name or r.employee

	potongan, tanpa_reference = {}, []
	for d in baris:
		if d.reference_type == "Journal Entry" and d.reference_name:
			kunci = (d.account, d.party, d.reference_name)
			potongan[kunci] = potongan.get(kunci, 0) + flt(d.credit)
		elif not d.reference_type and any(k[1] == d.party and s > 0 for k, s in sisa.items()):
			tanpa_reference.append(d)

	for kunci, jumlah in potongan.items():
		if kunci in sisa and flt(jumlah - sisa[kunci], 2) > 0:
			mata_uang = frappe.get_cached_value("Company", doc.company, "default_currency")
			frappe.throw(
				_("Potongan kasbon {0} untuk {1} sebesar {2} melebihi sisanya, {3}.").format(
					frappe.bold(kunci[2]),
					frappe.bold(nama[kunci[1]]),
					fmt_money(jumlah, currency=mata_uang),
					fmt_money(max(sisa[kunci], 0), currency=mata_uang),
				),
				title=_("Potongan Melebihi Sisa Kasbon"),
			)

	if tanpa_reference:
		frappe.msgprint(
			_(
				"Baris berikut mengurangi piutang karyawan tanpa Reference ke jurnal kasbonnya, jadi Sisa di laporan "
				"Advance Karyawan tidak berkurang: {0}. Isi lewat tombol Quick Entry → Deduct Employee Advance."
			).format(", ".join(f"#{d.idx} {nama[d.party]}" for d in tanpa_reference)),
			title=_("Potongan Kasbon Tanpa Reference"),
			indicator="orange",
		)
