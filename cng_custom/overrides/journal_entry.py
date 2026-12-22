from erpnext.accounts.doctype.journal_entry.journal_entry import JournalEntry
from frappe import _, msgprint

from cng_custom.kasbon import periksa_potongan


class CNGJournalEntry(JournalEntry):
	"""Reference Number dan Reference Date tidak wajib, juga untuk Bank Entry (ERPNext mewajibkan keduanya).

	Sama dengan Payment Entry (overrides/payment_entry.py): nomor tanpa tanggal memakai Posting Date agar remarks
	tidak menampilkan "dated None"; tanggal tanpa nomor tetap ditolak seperti aturan ERPNext. Pasangan sisi form:
	Property Setter mandatory_depends_on dikosongkan.

	Potongan kasbon karyawan tidak boleh melebihi sisa kasbonnya (lihat cng_custom/kasbon.py).
	"""

	def validate(self):
		# Diisi sebelum validate ERPNext: create_remarks() berjalan lebih dulu dari validate_cheque_info() dan
		# menolak nomor referensi tanpa tanggal.
		if self.cheque_no and not self.cheque_date:
			self.cheque_date = self.posting_date
		super().validate()
		periksa_potongan(self)

	def validate_cheque_info(self):
		if self.cheque_date and not self.cheque_no:
			msgprint(_("Reference No is mandatory if you entered Reference Date"), raise_exception=1)
