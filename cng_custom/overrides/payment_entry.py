from erpnext.accounts.doctype.payment_entry.payment_entry import PaymentEntry


class CNGPaymentEntry(PaymentEntry):
	def validate_transaction_reference(self):
		"""Cheque/Reference No dan Date tidak wajib, juga untuk akun bertipe Bank (ERPNext mewajibkan keduanya).

		Kalau nomor diisi tanpa tanggal, tanggal mengikuti Posting Date agar remarks dan laporan bank
		tidak menampilkan "dated None". Pasangan sisi form: Property Setter mandatory_depends_on dan
		public/js/payment_entry.js.
		"""
		if self.reference_no and not self.reference_date:
			self.reference_date = self.posting_date
