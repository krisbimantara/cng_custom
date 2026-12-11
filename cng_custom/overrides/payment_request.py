import frappe
from erpnext.accounts.doctype.payment_request.payment_request import PaymentRequest
from frappe import _


class CNGPaymentRequest(PaymentRequest):
	"""Payment Request CNG tidak pernah mengirim email (keputusan 11 Des 2026).

	CNG memakai Payment Request sebagai pengajuan DP internal (pembelian: Purchase ke Accounts; penjualan: Sales ke
	Accounts), bukan tagihan online. ERPNext mengirim email ke kontak customer saat Payment Request Inward di-Submit
	(Mute Email bawaannya 0 dan field-nya tersembunyi), berisi PDF Sales Order dan tautan bayar yang tidak berfungsi
	tanpa payment gateway. Di sini Mute Email selalu dicentang dan pengiriman email dimatikan dari semua jalur.
	Pasangan sisi form: public/js/payment_request.js (tombol Resend Payment Email disembunyikan).
	"""

	def validate(self):
		super().validate()
		self.mute_email = 1

	def before_submit(self):
		self.mute_email = 1
		super().before_submit()

	def send_email(self):
		pass

	def make_communication_entry(self):
		pass

	@frappe.whitelist(methods=["POST"])
	def resend_payment_email(self):
		frappe.throw(_("Email Payment Request tidak dipakai di CNG."))
