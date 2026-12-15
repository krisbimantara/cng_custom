"""Company Bank Account (cng_rekening_bank) di Sales Order, Delivery Note dan Sales Invoice.

Rekening perusahaan tempat customer membayar; inilah yang dicetak di Bank Detail print format Sales Order
Confirmation / Sales Contract / Invoice (templates/print_formats/dokumen_ekspor.html).

Default (bila field masih kosong):
	1. Company Bank Account di master Customer (default_bank_account), bila rekening itu milik company dokumen,
	   rekening perusahaan, tidak disabled dan mata uang akun GL-nya sama dengan mata uang dokumen (SO IDR untuk
	   customer yang defaultnya rekening USD tidak memakai rekening USD itu);
	2. selain itu rekening perusahaan yang mata uang akun GL-nya sama dengan mata uang dokumen (Is Default dulu);
	3. selain itu rekening perusahaan pertama (Is Default dulu).
Pengguna boleh menggantinya di SO; nilainya terbawa ke DN (tersembunyi, hanya pembawa) dan SI lewat mapping
(fieldname sama), dan di SI masih boleh diganti. Form mengisi default lewat public/js/rekening_bank.js;
before_validate menjadi cadangan untuk dokumen dari Data Import / API.
"""

import frappe
from frappe import _

FIELD = "cng_rekening_bank"


def _rekening_perusahaan(company):
	return frappe.get_all(
		"Bank Account",
		filters={"is_company_account": 1, "company": company, "disabled": 0},
		fields=["name", "account"],
		order_by="is_default desc, creation asc",
	)


def _mata_uang_rekening(rekening):
	akun = frappe.get_cached_value("Bank Account", rekening, "account")
	return frappe.get_cached_value("Account", akun, "account_currency") if akun else None


def rekening_valid(rekening, company):
	if not rekening or not company:
		return False
	r = frappe.get_cached_value(
		"Bank Account", rekening, ["company", "is_company_account", "disabled"], as_dict=True
	)
	return bool(r and r.company == company and r.is_company_account and not r.disabled)


def pilih_rekening(company, customer=None, currency=None):
	if not company:
		return None
	if customer:
		dari_customer = frappe.db.get_value("Customer", customer, "default_bank_account")
		if rekening_valid(dari_customer, company) and (
			not currency or _mata_uang_rekening(dari_customer) == currency
		):
			return dari_customer
	rekening = _rekening_perusahaan(company)
	if currency:
		for r in rekening:
			if r.account and frappe.get_cached_value("Account", r.account, "account_currency") == currency:
				return r.name
	return rekening[0].name if rekening else None


@frappe.whitelist()
def rekening_default(company, customer=None, currency=None, rekening_sekarang=None):
	"""Default untuk form. rekening_sekarang: dipertahankan bila masih valid dan mata uangnya sama dengan
	mata uang dokumen (dipakai saat mata uang dokumen berubah)."""
	if (
		rekening_sekarang
		and rekening_valid(rekening_sekarang, company)
		and (not currency or _mata_uang_rekening(rekening_sekarang) == currency)
	):
		return rekening_sekarang
	return pilih_rekening(company, customer, currency)


def before_validate(doc, method=None):
	if not doc.get(FIELD):
		doc.set(FIELD, pilih_rekening(doc.company, doc.get("customer"), doc.get("currency")))


def validate(doc, method=None):
	rekening = doc.get(FIELD)
	if rekening and not rekening_valid(rekening, doc.company):
		frappe.throw(
			_("Company Bank Account {0} bukan rekening perusahaan {1} yang aktif.").format(
				frappe.bold(rekening), frappe.bold(doc.company)
			)
		)


def before_update_after_submit(doc, method=None):
	validate(doc)
