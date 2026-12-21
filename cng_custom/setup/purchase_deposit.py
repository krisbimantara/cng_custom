"""Akun Purchase Deposit (uang jaminan kontainer ke supplier) dan uji alur dokumennya (16-19 Des 2026).

Kasus: saat pembelian CNG kadang menyetor uang jaminan kontainer ke supplier. Kontainer bermasalah -> deposit
hangus (beban). Kontainer aman -> deposit kembali, ditransfer balik oleh supplier atau dipotongkan ke Purchase
Invoice supplier tersebut (CNG cukup membayar invoice dikurangi deposit). Dicatat lewat doctype Purchase Deposit.

Akun dibuat di bawah 1105 Aset Lancar Lainnya, Account Type kosong supaya baris Journal Entry boleh ber-party
Supplier tanpa masuk laporan Accounts Payable. Satu akun per mata uang karena ERPNext mewajibkan semua GL
ber-party seorang supplier memakai mata uang yang sama dengan akun hutangnya. Jangan lewat Payment Entry/Payment
Request: dengan "Book Advance Payments in Separate Party Account" pembayaran ke supplier dialihkan ke Uang Muka
Pembelian.

	bench --site cng.localhost execute cng_custom.setup.purchase_deposit.run                     # dry-run
	bench --site cng.localhost execute cng_custom.setup.purchase_deposit.run --kwargs "{'apply': 1}"
	bench --site cng.localhost execute cng_custom.setup.purchase_deposit.uji   # alur dokumen, di-rollback
"""

import frappe
from frappe.model.workflow import apply_workflow
from frappe.utils import add_days, flt, today

GRUP = ("110513", "Uang Jaminan Kontainer", "1105")
AKUN_JAMINAN = [  # (nomor, mata uang)
	("11051301", "IDR"),
	("11051302", "USD"),
	("11051303", "CNY"),
	("11051304", "EUR"),
]
AKUN_BEBAN = ("600042", "Beban Klaim Kontainer", "6000")


def _company():
	return frappe.db.get_single_value("Global Defaults", "default_company") or next(
		iter(frappe.get_all("Company", pluck="name", order_by="creation")), None
	)


def _parent(company, nomor):
	return frappe.db.get_value("Account", {"company": company, "account_number": nomor, "is_group": 1}, "name")


def _rencana(company):
	rencana = [
		dict(account_number=GRUP[0], account_name=GRUP[1], parent=GRUP[2], is_group=1, root_type="Asset", currency=None)
	]
	for nomor, cur in AKUN_JAMINAN:
		rencana.append(
			dict(
				account_number=nomor,
				account_name=f"Uang Jaminan Kontainer {cur}",
				parent=GRUP[0],
				is_group=0,
				root_type="Asset",
				currency=cur,
			)
		)
	rencana.append(
		dict(
			account_number=AKUN_BEBAN[0],
			account_name=AKUN_BEBAN[1],
			parent=AKUN_BEBAN[2],
			is_group=0,
			root_type="Expense",
			currency="IDR",
		)
	)
	return rencana


def run(apply=0):
	"""Aman dipanggil dari patch di site mana pun: tanpa Company, atau tanpa akun induk (1105 / 6000), akun yang
	bersangkutan dilewati dengan pesan, tidak error. Setelah Company dan COA ada, jalankan lagi perintah di atas."""
	company = _company()
	if not company:
		print("Purchase Deposit: belum ada Company, akun Uang Jaminan Kontainer / Beban Klaim Kontainer dilewati.")
		return
	hasil = []
	akan_dibuat = set()  # nomor akun grup yang dibuat di dry-run, supaya anak-anaknya tidak dianggap tanpa induk
	for r in _rencana(company):
		ada = frappe.db.get_value("Account", {"company": company, "account_number": r["account_number"]}, "name")
		if ada:
			hasil.append(f"ada     {ada}")
			continue
		induk = _parent(company, r["parent"])
		if not induk and r["parent"] not in akan_dibuat:
			hasil.append(f"lewati  {r['account_number']} - {r['account_name']}: akun induk {r['parent']} tidak ada")
			continue
		if not int(apply):
			hasil.append(f"dibuat  {r['account_number']} - {r['account_name']}")
			if r["is_group"]:
				akan_dibuat.add(r["account_number"])
			continue
		acc = frappe.get_doc(
			{
				"doctype": "Account",
				"company": company,
				"account_number": r["account_number"],
				"account_name": r["account_name"],
				"parent_account": induk,
				"is_group": r["is_group"],
				"root_type": r["root_type"],
				"account_currency": r["currency"],
			}
		).insert()
		hasil.append(f"dibuat  {acc.name}")
	if int(apply):
		frappe.db.commit()
	print(("APPLY" if int(apply) else "DRY-RUN") + f" ({company})\n" + "\n".join(hasil))


# Accounts juga membuat Purchase Deposit (21 Des 2026), jadi perlu membaca Purchase Order (memilih PO di form,
# membuka PO dari link). Standar ERPNext tidak memberi Accounts hak apa pun atas Purchase Order. Baca saja.
HAK_PO = ("select", "read", "report", "print")
ROLE_ACCOUNTS = ("Accounts User", "Accounts Manager")


def pasang_hak_po():
	"""Idempoten. Custom DocPerm pertama menyalin hak standar Purchase Order dulu, jadi role lain tidak berubah."""
	from frappe.permissions import add_permission, setup_custom_perms, update_permission_property

	setup_custom_perms("Purchase Order")
	for role in ROLE_ACCOUNTS:
		if not frappe.db.exists("Custom DocPerm", {"parent": "Purchase Order", "role": role, "permlevel": 0}):
			add_permission("Purchase Order", role, 0)
		for hak in HAK_PO:
			update_permission_property("Purchase Order", role, 0, hak, 1, validate=False)
	frappe.clear_cache(doctype="Purchase Order")


BANK = "1101072 - MAYBANK USD - CNG"
BANK_IDR = "1101031 - OCBC NISP CAKRA IDR - CNG"
JAM = "11051302 - Uang Jaminan Kontainer USD - CNG"


def _user(email, roles):
	u = frappe.get_doc(dict(doctype="User", email=email, first_name=email.split("@")[0], send_welcome_email=0,
		user_type="System User", roles=[{"role": r} for r in roles]))
	u.insert(ignore_permissions=True)
	return email


def _harap_gagal(judul, fn):
	try:
		fn()
		print(f"  !! {judul}: TIDAK ditolak")
	except Exception as e:
		print(f"  ok {judul}: ditolak -> {str(e)[:140]}")


def _saldo(supp):
	return frappe.db.sql("""select coalesce(sum(debit_in_account_currency-credit_in_account_currency),0), coalesce(sum(debit-credit),0)
		from `tabGL Entry` where account=%s and party=%s and is_cancelled=0""", (JAM, supp))[0]


def uji(purchase_invoice="PI.2026.06.00028", po_sumber="PUR-ORD-06-2026-0001"):
	"""Alur lengkap dokumen Purchase Deposit dengan user uji sementara, lalu rollback semuanya."""
	try:
		frappe.set_user("Administrator")
		pu = _user("uji.pu@cng.local", ["Purchase User"])
		pm = _user("uji.pm@cng.local", ["Purchase Manager"])
		ac = _user("uji.ac@cng.local", ["Accounts User"])
		po = frappe.copy_doc(frappe.get_doc("Purchase Order", po_sumber))
		po.transaction_date = today(); po.schedule_date = add_days(today(), 7)
		for d in po.items:
			d.schedule_date = add_days(today(), 7)
		po.workflow_state = "Draft"
		po.insert()
		apply_workflow(po, "Request for Approval")
		po = frappe.get_doc("Purchase Order", po.name)
		apply_workflow(po, "Approve")
		po = frappe.get_doc("Purchase Order", po.name)
		po.db_set("status", "To Receive and Bill")
		print("PO uji", po.name, po.supplier, po.currency, po.status)
		pi = purchase_invoice
		saldo_awal = _saldo(po.supplier)

		# Pengajuan oleh Purchase User
		frappe.set_user(pu)
		j = frappe.get_doc(dict(doctype="Purchase Deposit", purchase_order=po.name, grand_total=1500))
		j.insert()
		print("1. Draft", j.name, j.status, j.supplier, j.currency, j.supplier_account_currency, j.deposit_account, "rate draft", j.exchange_rate)
		frappe.get_doc("Purchase Deposit", j.name).submit()  # Submit biasa, tanpa approval
		print("2-3. Submit oleh Purchase User:", frappe.db.get_value("Purchase Deposit", j.name, ["status", "docstatus"]))
		_harap_gagal("Purchase User bayar", lambda: frappe.get_doc("Purchase Deposit", j.name).pay(BANK))
		frappe.set_user(pm)
		_harap_gagal("Purchase Manager bayar", lambda: frappe.get_doc("Purchase Deposit", j.name).pay(BANK))

		frappe.set_user(ac)
		d = frappe.get_doc("Purchase Deposit", j.name)
		je = d.pay(BANK_IDR, paid_amount=27_700_000)  # bank Rupiah, nominal Rp yang keluar
		d.reload(); print("4. Pay dari bank IDR Rp 27.700.000:", je, d.status, "outstanding", d.outstanding_amount, "rate", d.exchange_rate)
		print("   ", frappe.get_all("Journal Entry Account", filters={"parent": je}, fields=["account", "debit_in_account_currency", "credit_in_account_currency", "debit", "credit"]))
		d.receive_refund(500, BANK, exchange_rate=18500)
		d.reload(); print("5. Refund 500 @18500:", d.status, "outstanding", d.outstanding_amount)
		pi_awal = frappe.db.get_value("Purchase Invoice", pi, "outstanding_amount")
		d.deduct_from_invoice(pi, 500)
		d.reload(); print("6. Deduct PI:", d.status, "outstanding", d.outstanding_amount, "| PI", pi_awal, "->", frappe.db.get_value("Purchase Invoice", pi, "outstanding_amount"))
		_harap_gagal("Hangus melebihi sisa", lambda: frappe.get_doc("Purchase Deposit", j.name).forfeit(600, remarks="x"))
		d.forfeit(300, remarks="Kontainer 3 penyok")
		d.receive_refund(200, BANK_IDR, exchange_rate=18448)
		d.reload(); print("7. Forfeit 300 + refund 200 ke bank IDR:", d.status, "outstanding", d.outstanding_amount,
			"| refunded", d.refunded_amount, "deducted", d.deducted_amount, "forfeited", d.forfeited_amount)
		s = _saldo(po.supplier)
		print("   Saldo akun jaminan supplier (USD, Rp) perubahan:", flt(s[0]-saldo_awal[0], 2), flt(s[1]-saldo_awal[1], 2))
		for r in d.settlements:
			print("   ", r.settlement_type, r.amount, r.purchase_invoice or r.bank_account or "", r.journal_entry)

		# Pembatalan dari Journal Entry
		_harap_gagal("Cancel jurnal pembayaran saat ada penyelesaian", lambda: frappe.get_doc("Journal Entry", d.payment_journal_entry).cancel())
		hangus_je = [r.journal_entry for r in d.settlements if r.settlement_type == "Forfeit"][0]
		frappe.get_doc("Journal Entry", hangus_je).cancel()
		d.reload(); print("8. Cancel jurnal forfeit ->", d.status, "outstanding", d.outstanding_amount, "baris", len(d.settlements))

		frappe.set_user(pu)
		_harap_gagal("Cancel deposit yang sudah dibayar", lambda: frappe.get_doc("Purchase Deposit", j.name).cancel())

		# PO Completed ditolak
		frappe.set_user("Administrator")
		frappe.db.set_value("Purchase Order", po.name, "status", "Completed")
		frappe.set_user(pu)
		_harap_gagal("Pengajuan dari PO Completed", lambda: frappe.get_doc(dict(doctype="Purchase Deposit", purchase_order=po.name, grand_total=100)).insert())
		frappe.set_user("Administrator")
		frappe.db.set_value("Purchase Order", po.name, "status", "To Receive and Bill")
		frappe.set_user(pu)
		j2 = frappe.get_doc(dict(doctype="Purchase Deposit", purchase_order=po.name, grand_total=250)).insert()
		print("9. Pengajuan kedua dari PO yang sama:", j2.name, j2.status)
		j2.submit(); j2.cancel()
		print("10. Submit lalu Cancel deposit yang belum dibayar (Purchase User):", j2.status, j2.docstatus)
		frappe.set_user(ac)
		j3 = frappe.get_doc(dict(doctype="Purchase Deposit", purchase_order=po.name, grand_total=100)).insert()
		j3.submit()
		print("11. Accounts User buat + Submit:", j3.name, j3.status, j3.docstatus)
		print("    Accounts User baca PO:", frappe.has_permission("Purchase Order", "read", po.name),
			"| select:", frappe.has_permission("Purchase Order", "select"),
			"| write:", frappe.has_permission("Purchase Order", "write", po.name))
		frappe.set_user("Administrator")
	except Exception:
		import traceback

		traceback.print_exc()
	finally:
		frappe.set_user("Administrator")
		frappe.db.rollback()
		print("rollback")
