"""Kaitan Purchase Deposit dengan dokumen lain (lihat doctype/purchase_deposit).

- Journal Entry yang dibuat dokumen deposit boleh dibatalkan Accounts seperti jurnal lain; dokumen depositnya ikut
  menyesuaikan (baris Settlements dihapus, atau data pembayaran dikosongkan). Jurnal pembayaran ditolak dibatalkan
  selama masih ada penyelesaian yang aktif.
- Dashboard Purchase Order dan Supplier menampilkan dokumen Purchase Deposit-nya.
"""

import frappe
from frappe import _


def _deposit_bayar(je):
	return frappe.db.get_value("Purchase Deposit", {"payment_journal_entry": je, "docstatus": 1}, "name")


def _deposit_selesai(je):
	return frappe.db.get_value(
		"Purchase Deposit Settlement", {"journal_entry": je, "parenttype": "Purchase Deposit"}, "parent"
	)


def je_before_cancel(doc, method=None):
	nama = _deposit_bayar(doc.name)
	if not nama:
		return
	aktif = [
		r.journal_entry
		for r in frappe.get_all("Purchase Deposit Settlement", filters={"parent": nama}, fields=["journal_entry"])
		if frappe.db.get_value("Journal Entry", r.journal_entry, "docstatus") == 1
	]
	if aktif:
		frappe.throw(
			_("{0} adalah jurnal pembayaran Purchase Deposit {1}. Batalkan dulu jurnal penyelesaiannya: {2}.").format(
				doc.name, nama, ", ".join(aktif)
			)
		)


def je_on_cancel(doc, method=None):
	nama = _deposit_bayar(doc.name)
	if nama:
		dep = frappe.get_doc("Purchase Deposit", nama)
		dep.update({"payment_journal_entry": None, "paid_from": None, "payment_date": None, "exchange_rate": 0})
		dep.simpan()
		return
	nama = _deposit_selesai(doc.name)
	if nama:
		dep = frappe.get_doc("Purchase Deposit", nama)
		dep.set("settlements", [d for d in dep.settlements if d.journal_entry != doc.name])
		dep.simpan()


def _tambah_dashboard(data):
	data.setdefault("transactions", []).append({"label": _("Deposit"), "items": ["Purchase Deposit"]})
	return data


def dashboard_purchase_order(data):
	return _tambah_dashboard(data)


def dashboard_supplier(data):
	return _tambah_dashboard(data)
