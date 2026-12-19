# Copyright (c) 2026, PT Cakra Niaga Gunatama and contributors
# For license information, please see license.txt
"""Purchase Deposit: uang jaminan kontainer yang CNG bayarkan ke supplier (19 Des 2026; awalnya "Jaminan Kontainer").

Alur:
  Purchase User membuat pengajuan dari Purchase Order (PO sudah disetujui, belum Completed / Closed; satu PO boleh
  beberapa pengajuan), satu nilai total, lalu Request for Approval. Purchase Manager Approve (= Submit, workflow
  "Approval Purchase Deposit", lihat setup/approval.py). Accounts lalu menjalankan:

    Pay Deposit         Bank Entry   Dr Deposit Account (party Supplier)            Cr Bank
    Receive Refund      Bank Entry   Dr Bank                                        Cr Deposit Account
    Deduct from PI      Journal Ent. Dr Hutang Usaha (Reference Purchase Invoice)   Cr Deposit Account
    Forfeit             Journal Ent. Dr Beban Klaim Kontainer                        Cr Deposit Account

  Deposit Account = Uang Jaminan Kontainer (grup 110513) dengan mata uang = Supplier Account Currency (ERPNext
  mewajibkan GL ber-party seorang supplier satu mata uang). Amount dalam Transaction Currency (mata uang PO); bila
  akun deposit dalam Rupiah, nilainya dikonversi dengan Exchange Rate saat bayar. Deposit Account selalu dikredit
  dengan Exchange Rate saat bayar, jadi saldo Rupiah-nya habis bersama saldo valasnya; beda dengan kurs bank / kurs
  Purchase Invoice masuk baris Laba/Rugi Selisih Kurs (akun selisih kurs Company). Bisa bertahap sampai Outstanding 0.

Membatalkan: jurnal dibatalkan dari Journal Entry-nya (Accounts) dan dokumen ini menyesuaikan diri
(overrides/purchase_deposit.py); jurnal pembayaran baru bisa dibatalkan setelah semua penyelesaian dibatalkan.
Dokumen deposit hanya bisa di-Cancel bila belum dibayar.
"""

import frappe
from erpnext.accounts.party import get_party_account_currency
from erpnext.accounts.utils import get_account_currency
from erpnext.setup.utils import get_exchange_rate
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, fmt_money, getdate, nowdate

GRUP_AKUN = "110513"  # Uang Jaminan Kontainer (grup), anak per mata uang
AKUN_BEBAN = "600042"  # Beban Klaim Kontainer
ROLE_ACCOUNTS = ("Accounts User", "Accounts Manager", "System Manager")
STATUS_PO_DITOLAK = ("Completed", "Closed", "Cancelled")


def akun_deposit(company, currency):
	return frappe.db.get_value(
		"Account",
		{
			"company": company,
			"parent_account": ["like", f"{GRUP_AKUN} %"],
			"account_currency": currency,
			"is_group": 0,
			"disabled": 0,
		},
		"name",
	)


class PurchaseDeposit(Document):
	# ------------------------------------------------------------------ validasi
	def validate(self):
		self.ambil_dari_po()
		if flt(self.grand_total) <= 0:
			frappe.throw(_("Amount harus lebih dari 0."))
		cur_co = self.company_currency()
		if self.supplier_account_currency not in (self.currency, cur_co):
			frappe.throw(
				_("Supplier Account Currency {0} harus sama dengan Transaction Currency {1} atau {2}.").format(
					self.supplier_account_currency, self.currency, cur_co
				)
			)
		self.deposit_account = akun_deposit(self.company, self.supplier_account_currency)
		if not self.deposit_account:
			frappe.throw(
				_("Akun Uang Jaminan Kontainer {0} belum ada di bawah grup {1}. Minta Accounts membuatnya dulu.").format(
					self.supplier_account_currency, GRUP_AKUN
				)
			)
		if self.docstatus == 0:
			if self.currency == cur_co:
				self.exchange_rate = 1
			elif not flt(self.exchange_rate):
				self.exchange_rate = self._kurs(self.transaction_date)
		self.hitung()

	def company_currency(self):
		return frappe.get_cached_value("Company", self.company, "default_currency")

	def ambil_dari_po(self):
		po = frappe.db.get_value(
			"Purchase Order",
			self.purchase_order,
			["docstatus", "status", "supplier", "company", "currency"],
			as_dict=True,
		)
		if not po:
			frappe.throw(_("Purchase Order {0} tidak ditemukan.").format(self.purchase_order))
		if po.docstatus != 1:
			frappe.throw(_("Purchase Order {0} belum disetujui (Approved).").format(self.purchase_order))
		if po.status in STATUS_PO_DITOLAK:
			frappe.throw(
				_("Purchase Order {0} sudah {1}: tidak bisa mengajukan deposit lagi.").format(
					self.purchase_order, _(po.status)
				)
			)
		self.supplier, self.company, self.currency = po.supplier, po.company, po.currency
		self.supplier_account_currency = get_party_account_currency("Supplier", po.supplier, po.company)

	def before_submit(self):
		# PO bisa saja menjadi Completed saat pengajuan menunggu persetujuan.
		self.ambil_dari_po()

	def on_submit(self):
		self.hitung()
		self.db_set("status", self.status)

	def before_cancel(self):
		if self.payment_journal_entry and frappe.db.get_value("Journal Entry", self.payment_journal_entry, "docstatus") == 1:
			frappe.throw(
				_("Deposit sudah dibayar ({0}). Batalkan dulu jurnal penyelesaian dan jurnal pembayarannya.").format(
					self.payment_journal_entry
				)
			)

	def on_cancel(self):
		self.db_set("status", "Cancelled")

	# ------------------------------------------------------------------ ringkasan
	def hitung(self):
		total = {"Refund": 0.0, "Invoice Deduction": 0.0, "Forfeit": 0.0}
		for d in self.settlements:
			d.currency = self.currency
			total[d.settlement_type] = total.get(d.settlement_type, 0) + flt(d.amount)
		presisi = self.precision("grand_total")
		self.refunded_amount = flt(total["Refund"], presisi)
		self.deducted_amount = flt(total["Invoice Deduction"], presisi)
		self.forfeited_amount = flt(total["Forfeit"], presisi)
		self.outstanding_amount = flt(
			flt(self.grand_total) - self.refunded_amount - self.deducted_amount - self.forfeited_amount, presisi
		)
		if self.docstatus == 0:
			self.status = "Draft"
		elif self.docstatus == 2:
			self.status = "Cancelled"
		elif not self.payment_journal_entry:
			self.status = "Unpaid"
		elif self.outstanding_amount <= 0:
			self.status = "Settled"
		elif self.outstanding_amount < flt(self.grand_total):
			self.status = "Partly Settled"
		else:
			self.status = "Paid"

	def simpan(self):
		self.hitung()
		self.flags.ignore_permissions = True
		self.flags.ignore_validate_update_after_submit = True
		self.save()

	# ------------------------------------------------------------------ aksi Accounts
	def _cek_aksi(self, perlu_dibayar=True):
		if not set(ROLE_ACCOUNTS) & set(frappe.get_roles()):
			frappe.throw(_("Hanya Accounts yang bisa memproses pembayaran deposit."), frappe.PermissionError)
		if self.docstatus != 1:
			frappe.throw(_("Deposit harus disetujui (Approved) dulu."))
		if perlu_dibayar and not self.payment_journal_entry:
			frappe.throw(_("Deposit belum dibayar."))
		if not perlu_dibayar and self.payment_journal_entry:
			frappe.throw(_("Deposit sudah dibayar lewat {0}.").format(self.payment_journal_entry))

	def _uang(self, nilai, currency=None):
		return fmt_money(nilai, currency=currency or self.currency)

	def _cek_nilai(self, nilai):
		nilai = flt(nilai, self.precision("grand_total"))
		if nilai <= 0:
			frappe.throw(_("Amount harus lebih dari 0."))
		if nilai > flt(self.outstanding_amount):
			frappe.throw(
				_("Amount {0} melebihi Outstanding Amount {1}.").format(self._uang(nilai), self._uang(self.outstanding_amount))
			)
		return nilai

	def _kurs_atau_nominal(self, nilai, akun, exchange_rate, paid_amount, tanggal):
		"""Kurs untuk transaksi bank: dari Paid Amount (IDR) bila rekening Rupiah dan nominalnya diisi, lalu dari
		exchange_rate, terakhir kurs BI tanggal tersebut."""
		cur_co = self.company_currency()
		if self.currency == cur_co:
			return 1.0
		if flt(paid_amount) and get_account_currency(akun) == cur_co:
			return flt(flt(paid_amount) / flt(nilai), 9)
		return flt(exchange_rate) or self._kurs(tanggal)

	def _kurs(self, tanggal):
		cur_co = self.company_currency()
		if self.currency == cur_co:
			return 1.0
		kurs = flt(get_exchange_rate(self.currency, cur_co, tanggal))
		if not kurs:
			frappe.throw(_("Kurs {0} tanggal {1} belum ada di Currency Exchange.").format(self.currency, tanggal))
		return kurs

	def _dalam_akun(self, akun, nilai, kurs):
		"""(jumlah dalam mata uang akun, exchange rate baris) untuk nilai dalam Transaction Currency."""
		cur_akun = get_account_currency(akun)
		cur_co = self.company_currency()
		if cur_akun == self.currency:
			return nilai, (1 if cur_akun == cur_co else kurs)
		if cur_akun == cur_co:
			return flt(nilai * kurs, 2), 1
		frappe.throw(_("Mata uang akun {0} harus {1} atau {2}.").format(akun, self.currency, cur_co))

	def _baris(self, akun, rate, debit=0, credit=0, **kw):
		return {
			"account": akun,
			"account_currency": get_account_currency(akun),
			"exchange_rate": rate,
			"debit_in_account_currency": debit,
			"credit_in_account_currency": credit,
			"cost_center": frappe.get_cached_value("Company", self.company, "cost_center"),
			**kw,
		}

	def _baris_bank(self, akun, nilai, kurs, sisi):
		if frappe.get_cached_value("Account", akun, "account_type") not in ("Bank", "Cash"):
			frappe.throw(_("{0} bukan akun Bank / Kas.").format(akun))
		jumlah, rate = self._dalam_akun(akun, nilai, kurs)
		return self._baris(akun, rate, **{sisi: jumlah})

	def _baris_deposit(self, nilai, sisi):
		jumlah, rate = self._dalam_akun(self.deposit_account, nilai, flt(self.exchange_rate) or 1)
		if sisi == "credit" and nilai >= flt(self.outstanding_amount):
			# Penyelesaian terakhir: kredit sisa Rupiah persis, supaya pembulatan kurs tidak meninggalkan sen.
			sisa_idr = self._sisa_idr_deposit()
			if get_account_currency(self.deposit_account) == self.company_currency():
				jumlah = sisa_idr
			elif sisa_idr and jumlah:
				rate = flt(sisa_idr / jumlah, 9)
		return self._baris(self.deposit_account, rate, party_type="Supplier", party=self.supplier, **{sisi: jumlah})

	def _sisa_idr_deposit(self):
		jurnal = [self.payment_journal_entry] + [d.journal_entry for d in self.settlements if d.journal_entry]
		return flt(
			frappe.db.sql(
				"""select coalesce(sum(debit - credit), 0) from `tabGL Entry`
				where account=%s and party_type='Supplier' and party=%s and voucher_type='Journal Entry'
				and voucher_no in %s and is_cancelled=0""",
				(self.deposit_account, self.supplier, tuple(jurnal)),
			)[0][0],
			2,
		)

	def _jurnal(self, voucher_type, tanggal, rows, judul, reference_no=None):
		je = frappe.new_doc("Journal Entry")
		je.update(
			{
				"voucher_type": voucher_type,
				"company": self.company,
				"posting_date": tanggal,
				"multi_currency": 1,
				"cheque_no": reference_no if voucher_type == "Bank Entry" else None,
				"cheque_date": tanggal if voucher_type == "Bank Entry" and reference_no else None,
				"user_remark": f"{judul} {self.name} - PO {self.purchase_order} - {self.supplier}",
			}
		)
		for r in rows:
			je.append("accounts", r)
		# Selisih Rupiah antar baris (kurs bayar vs kurs bank / kurs Purchase Invoice) ke akun selisih kurs.
		je.set_exchange_rate()
		je.set_amounts_in_company_currency()
		selisih = flt(sum(flt(d.credit) - flt(d.debit) for d in je.accounts), 2)
		if selisih:
			akun = frappe.get_cached_value("Company", self.company, "exchange_gain_loss_account")
			if not akun:
				frappe.throw(_("Exchange Gain / Loss Account di Company {0} belum diisi.").format(self.company))
			je.append("accounts", self._baris(akun, 1, debit=max(selisih, 0), credit=max(-selisih, 0)))
		je.insert()
		je.submit()
		return je

	@frappe.whitelist()
	def pay(self, paid_from, payment_date=None, exchange_rate=None, reference_no=None, paid_amount=None):
		self._cek_aksi(perlu_dibayar=False)
		tanggal = getdate(payment_date or nowdate())
		nilai = flt(self.grand_total)
		self.exchange_rate = self._kurs_atau_nominal(nilai, paid_from, exchange_rate, paid_amount, tanggal)
		je = self._jurnal(
			"Bank Entry",
			tanggal,
			[self._baris_deposit(nilai, "debit"), self._baris_bank(paid_from, nilai, self.exchange_rate, "credit")],
			_("Pembayaran deposit pembelian"),
			reference_no,
		)
		self.update({"paid_from": paid_from, "payment_date": tanggal, "payment_journal_entry": je.name})
		self.simpan()
		return je.name

	@frappe.whitelist()
	def receive_refund(
		self, amount, paid_to, posting_date=None, exchange_rate=None, reference_no=None, remarks=None, paid_amount=None
	):
		self._cek_aksi()
		nilai = self._cek_nilai(amount)
		tanggal = getdate(posting_date or nowdate())
		kurs = self._kurs_atau_nominal(nilai, paid_to, exchange_rate, paid_amount, tanggal)
		je = self._jurnal(
			"Bank Entry",
			tanggal,
			[self._baris_bank(paid_to, nilai, kurs, "debit"), self._baris_deposit(nilai, "credit")],
			_("Pengembalian deposit pembelian"),
			reference_no,
		)
		return self._catat("Refund", tanggal, nilai, je.name, bank_account=paid_to, remarks=remarks)

	@frappe.whitelist()
	def deduct_from_invoice(self, purchase_invoice, amount, posting_date=None, remarks=None):
		self._cek_aksi()
		nilai = self._cek_nilai(amount)
		tanggal = getdate(posting_date or nowdate())
		pi = frappe.db.get_value(
			"Purchase Invoice",
			purchase_invoice,
			["docstatus", "supplier", "company", "credit_to", "outstanding_amount", "conversion_rate", "is_return"],
			as_dict=True,
		)
		if not pi or pi.docstatus != 1 or pi.is_return:
			frappe.throw(_("Purchase Invoice {0} harus sudah disetujui dan bukan retur.").format(purchase_invoice))
		if pi.supplier != self.supplier or pi.company != self.company:
			frappe.throw(_("Purchase Invoice {0} bukan milik supplier {1}.").format(purchase_invoice, self.supplier))
		cur_hutang = get_account_currency(pi.credit_to)
		if cur_hutang == self.currency:
			jumlah, rate = nilai, (1 if cur_hutang == self.company_currency() else flt(pi.conversion_rate))
		else:
			jumlah, rate = self._dalam_akun(pi.credit_to, nilai, self._kurs(tanggal))
		if jumlah > flt(pi.outstanding_amount):
			frappe.throw(
				_("Amount melebihi sisa tagihan Purchase Invoice {0} ({1}).").format(
					purchase_invoice, self._uang(pi.outstanding_amount, cur_hutang)
				)
			)
		je = self._jurnal(
			"Journal Entry",
			tanggal,
			[
				self._baris(
					pi.credit_to,
					rate,
					debit=jumlah,
					party_type="Supplier",
					party=self.supplier,
					reference_type="Purchase Invoice",
					reference_name=purchase_invoice,
				),
				self._baris_deposit(nilai, "credit"),
			],
			_("Deposit pembelian dipotong ke {0}").format(purchase_invoice),
		)
		return self._catat("Invoice Deduction", tanggal, nilai, je.name, purchase_invoice=purchase_invoice, remarks=remarks)

	@frappe.whitelist()
	def forfeit(self, amount, posting_date=None, remarks=None):
		self._cek_aksi()
		nilai = self._cek_nilai(amount)
		if not remarks:
			frappe.throw(_("Isi alasan deposit hangus."))
		tanggal = getdate(posting_date or nowdate())
		beban = frappe.db.get_value("Account", {"company": self.company, "account_number": AKUN_BEBAN}, "name")
		if not beban:
			frappe.throw(_("Akun {0} Beban Klaim Kontainer belum ada.").format(AKUN_BEBAN))
		kurs = flt(self.exchange_rate) or 1
		je = self._jurnal(
			"Journal Entry",
			tanggal,
			[self._baris(beban, 1, debit=flt(nilai * kurs, 2)), self._baris_deposit(nilai, "credit")],
			_("Deposit pembelian hangus"),
		)
		return self._catat("Forfeit", tanggal, nilai, je.name, remarks=remarks)

	def _catat(self, jenis, tanggal, nilai, jurnal, **kw):
		self.append(
			"settlements",
			{
				"posting_date": tanggal,
				"settlement_type": jenis,
				"amount": nilai,
				"journal_entry": jurnal,
				"currency": self.currency,
				**kw,
			},
		)
		self.simpan()
		return jurnal


@frappe.whitelist()
def deposit_terbuka(supplier, company=None):
	"""Purchase Deposit supplier yang sudah dibayar dan masih bersisa (info di Purchase Invoice)."""
	filters = {"supplier": supplier, "docstatus": 1, "status": ["in", ["Paid", "Partly Settled"]]}
	if company:
		filters["company"] = company
	return frappe.get_all(
		"Purchase Deposit",
		filters=filters,
		fields=["name", "purchase_order", "currency", "outstanding_amount"],
		order_by="transaction_date",
	)
