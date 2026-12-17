import frappe
from erpnext.accounts.doctype.payment_entry.payment_entry import PaymentEntry
from frappe import _
from frappe.utils import flt


class CNGPaymentEntry(PaymentEntry):
	def validate_transaction_reference(self):
		"""Cheque/Reference No dan Date tidak wajib, juga untuk akun bertipe Bank (ERPNext mewajibkan keduanya).

		Kalau nomor diisi tanpa tanggal, tanggal mengikuti Posting Date agar remarks dan laporan bank
		tidak menampilkan "dated None". Pasangan sisi form: Property Setter mandatory_depends_on dan
		public/js/payment_entry.js.
		"""
		if self.reference_no and not self.reference_date:
			self.reference_date = self.posting_date

	def add_bank_gl_entries(self, gl_entries):
		"""Pecah jurnal bank per baris Deductions yang dicentang "Baris Bank Terpisah".

		ERPNext membuat satu baris bank sebesar Paid/Received Amount, sedangkan di rekening koran biaya bank
		sering muncul sebagai baris sendiri. Untuk setiap baris potongan bernilai positif yang dicentang:
		- Pay / Internal Transfer: kredit bank utama dikurangi biaya, biaya dikredit di baris bank sendiri.
		- Receive: debit bank utama ditambah biaya (nilai bruto yang masuk), biaya dikredit di baris sendiri.
		Total per akun tidak berubah, hanya jumlah barisnya. Accounts Settings "Merge Similar Account Heads"
		harus mati agar kedua baris tidak digabung lagi.
		"""
		awal = len(gl_entries)
		super().add_bank_gl_entries(gl_entries)

		baris = [d for d in self.get("deductions") if d.get("cng_baris_bank_terpisah") and flt(d.amount) > 0]
		if not baris:
			return

		terima = self.payment_type == "Receive"
		akun = self.paid_to if terima else self.paid_from
		kurs = flt(self.target_exchange_rate if terima else self.source_exchange_rate) or 1
		utama = next((g for g in gl_entries[awal:] if g.account == akun), None)
		if not utama:
			return

		sisi = "debit" if terima else "credit"
		arah = 1 if terima else -1
		presisi = self.precision("paid_amount")

		for d in baris:
			nilai = flt(d.amount, d.precision("amount"))
			nilai_akun = flt(nilai / kurs, presisi)
			nilai_trx = (
				nilai_akun
				if utama.account_currency == self.transaction_currency
				else flt(nilai / (flt(self.transaction_exchange_rate) or 1), presisi)
			)

			utama[sisi] = flt(utama[sisi] + arah * nilai, presisi)
			utama[f"{sisi}_in_account_currency"] = flt(utama[f"{sisi}_in_account_currency"] + arah * nilai_akun, presisi)
			utama[f"{sisi}_in_transaction_currency"] = flt(
				utama[f"{sisi}_in_transaction_currency"] + arah * nilai_trx, presisi
			)

			gle = self.get_gl_dict(
				{
					"account": akun,
					"account_currency": utama.account_currency,
					"against": d.account,
					"credit_in_account_currency": nilai_akun,
					"credit_in_transaction_currency": nilai_trx,
					"credit": nilai,
					"cost_center": self.cost_center,
				},
				item=self,
			)
			awalan = d.description or _("Biaya bank {0}").format(d.account)
			gle.remarks = f"{awalan} - {self.remarks}" if self.remarks else awalan
			gl_entries.append(gle)

		if flt(utama[sisi]) <= 0:
			frappe.throw(
				_("Potongan bertanda Baris Bank Terpisah tidak boleh sebesar atau melebihi nilai bank {0}.").format(
					akun
				)
			)
