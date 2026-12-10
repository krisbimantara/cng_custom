"""Default Required By (Purchase Order) dan Delivery Date (Sales Order): tanggal transaksi + 7 hari.

ERPNext mewajibkan kedua tanggal ini (validate_schedule_date / validate_delivery_date). Form sudah mengisinya lewat
public/js/tanggal_default.js; hook ini menjadi cadangan untuk dokumen yang dibuat lewat Data Import, API atau
mapping yang tidak membuka form. Tanggal hanya diisi bila header dan semua baris item masih kosong, jadi tanggal
yang terbawa dari Material Request / Quotation atau diketik pengguna tidak ditimpa.
"""

from frappe.utils import add_days

HARI_DEFAULT = 7

FIELD_TANGGAL = {
	"Purchase Order": "schedule_date",
	"Sales Order": "delivery_date",
}


def before_validate(doc, method=None):
	field = FIELD_TANGGAL.get(doc.doctype)
	if not field or not doc.transaction_date:
		return
	if doc.doctype == "Sales Order" and doc.get("skip_delivery_note"):
		return
	if doc.get(field) or any(d.get(field) for d in doc.get("items")):
		return
	# Baris item diisi oleh validasi ERPNext (header disalin ke baris yang kosong).
	doc.set(field, add_days(doc.transaction_date, HARI_DEFAULT))
