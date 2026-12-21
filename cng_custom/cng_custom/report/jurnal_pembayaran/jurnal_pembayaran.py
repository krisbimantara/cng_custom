"""Jurnal Pembayaran: baris GL Payment Entry beserta Journal Entry selisih kurs yang dibuat dari pembayaran itu.

Sejak v15 ERPNext membukukan selisih kurs invoice vs pembayaran sebagai Journal Entry terpisah (voucher type
"Exchange Gain Or Loss"), yang di General Ledger biasa tampil jauh dari Payment Entry-nya (urut per jenis dokumen)
dan tidak ikut bila General Ledger difilter satu Voucher No. Report ini berbentuk seperti General Ledger (satu baris
per GL Entry), tetapi urutannya per pembayaran: baris Payment Entry, langsung disusul baris Journal Entry selisih
kursnya.

Journal Entry dikaitkan lewat baris Journal Entry Account dengan Reference = Payment Entry tersebut (baris akun laba/rugi
kurs). Kolom Laba/(Rugi) Kurs = kredit - debit di baris akun Exchange Gain / Loss Account milik Company, baik dari
baris Deductions Payment Entry maupun dari Journal Entry selisih kurs.
"""

import frappe
from frappe import _
from frappe.utils import getdate

JE_SELISIH_KURS = "Exchange Gain Or Loss"


@frappe.whitelist()
def ada_selisih_kurs(payment_entry):
	"""True bila Payment Entry punya Journal Entry selisih kurs (untuk tombol Jurnal di form Payment Entry)."""
	frappe.has_permission("Payment Entry", "read", payment_entry, throw=True)
	return bool(
		frappe.db.sql(
			"""select 1 from `tabJournal Entry Account` jea
			join `tabJournal Entry` je on je.name = jea.parent
			where je.docstatus = 1 and je.voucher_type = %s
				and jea.reference_type = 'Payment Entry' and jea.reference_name = %s
			limit 1""",
			(JE_SELISIH_KURS, payment_entry),
		)
	)


def execute(filters=None):
	return JurnalPembayaran(frappe._dict(filters or {})).run()


class JurnalPembayaran:
	def __init__(self, filters):
		self.f = filters
		if not filters.company:
			frappe.throw(_("Pilih Company."))
		company = frappe.get_cached_doc("Company", filters.company)
		self.currency = company.default_currency
		self.akun_kurs = {a for a in [company.exchange_gain_loss_account] if a}

	def run(self):
		pes = self.ambil_payment_entry()
		jes = self.ambil_je_selisih_kurs([p.name for p in pes])
		if self.f.hanya_selisih_kurs:
			pes = [p for p in pes if jes.get(p.name)]
		gl = self.ambil_gl([p.name for p in pes] + [j for daftar in jes.values() for j in daftar])

		data, total = [], frappe._dict(debit=0.0, credit=0.0, laba_kurs=0.0)
		for pe in pes:
			for voucher in [pe.name, *jes.get(pe.name, [])]:
				for g in gl.get(voucher, []):
					data.append(self.baris(g, pe.name))
					total.debit += g.debit
					total.credit += g.credit
					total.laba_kurs += data[-1].get("laba_kurs") or 0

		if data:
			data.append(
				{
					"account": _("Total"),
					"debit": total.debit,
					"credit": total.credit,
					"laba_kurs": total.laba_kurs,
					"currency": self.currency,
					"bold": 1,
				}
			)
		return self.kolom(), data

	def baris(self, g, pembayaran):
		valas = g.account_currency and g.account_currency != self.currency
		return {
			"posting_date": g.posting_date,
			"account": g.account,
			# Sisi yang nol dikosongkan supaya mudah dibaca. Valas tetap tampil (bisa 0) di sisi baris itu,
			# mis. Journal Entry selisih kurs mengubah Rupiah piutang USD tanpa mengubah saldo USD-nya.
			"debit": g.debit or None,
			"credit": g.credit or None,
			"debit_valas": g.debit_in_account_currency if valas and g.debit else None,
			"credit_valas": g.credit_in_account_currency if valas and g.credit else None,
			"account_currency": g.account_currency,
			"voucher_type": g.voucher_type,
			"voucher_subtype": g.voucher_subtype,
			"voucher_no": g.voucher_no,
			"against": g.against,
			"party_type": g.party_type,
			"party": g.party,
			"against_voucher_type": g.against_voucher_type,
			"against_voucher": g.against_voucher,
			"laba_kurs": (g.credit - g.debit) if g.account in self.akun_kurs else None,
			"pembayaran": pembayaran,
			"currency": self.currency,
		}

	def ambil_payment_entry(self):
		f = self.f
		cond = {"company": f.company, "docstatus": 1}
		if f.payment_entry:
			cond["name"] = f.payment_entry
		else:
			if not (f.from_date and f.to_date):
				frappe.throw(_("Isi Dari Tanggal dan Sampai Tanggal, atau pilih satu Payment Entry."))
			if getdate(f.from_date) > getdate(f.to_date):
				frappe.throw(_("Dari Tanggal tidak boleh setelah Sampai Tanggal."))
			cond["posting_date"] = ["between", [f.from_date, f.to_date]]
			if f.payment_type:
				cond["payment_type"] = f.payment_type
			if f.party_type:
				cond["party_type"] = f.party_type
			if f.party:
				cond["party"] = f.party
		return frappe.get_all("Payment Entry", filters=cond, fields=["name"], order_by="posting_date, name")

	def ambil_je_selisih_kurs(self, pe_names):
		"""{payment entry: [journal entry selisih kurs, ...]}"""
		if not pe_names:
			return {}
		je = frappe.qb.DocType("Journal Entry")
		jea = frappe.qb.DocType("Journal Entry Account")
		rows = (
			frappe.qb.from_(jea)
			.join(je)
			.on(je.name == jea.parent)
			.select(jea.reference_name, je.name, je.posting_date)
			.where(
				(je.docstatus == 1)
				& (je.voucher_type == JE_SELISIH_KURS)
				& (jea.reference_type == "Payment Entry")
				& (jea.reference_name.isin(pe_names))
			)
			.distinct()
			.orderby(je.posting_date)
			.orderby(je.name)
			.run(as_dict=True)
		)
		hasil, dipakai = {}, set()
		for r in rows:
			if r.name in dipakai:
				continue
			dipakai.add(r.name)
			hasil.setdefault(r.reference_name, []).append(r.name)
		return hasil

	def ambil_gl(self, vouchers):
		"""{voucher: [gl entry, ...]}, debit dulu lalu kredit."""
		if not vouchers:
			return {}
		rows = frappe.get_all(
			"GL Entry",
			filters={"voucher_no": ["in", vouchers], "is_cancelled": 0, "company": self.f.company},
			fields=[
				"voucher_type",
				"voucher_subtype",
				"voucher_no",
				"posting_date",
				"account",
				"debit",
				"credit",
				"debit_in_account_currency",
				"credit_in_account_currency",
				"account_currency",
				"against",
				"party_type",
				"party",
				"against_voucher_type",
				"against_voucher",
			],
			order_by="creation, name",
		)
		hasil = {}
		for r in rows:
			hasil.setdefault(r.voucher_no, []).append(r)
		for lines in hasil.values():
			lines.sort(key=lambda g: 0 if g.debit else 1)
		return hasil

	def kolom(self):
		uang = lambda label, field, options, width: {  # noqa: E731
			"label": label,
			"fieldname": field,
			"fieldtype": "Currency",
			"options": options,
			"width": width,
		}
		return [
			{"label": _("Posting Date"), "fieldname": "posting_date", "fieldtype": "Date", "width": 110},
			{"label": _("Account"), "fieldname": "account", "fieldtype": "Link", "options": "Account", "width": 300},
			uang(_("Debit ({0})").format(self.currency), "debit", "currency", 165),
			uang(_("Credit ({0})").format(self.currency), "credit", "currency", 165),
			uang(_("Debit Valas"), "debit_valas", "account_currency", 115),
			uang(_("Credit Valas"), "credit_valas", "account_currency", 115),
			{"label": _("Voucher Type"), "fieldname": "voucher_type", "fieldtype": "Data", "width": 120},
			{"label": _("Voucher Subtype"), "fieldname": "voucher_subtype", "fieldtype": "Data", "width": 175},
			{
				"label": _("Voucher No"),
				"fieldname": "voucher_no",
				"fieldtype": "Dynamic Link",
				"options": "voucher_type",
				"width": 215,
			},
			{"label": _("Against Account"), "fieldname": "against", "fieldtype": "Data", "width": 260},
			{"label": _("Party Type"), "fieldname": "party_type", "fieldtype": "Data", "width": 100},
			{
				"label": _("Party"),
				"fieldname": "party",
				"fieldtype": "Dynamic Link",
				"options": "party_type",
				"width": 200,
			},
			{
				"label": _("Against Voucher"),
				"fieldname": "against_voucher",
				"fieldtype": "Dynamic Link",
				"options": "against_voucher_type",
				"width": 215,
			},
			uang(_("Laba/(Rugi) Kurs"), "laba_kurs", "currency", 150),
			{
				"label": _("Pembayaran"),
				"fieldname": "pembayaran",
				"fieldtype": "Link",
				"options": "Payment Entry",
				"width": 215,
			},
			{"label": "", "fieldname": "against_voucher_type", "fieldtype": "Data", "hidden": 1},
			{"label": "", "fieldname": "account_currency", "fieldtype": "Data", "hidden": 1},
			{"label": "", "fieldname": "currency", "fieldtype": "Data", "hidden": 1},
		]
