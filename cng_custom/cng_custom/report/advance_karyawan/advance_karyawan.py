"""Advance Karyawan: daftar kasbon (uang muka) karyawan, satu baris per kasbon.

ERPNext tanpa HRMS tidak punya laporan ini, dan Accounts Receivable sengaja membuang party Employee. Data diambil
dari Payment Ledger Entry party Employee: kasbon adalah voucher yang mendebit akun kasbon (mis. 110319 Piutang
Karyawan) atas namanya sendiri. Pertanggungjawaban, pengembalian, dan potongan gaji (kredit dengan Reference ke
kasbon) tidak tampil sebagai baris, tetapi mengurangi kolom Sisa kasbonnya sampai Per Tanggal. Kredit tanpa Reference
tidak bisa dikaitkan ke kasbon mana pun, jadi tidak mengurangi Sisa. Sisa minus = dipotong melebihi kasbonnya.
"""

from collections import OrderedDict

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, today


def execute(filters=None):
	return AdvanceKaryawan(frappe._dict(filters or {})).run()


class AdvanceKaryawan:
	def __init__(self, filters):
		if not filters.company:
			frappe.throw(_("Pilih Company."))
		self.f = filters
		self.tanggal = getdate(filters.report_date or today())

	def run(self):
		rows = self.susun(self.ambil_ple())
		return self.kolom(), rows

	# ---- data -------------------------------------------------------------------------------------------

	def ambil_ple(self):
		ple = frappe.qb.DocType("Payment Ledger Entry")
		q = (
			frappe.qb.from_(ple)
			.select(
				ple.posting_date,
				ple.account,
				ple.party,
				ple.voucher_type,
				ple.voucher_no,
				ple.against_voucher_type,
				ple.against_voucher_no,
				ple.amount,
			)
			.where(ple.company == self.f.company)
			.where(ple.party_type == "Employee")
			.where(ple.delinked == 0)
			# akun Payable party Employee adalah utang ke karyawan, bukan kasbon
			.where(ple.account_type == "Receivable")
			.where(ple.posting_date <= self.tanggal)
			.orderby(ple.posting_date)
			.orderby(ple.creation)
		)
		if self.f.employee:
			q = q.where(ple.party == self.f.employee)
		if self.f.account:
			q = q.where(ple.account == self.f.account)
		return q.run(as_dict=True)

	def susun(self, ple):
		kasbon = OrderedDict()
		for e in ple:
			row = kasbon.setdefault(
				(e.against_voucher_type, e.against_voucher_no, e.party, e.account),
				frappe._dict(
					posting_date=e.posting_date,
					voucher_type=e.against_voucher_type,
					voucher_no=e.against_voucher_no,
					employee=e.party,
					account=e.account,
					kasbon=0.0,
					sisa=0.0,
				),
			)
			row.sisa += flt(e.amount)
			if (e.voucher_type, e.voucher_no) == (e.against_voucher_type, e.against_voucher_no):
				# baris voucher kasbon itu sendiri; baris lain adalah penyelesaian yang di-Reference ke kasbon
				row.posting_date = e.posting_date
				row.kasbon += flt(e.amount)

		rows = [r for r in kasbon.values() if flt(r.kasbon, 2) > 0]
		if cint(self.f.bersisa):
			rows = [r for r in rows if flt(r.sisa, 2) > 0]
		karyawan = self.info_karyawan({r.employee for r in rows})
		keterangan = self.info_voucher(rows)
		currency = frappe.get_cached_value("Company", self.f.company, "default_currency")
		hasil = []
		for r in rows:
			emp = karyawan.get(r.employee) or {}
			if self.f.department and emp.get("department") != self.f.department:
				continue
			r.update(
				employee_name=emp.get("employee_name"),
				department=emp.get("department"),
				keterangan=keterangan.get((r.voucher_type, r.voucher_no)),
				kasbon=flt(r.kasbon, 2),
				sisa=flt(r.sisa, 2),
				currency=currency,
			)
			hasil.append(r)
		return hasil

	def info_voucher(self, rows):
		info = {}
		je = [r.voucher_no for r in rows if r.voucher_type == "Journal Entry"]
		pe = [r.voucher_no for r in rows if r.voucher_type == "Payment Entry"]
		if je:
			for d in frappe.get_all("Journal Entry", {"name": ("in", je)}, ["name", "user_remark", "title"]):
				info[("Journal Entry", d.name)] = d.user_remark or d.title
		if pe:
			for d in frappe.get_all("Payment Entry", {"name": ("in", pe)}, ["name", "remarks"]):
				info[("Payment Entry", d.name)] = d.remarks
		return info

	def info_karyawan(self, names):
		if not names:
			return {}
		return {
			d.name: d
			for d in frappe.get_all(
				"Employee", {"name": ("in", list(names))}, ["name", "employee_name", "department"]
			)
		}

	# ---- tampilan ---------------------------------------------------------------------------------------

	def kolom(self):
		return [
			{"label": _("Tanggal"), "fieldname": "posting_date", "fieldtype": "Date", "width": 110},
			{
				"label": _("No. Kasbon"),
				"fieldname": "voucher_no",
				"fieldtype": "Dynamic Link",
				"options": "voucher_type",
				"width": 215,
			},
			{"label": _("Karyawan"), "fieldname": "employee", "fieldtype": "Link", "options": "Employee", "width": 145},
			{"label": _("Nama"), "fieldname": "employee_name", "fieldtype": "Data", "width": 140},
			{"label": _("Departemen"), "fieldname": "department", "fieldtype": "Link", "options": "Department", "width": 140},
			{"label": _("Keterangan"), "fieldname": "keterangan", "fieldtype": "Data", "width": 340},
			{"label": _("Kasbon"), "fieldname": "kasbon", "fieldtype": "Currency", "options": "currency", "width": 150},
			{"label": _("Sisa"), "fieldname": "sisa", "fieldtype": "Currency", "options": "currency", "width": 150},
			{"label": _("Voucher Type"), "fieldname": "voucher_type", "fieldtype": "Data", "hidden": 1},
			{"label": _("Currency"), "fieldname": "currency", "fieldtype": "Link", "options": "Currency", "hidden": 1},
		]
