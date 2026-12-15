"""Data latihan training Accounting, mengikuti Manual Book Accounting (Bab 3 dan Bab 4).

Setiap bagian yang dipraktikkan Accounts mendapat 3 set data (A, B, C) yang berhenti TEPAT SEBELUM langkah
yang dicontohkan di Manual Book. Contoh: bagian 3.2 = Purchase Order yang sudah punya Payment Request DP
berstatus Initiated, jadi peserta tinggal Create Payment Entry. Set A memakai angka contoh di Manual Book.
Semua dokumen diberi tag "Latihan <bagian>" (list view → sidebar Tags).

	M=cng_custom.setup.data_latihan_accounting
	bench --site <site> execute $M.cek_awal                       # periksa master, tidak mengubah data
	bench --site <site> execute $M.buat --kwargs "{'backup': '<nama file backup>'}"
	bench --site <site> execute $M.cek                            # status dokumen latihan
	bench --site <site> execute $M.daftar                         # tampilkan daftar trainer (Markdown)
	bench --site <site> execute $M.hapus                          # PRATINJAU pembersihan
	bench --site <site> execute $M.hapus --kwargs "{'ya': 1}"     # Cancel + hapus semua data latihan

- buat: dokumen dibuat atas nama Administrator, email dimatikan. Setiap dokumen yang dibuat langsung dicatat di
  sites/<site>/private/data_latihan/data_latihan_accounting.json (juga bila berhenti di tengah jalan), dan daftar
  trainer ditulis ke "Data Latihan Accounting.md" di folder yang sama.
- hapus: data latihan + dokumen yang dibuat peserta dari data itu (pembayaran, invoice, debit/credit note, penjualan
  aset, jurnal selisih kurs, ...) di-Cancel lalu dihapus, termasuk jurnal GL dan stoknya (Accounts Settings
  "Delete Accounting and Stock Ledger Entries on deletion of Transaction" dinyalakan sementara, lalu dikembalikan),
  dan naming series dikembalikan. Bila Immutable Ledger aktif, dokumen hanya di-Cancel.
- Dokumen yang dibuat peserta dari nol ikut terhapus bila memakai penanda di daftar: Purchase Invoice latihan 3.4
  dengan Supplier Invoice No diawali "LAT-", Journal Entry latihan 4.4 dengan Remark memuat "LATIHAN".
- Bagian tanpa data siapan: 3.1, 3.4 (skenario di daftar), 4.1, 4.4 (skenario di daftar), 4.5.
- Data bertanggal Okt–Des 2026: jalankan hapus sebelum saldo awal 31 Des 2026 / go-live.
"""

import functools
import json
import pathlib
import traceback

import frappe
from frappe.desk.doctype.tag.tag import add_tag
from frappe.model.document import Document
from frappe.utils import add_days, flt, fmt_money, now, today

CO = "Cakra Niaga Gunatama"
GUDANG = "CNG Kabil Lot 206 A - CNG"
KURS = 18407  # kurs contoh Manual Book untuk dokumen USD
BANK = {
	"USD": ("Transfer MAYBANK USD", "1101072 - MAYBANK USD - CNG"),
	"IDR": ("Transfer MAYBANK IDR", "1101071 - MAYBANK IDR - CNG"),
}
# Harga pokok stok yang dimasukkan untuk pengiriman latihan (Material Receipt).
HARGA_POKOK = {"100394": 8288.03, "101103": 7285.11, "100502": 9150}

# Pihak
RDB, GDB = "RDB Plastics GmbH", "GDB International Inc"
CJS, ARYA, FUJI, MITRA = "PT CHEN JAYA SCRAP", "PT ARYA WIRARAJA PLASTIKINDO", "CV. FUJI BATAM", "CV Mitra Dinamis"
C2, GLOBAL = "C2 POLYMER SDN BHD.", "GLOBALHUB MARKETING SDN. BHD."
XINGLONG, CENTRA, ADIRA = "PT. XINGLONG IMPOR DAN EKSPOR TRADING", "PT Centra Kosambi Jaya", "PT.MULTI ADIRA PLASINDO"

HASIL = []  # baris daftar: dict(bagian, set, isi, dokumen{label: (doctype, name)}, tugas, hasil)
SERI_ASET = "ACC-ASS-.BLN.-.THN.-.####"

# Semua dokumen dari doctype ini yang dibuat skrip (termasuk yang dibuat otomatis, misalnya Asset Draft dari
# Purchase Receipt dan jurnal penyusutan) dicatat ke STATE, supaya tahap `hapus` bisa membersihkannya.
LACAK = {"Item", "Purchase Order", "Payment Request", "Payment Entry", "Purchase Receipt", "Purchase Invoice",
	"Sales Order", "Delivery Note", "Sales Invoice", "Stock Entry", "Asset", "Journal Entry"}
STATE_DATA = {}


def berkas(nama):
	"""File kerja di sites/<site>/private/data_latihan/ (bukan di folder app)."""
	folder = pathlib.Path(frappe.get_site_path("private", "data_latihan"))
	folder.mkdir(parents=True, exist_ok=True)
	return folder / nama


def STATE():
	return berkas("data_latihan_accounting.json")


def DAFTAR():
	return berkas("Data Latihan Accounting.md")


def simpan_state():
	STATE().write_text(json.dumps(STATE_DATA, indent=1))


def aman(fungsi):
	"""bench execute memanggil ulang fungsi yang melempar error: tangkap di sini supaya tidak jalan dua kali."""

	@functools.wraps(fungsi)
	def bungkus(*a, **k):
		frappe.flags.mute_emails = True
		try:
			return fungsi(*a, **k)
		except Exception:
			frappe.db.rollback()
			traceback.print_exc()
			print("\nGAGAL (lihat error di atas).")
		finally:
			frappe.flags.mute_emails = False

	return bungkus


def pasang_pelacak():
	asli = Document.insert
	if getattr(asli, "_latihan", False):
		return

	def insert(self, *a, **k):
		hasil = asli(self, *a, **k)
		if self.doctype in LACAK:
			STATE_DATA["dokumen"].append([self.doctype, self.name])
			simpan_state()
		return hasil

	insert._latihan = True
	Document.insert = insert


# ------------------------------------------------------------------ bantu umum
def tag(bagian, dt, name):
	add_tag(f"Latihan {bagian}", dt, name)


def catat(bagian, huruf, isi, dokumen, tugas, hasil):
	for dt, name in dokumen.values():
		tag(bagian, dt, name)
	HASIL.append({"bagian": bagian, "set": huruf, "isi": isi,
		"dokumen": {k: list(v) for k, v in dokumen.items()}, "tugas": tugas, "hasil": hasil})
	if STATE_DATA:
		simpan_state()
	print(f"{bagian} {huruf}: " + ", ".join(f"{k} {v[1]}" for k, v in dokumen.items()))


def isi_pajak(doc, template_dt):
	"""Di server Tax Rule hanya mengisi nama template; baris pajaknya diisi seperti di form."""
	from erpnext.controllers.accounts_controller import get_taxes_and_charges

	doc.run_method("set_missing_values")
	if doc.taxes_and_charges and not doc.get("taxes"):
		for t in get_taxes_and_charges(template_dt, doc.taxes_and_charges) or []:
			doc.append("taxes", t)


def usd(party_type, party):
	return frappe.get_cached_value(party_type, party, "default_currency") == "USD"


# ------------------------------------------------------------------ pembelian
def buat_po(supplier, item, qty, rate, kurs=KURS):
	d = frappe.get_doc({
		"doctype": "Purchase Order", "supplier": supplier, "company": CO,
		"transaction_date": today(), "schedule_date": add_days(today(), 14), "set_warehouse": GUDANG,
		"items": [{"item_code": item, "qty": qty, "rate": rate, "schedule_date": add_days(today(), 14)}],
	})
	if usd("Supplier", supplier):
		d.currency, d.conversion_rate = "USD", kurs
	isi_pajak(d, "Purchase Taxes and Charges Template")
	d.insert()
	d.submit()
	return d


def buat_prq(dt, name, party_type, party, nominal):
	"""Payment Request DP: Outward dari PO (Purchase), Inward dari SO (Sales). Status Initiated / Requested."""
	from erpnext.accounts.doctype.payment_request.payment_request import make_payment_request

	prq = make_payment_request(dt=dt, dn=name, payment_request_type="Outward" if dt == "Purchase Order" else "Inward",
		party_type=party_type, party=party, return_doc=1)
	prq.set("payment_reference", [])
	prq.grand_total = nominal
	prq.save()
	prq.submit()
	return prq


def bayar_prq(prq, no_transfer, kurs=KURS):
	"""Accounts mencatat DP dari Payment Request (Pay ke supplier / Receive dari customer)."""
	from erpnext.accounts.doctype.payment_request.payment_request import make_payment_entry

	pe = frappe.get_doc(make_payment_entry(prq.name))
	cur = "USD" if usd(prq.party_type, prq.party) else "IDR"
	mop, bank = BANK[cur]
	pe.mode_of_payment = mop
	if pe.payment_type == "Pay":
		pe.paid_from, pe.paid_from_account_currency = bank, cur
	else:
		pe.paid_to, pe.paid_to_account_currency = bank, cur
	pe.paid_amount = pe.received_amount = prq.grand_total
	pe.reference_no, pe.reference_date = no_transfer, today()
	rate = kurs if cur == "USD" else 1
	pe.source_exchange_rate = pe.target_exchange_rate = rate
	pe.insert()
	pe.submit()
	return pe


def buat_pr(po, qty=None, surat_jalan=None):
	from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

	pr = make_purchase_receipt(po.name)
	if qty:
		pr.items[0].qty = pr.items[0].received_qty = qty
	pr.supplier_delivery_note = surat_jalan
	pr.insert()
	pr.submit()
	return pr


def buat_pi(pr, bill_no, potong_dp=False):
	from erpnext.stock.doctype.purchase_receipt.purchase_receipt import make_purchase_invoice

	pi = make_purchase_invoice(pr.name)
	pi.bill_no, pi.bill_date = bill_no, today()
	if potong_dp:
		pi.set_advances()
	pi.insert()
	pi.submit()
	return pi


def retur_pr(pr, qty, no):
	from erpnext.controllers.sales_and_purchase_return import make_return_doc

	r = make_return_doc("Purchase Receipt", pr.name)
	r.items[0].qty = r.items[0].received_qty = -qty
	r.supplier_delivery_note = no
	r.insert()
	r.submit()
	return r


# ------------------------------------------------------------------ penjualan
def buat_so(customer, items, kurs=KURS, incoterm=None, named_place=None, ongkos=None, po_no=None):
	d = frappe.get_doc({
		"doctype": "Sales Order", "customer": customer, "company": CO, "po_no": po_no,
		"transaction_date": today(), "delivery_date": add_days(today(), 7), "set_warehouse": GUDANG,
		"incoterm": incoterm, "named_place": named_place, "cng_ongkos_laut_per_kg": ongkos,
		"items": [{"item_code": i, "qty": q, "rate": r, "delivery_date": add_days(today(), 7), "warehouse": GUDANG}
			for i, q, r in items],
	})
	if usd("Customer", customer):
		d.currency, d.conversion_rate = "USD", kurs
	isi_pajak(d, "Sales Taxes and Charges Template")
	d.insert()
	d.submit()
	return d


def pastikan_stok(item, qty):
	ada = flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": GUDANG}, "actual_qty"))
	if ada >= qty:
		return
	se = frappe.get_doc({
		"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": CO,
		"remarks": "Stok untuk data latihan Accounting",
		"items": [{"item_code": item, "qty": qty - ada, "t_warehouse": GUDANG, "basic_rate": HARGA_POKOK[item]}],
	}).insert()
	se.submit()
	print(f"   stok {item} +{qty - ada:,.0f} Kg ({se.name})")


def buat_dn(so, qty=None, kontainer=()):
	"""DN dari SO. qty: {item_code: qty kirim}; kontainer: (no, segel, item, kemasan, NW, GW, VGM)."""
	from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note

	dn = make_delivery_note(so.name)
	for row in dn.items:
		if qty and row.item_code in qty:
			row.qty = qty[row.item_code]
		pastikan_stok(row.item_code, row.qty)
	for no, segel, item, kemasan, nw, gw, vgm in kontainer:
		dn.append("cng_kontainer", {"container_no": no, "seal_no": segel, "barang": item, "packages": kemasan,
			"package_type": "Jumbo Bag", "net_weight": nw, "gross_weight": gw, "vgm": vgm})
	dn.insert()
	dn.submit()
	return dn


def buat_si(dn, potong_dp=False, faktur=None):
	from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_invoice

	si = make_sales_invoice(dn.name)
	if potong_dp:
		si.set_advances()
	si.insert()
	si.submit()
	if faktur:
		si.db_set("cng_no_faktur_pajak", faktur)
	return si


def retur_dn(dn, qty):
	from erpnext.controllers.sales_and_purchase_return import make_return_doc

	r = make_return_doc("Delivery Note", dn.name)
	r.items[0].qty = -qty
	r.insert()
	r.submit()
	return r


def doc(d):
	return (d.doctype, d.name)


def uang(nilai, cur):
	return fmt_money(nilai, currency=cur, precision=2 if cur == "USD" else 0)


# ------------------------------------------------------------------ bagian per bagian
def b32():
	"""3.2 DP supplier: PO + Payment Request DP berstatus Initiated."""
	for h, (sup, item, qty, rate, dp) in zip("ABC", [
		(RDB, "100006", 20000, 0.35, 2100),
		(CJS, "100789", 10000, 4800, 14400000),
		(GDB, "100006", 15000, 0.40, 1800),
	]):
		po = buat_po(sup, item, qty, rate)
		prq = buat_prq("Purchase Order", po.name, "Supplier", sup, dp)
		catat("3.2", h, f"{sup}: PO {qty:,.0f} Kg × {rate} = {uang(po.grand_total, po.currency)}, DP {uang(dp, po.currency)}",
			{"Purchase Order": doc(po), "Payment Request": doc(prq)},
			"Accounts → Payment Request, status Initiated → buka → Create Payment Entry → Mode of Payment, nomor "
			f"transfer TRF-LAT-32{h} → Save → Submit.",
			f"Payment Request Paid; Advance Paid di PO {uang(dp, po.currency)}.")


def b33():
	"""3.3 Purchase Invoice: PR sudah Submit, DP (bila ada) sudah dibayar."""
	data = [
		(RDB, "100006", 20000, 0.35, 2100, 19950, "SJ-RDB-LAT33A"),
		(CJS, "100789", 10000, 4800, 14400000, 10000, "SJ-CJS-LAT33B"),
		(MITRA, "100789", 5000, 5000, 0, 5000, "SJ-MD-LAT33C"),
	]
	for h, (sup, item, qty, rate, dp, terima, sj) in zip("ABC", data):
		po = buat_po(sup, item, qty, rate)
		dok = {"Purchase Order": doc(po)}
		if dp:
			prq = buat_prq("Purchase Order", po.name, "Supplier", sup, dp)
			pe = bayar_prq(prq, f"TRF-DP-LAT33{h}")
			dok["Payment Entry DP"] = doc(pe)
		pr = buat_pr(po, terima, sj)
		dok["Purchase Receipt"] = doc(pr)
		total = terima * rate
		cur = po.currency
		if dp:
			hasil = f"Partly Paid; Grand Total {uang(total, cur)} − DP {uang(dp, cur)} = Outstanding {uang(total - dp, cur)}."
			tugas = (f"Buka Purchase Receipt → Create → Purchase Invoice → Supplier Invoice No INV-LAT33{h} → tab "
				"Payments → Get Advances Paid → Save → Submit.")
		else:
			hasil = f"Unpaid; PPN Masukan 11% ikut: Grand Total {uang(total * 1.11, cur)}. Isi No. Faktur Pajak (contoh 04002600000990033)."
			tugas = (f"Buka Purchase Receipt → Create → Purchase Invoice → Supplier Invoice No INV-LAT33{h}, No. Faktur "
				"Pajak → Save → Submit.")
		catat("3.3", h, f"{sup}: diterima {terima:,.0f} Kg × {rate}" + (f", DP {uang(dp, cur)} sudah dibayar" if dp else ", ber-PPN"),
			dok, tugas, hasil)


def b35():
	"""3.5 Pelunasan supplier: Purchase Invoice Submit, belum dibayar."""
	data = [
		(RDB, "100006", 20000, 0.35, 2100, 19950),
		(CJS, "100789", 10000, 4800, 0, 10000),
		(MITRA, "100789", 5000, 5000, 0, 5000),
	]
	for h, (sup, item, qty, rate, dp, terima) in zip("ABC", data):
		po = buat_po(sup, item, qty, rate)
		if dp:
			bayar_prq(buat_prq("Purchase Order", po.name, "Supplier", sup, dp), f"TRF-DP-LAT35{h}")
		pr = buat_pr(po, terima, f"SJ-LAT35{h}")
		pi = buat_pi(pr, f"INV-LAT35{h}", potong_dp=bool(dp))
		catat("3.5", h, f"{sup}: tagihan {uang(pi.grand_total, pi.currency)}" + (f", DP {uang(dp, pi.currency)} sudah dipotong" if dp else ""),
			{"Purchase Invoice": doc(pi)},
			f"Buka Purchase Invoice → Create → Payment → Mode of Payment, nomor transfer TRF-LAT35{h} → Save → Submit.",
			f"Paid Amount {uang(pi.outstanding_amount, pi.currency)}; invoice Paid.")


def b36():
	"""3.6 Debit Note: Purchase Invoice Submit + retur Purchase Receipt Submit."""
	data = [
		(CJS, "100789", 10000, 4800, 6000, 4000, 500, "DN-CJS-0302"),
		(CJS, "100789", 8000, 5000, 0, 8000, 300, "DN-CJS-LAT36B"),
		(ARYA, "100789", 6000, 4500, 0, 6000, 250, "DN-AWP-LAT36C"),
	]
	for h, (sup, item, qty, rate, kirim1, kirim2, retur, nota) in zip("ABC", data):
		po = buat_po(sup, item, qty, rate)
		dok = {"Purchase Order": doc(po)}
		if kirim1:
			dok["Purchase Receipt 1"] = doc(buat_pr(po, kirim1, f"SJ-LAT36{h}-1"))
		pr = buat_pr(po, kirim2, f"SJ-LAT36{h}-2")
		pi = buat_pi(pr, f"INV-LAT36{h}")
		r = retur_pr(pr, retur, f"RTR-LAT36{h}")
		dok.update({"Purchase Receipt": doc(pr), "Purchase Invoice": doc(pi), "Retur Purchase Receipt": doc(r)})
		catat("3.6", h, f"{sup}: PI {kirim2:,.0f} Kg × Rp {rate:,.0f} = {uang(pi.grand_total, 'IDR')}; retur {retur} Kg; "
			f"nota debit {nota} {uang(retur * rate, 'IDR')}",
			dok,
			f"Buka Purchase Invoice → Create → Return / Debit Note → hapus centang Update Outstanding for Self dan Update "
			f"Billed Amount in Purchase Receipt → Supplier Invoice No {nota} → qty −{retur} → Save → Submit.",
			f"Outstanding PI asal {uang(pi.grand_total - retur * rate, 'IDR')}, status Partly Paid.")


def barang_aset(nama, kategori, otomatis=1):
	ada = frappe.db.get_value("Item", {"item_name": nama, "is_fixed_asset": 1}, "name")
	if ada:
		return ada
	return frappe.get_doc({
		"doctype": "Item", "item_name": nama, "item_group": "Aset", "stock_uom": "Unit", "is_stock_item": 0,
		"is_fixed_asset": 1, "asset_category": kategori, "auto_create_assets": otomatis, "is_grouped_asset": 0,
		"asset_naming_series": SERI_ASET,
	}).insert().name


def b37():
	"""3.7 Aset: Purchase Receipt barang aset Submit (Asset Draft terbentuk), tagihan belum dicatat."""
	data = [
		("Mesin Crusher", "Mesin dan Peralatan", "Pabrik", 120000000, FUJI, "2026-12-09"),
		("Forklift Toyota 3 Ton", "Kendaraan", "Pabrik", 180000000, FUJI, "2026-12-10"),
		("Laptop Kantor Accounting", "Peralatan Kantor", "Kantor", 15000000, MITRA, "2026-12-11"),
	]
	for h, (nama, kat, lokasi, harga, sup, tgl) in zip("ABC", data):
		item = barang_aset(nama, kat)
		po = frappe.get_doc({
			"doctype": "Purchase Order", "supplier": sup, "company": CO, "transaction_date": tgl, "schedule_date": tgl,
			"items": [{"item_code": item, "qty": 1, "rate": harga, "schedule_date": tgl}],
		})
		isi_pajak(po, "Purchase Taxes and Charges Template")
		po.insert()
		po.submit()
		from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

		pr = make_purchase_receipt(po.name)
		pr.set_posting_time, pr.posting_date = 1, tgl
		pr.supplier_delivery_note = f"SJ-LAT37{h}"
		pr.items[0].asset_location = lokasi
		pr.insert()
		pr.submit()
		aset = frappe.get_all("Asset", filters={"purchase_receipt": pr.name}, pluck="name")
		dok = {"Purchase Receipt": doc(pr)}
		for a in aset:
			dok["Asset Draft"] = ("Asset", a)
		catat("3.7", h, f"{sup}: {nama} 1 unit × {uang(harga, 'IDR')}, lokasi {lokasi}, diterima {tgl}",
			dok,
			"(1) Purchase Receipt → Create → Purchase Invoice → Supplier Invoice No INV-LAT37" + h + " → Save → Submit. "
			"(2) Assets → Asset → buka Asset Draft → centang Calculate Depreciation, Available for Use Date " + tgl +
			" → tab Depreciation: Depreciation Posting Date = 31-12-2026 → Save → Submit.",
			"PI: Expense Account 210214. Asset Submitted dengan jadwal penyusutan.")


def b38():
	"""3.8 DP customer: SO + Payment Request DP berstatus Requested."""
	data = [
		(C2, [("100394", 12800, 0.60)], 2000, "FOB", "Batam"),
		(GLOBAL, [("101103", 9200, 0.45)], 1000, "FOB", "Batam"),
		(XINGLONG, [("100394", 5000, 9000)], 10000000, None, None),
	]
	for h, (cust, items, dp, inco, tempat) in zip("ABC", data):
		so = buat_so(cust, items, incoterm=inco, named_place=tempat, po_no=f"PO-LAT38{h}")
		prq = buat_prq("Sales Order", so.name, "Customer", cust, dp)
		catat("3.8", h, f"{cust}: SO {uang(so.grand_total, so.currency)}, DP {uang(dp, so.currency)}",
			{"Sales Order": doc(so), "Payment Request": doc(prq)},
			"Accounts → Payment Request, status Requested → buka → Create Payment Entry → Mode of Payment, nomor "
			f"transfer TRF-LAT38{h} → Save → Submit.",
			f"Payment Request Paid; Advance Paid di SO {uang(dp, so.currency)}.")


def b39():
	"""3.9 Sales Invoice: DN sudah Submit; DP (bila ada) sudah diterima."""
	data = [
		(C2, [("100394", 12800, 0.60)], 2000, "FOB", "Batam", None,
			[("TCLU1234567", "S-001", "100394", 8, 6400, 6480, 8680), ("TGHU7654321", "S-002", "100394", 8, 6400, 6480, 8700)]),
		(GLOBAL, [("101103", 9200, 0.45)], 1000, "FOB", "Batam", None,
			[("MSKU1234565", "S-101", "101103", 10, 9200, 9300, 11500)]),
		(C2, [("100394", 8200, 0.69), ("100502", 7850, 0.99)], 0, "CFR", "Port Klang", 0.04,
			[("TCLU7654320", "S-201", "100394", 10, 8200, 8300, 16200), ("TCLU7654320", None, "100502", 5, 4000, 4050, None),
				("TGHU1234568", "S-202", "100502", 5, 3850, 3900, 7750)]),
	]
	for h, (cust, items, dp, inco, tempat, ongkos, knt) in zip("ABC", data):
		so = buat_so(cust, items, incoterm=inco, named_place=tempat, ongkos=ongkos, po_no=f"PO-LAT39{h}")
		dok = {"Sales Order": doc(so)}
		if dp:
			dok["Payment Entry DP"] = doc(bayar_prq(buat_prq("Sales Order", so.name, "Customer", cust, dp), f"TRF-DP-LAT39{h}"))
		dn = buat_dn(so, kontainer=knt)
		dok["Delivery Note"] = doc(dn)
		tot = so.grand_total
		catat("3.9", h, f"{cust}: {inco} {tempat}, {uang(tot, 'USD')}" + (f", DP {uang(dp, 'USD')} sudah diterima" if dp else
			", tanpa DP, satu kontainer berisi dua barang"),
			dok,
			"Buka Delivery Note → Create → Sales Invoice → periksa tab Kontainer" + (" → tab Payments → Get Advances Received"
				if dp else "") + " → Save → Submit → cetak Invoice.",
			(f"Partly Paid; Outstanding {uang(tot - dp, 'USD')}." if dp else f"Unpaid {uang(tot, 'USD')}; Keterangan cetak memuat FOB "
				"USD 9.130 dan USD 3.657,5 (total FOB 12.787,50), label Total CNF."))


def b310():
	"""3.10 Penjualan lokal ber-PPN: DN ke customer Keluar Kawasan sudah Submit."""
	data = [(XINGLONG, "100394", 5000, 9000, 4985), (CENTRA, "100394", 3000, 9500, 3000), (ADIRA, "101103", 2000, 10000, 1980)]
	for h, (cust, item, qty, rate, kirim) in zip("ABC", data):
		so = buat_so(cust, [(item, qty, rate)], po_no=f"PO-LAT310{h}")
		dn = buat_dn(so, qty={item: kirim})
		dpp = kirim * rate
		catat("3.10", h, f"{cust}: dikirim {kirim:,.0f} Kg × Rp {rate:,.0f}", {"Sales Order": doc(so), "Delivery Note": doc(dn)},
			"Buka Delivery Note → Create → Sales Invoice → periksa PPN Keluaran 11% → Save → Submit → isi No. Faktur Pajak "
			f"(contoh 040026000001{h}0310) → Update.",
			f"DPP {uang(dpp, 'IDR')}, PPN {uang(round(dpp * 0.11), 'IDR')}, Grand Total {uang(dpp + round(dpp * 0.11), 'IDR')}.")


def b311():
	"""3.11 Pelunasan customer (dan biaya bank): Sales Invoice Submit, belum dibayar."""
	data = [
		(C2, [("100394", 12800, 0.60)], 2000, [("TCLU2345671", "S-301", "100394", 16, 12800, 12960, 16700)], 15),
		(GLOBAL, [("101103", 9200, 0.45)], 0, [("MSKU2345675", "S-302", "101103", 10, 9200, 9300, 11500)], 10),
		(XINGLONG, [("100394", 5000, 9000)], 0, [], 6500),
	]
	for h, (cust, items, dp, knt, biaya) in zip("ABC", data):
		so = buat_so(cust, items, incoterm="FOB" if knt else None, named_place="Batam" if knt else None, po_no=f"PO-LAT311{h}")
		if dp:
			bayar_prq(buat_prq("Sales Order", so.name, "Customer", cust, dp), f"TRF-DP-LAT311{h}")
		dn = buat_dn(so, qty={"100394": 4985} if cust == XINGLONG else None, kontainer=knt)
		si = buat_si(dn, potong_dp=bool(dp), faktur="04002600000311003" if cust == XINGLONG else None)
		cur = si.currency
		sisa = si.outstanding_amount
		catat("3.11", h, f"{cust}: invoice {uang(si.grand_total, cur)}" + (f", DP {uang(dp, cur)} sudah dipotong" if dp else ""),
			{"Sales Invoice": doc(si)},
			f"Buka Sales Invoice → Create → Payment. Bank memotong biaya {uang(biaya, cur)}: Paid Amount "
			f"{uang(sisa - biaya, cur)}, Allocated {uang(sisa, cur)}, Deductions 720002 sebesar biaya dalam rupiah → Save → Submit.",
			"Invoice Paid; Unallocated dan Difference 0; biaya bank di 720002.")


def b312():
	"""3.12 Credit Note: Sales Invoice Submit (belum dibayar) + Delivery Note retur Submit."""
	data = [
		(C2, "100394", 6400, 0.60, 400, [("TGHU7654321", "S-002", "100394", 8, 6400, 6480, 8700)]),
		(GLOBAL, "101103", 9200, 0.45, 200, [("MSKU3456789", "S-401", "101103", 10, 9200, 9300, 11500)]),
		(XINGLONG, "100394", 3000, 9000, 150, []),
	]
	for h, (cust, item, qty, rate, retur, knt) in zip("ABC", data):
		so = buat_so(cust, [(item, qty, rate)], incoterm="FOB" if knt else None, named_place="Batam" if knt else None,
			po_no=f"PO-LAT312{h}")
		dn = buat_dn(so, kontainer=knt)
		si = buat_si(dn, faktur="04002600000312003" if cust == XINGLONG else None)
		r = retur_dn(dn, retur)
		cur = si.currency
		kurang = retur * rate * (1.11 if cur == "IDR" else 1)
		catat("3.12", h, f"{cust}: invoice {uang(si.grand_total, cur)}, retur {retur} Kg (DN retur sudah dibuat)",
			{"Sales Invoice": doc(si), "Delivery Note retur": doc(r)},
			f"Buka Sales Invoice → Create → Return / Credit Note → hapus centang Update Outstanding for Self → Quantity −{retur} "
			"→ Save → Submit.",
			f"Credit Note {uang(-kurang, cur)}; Outstanding invoice asal {uang(si.grand_total - kurang, cur)}, Partly Paid.")


def b313():
	"""3.13 Penjualan aset: Asset lama (Existing Asset) Submit, penyusutan s.d. Oktober 2026 sudah berjurnal."""
	from erpnext.assets.doctype.asset.depreciation import post_depreciation_entries

	data = [
		("Truk Colt Diesel BP 8123 CN", "Kendaraan", "Kantor", 300000000, "PT Citra Gemilang Plastindo", 170000000),
		("Mesin Crusher Lama", "Mesin dan Peralatan", "Pabrik", 120000000, "UD Tegal Sari Plastik", 45000000),
		("Forklift Komatsu 2,5 Ton", "Kendaraan", "Pabrik", 150000000, "PT Karya Bersama Fiberindo", 80000000),
	]
	dibuat = []
	for h, (nama, kat, lokasi, harga, cust, jual) in zip("ABC", data):
		item = barang_aset(nama, kat, otomatis=0)
		a = frappe.get_doc({
			"doctype": "Asset", "company": CO, "item_code": item, "asset_name": nama, "asset_category": kat,
			"location": lokasi, "asset_owner": "Company", "asset_type": "Existing Asset",
			"purchase_date": "2022-12-01", "available_for_use_date": "2022-12-01",
			"net_purchase_amount": harga, "purchase_amount": harga, "asset_quantity": 1,
			"opening_accumulated_depreciation": harga * 46 / 96, "opening_number_of_booked_depreciations": 46,
			"calculate_depreciation": 1,
			"finance_books": [{"depreciation_method": "Straight Line", "total_number_of_depreciations": 96,
				"frequency_of_depreciation": 1, "depreciation_start_date": "2026-10-31"}],
		}).insert()
		a.submit()
		dibuat.append((h, a, nama, harga, cust, jual))
	post_depreciation_entries("2026-10-31")
	for h, a, nama, harga, cust, jual in dibuat:
		buku = harga * 48 / 96  # nilai buku per 30-11-2026 (penyusutan November diposting saat dijual)
		lr = jual - buku
		catat("3.13", h, f"{nama}: harga perolehan {uang(harga, 'IDR')}, nilai buku 30-11-2026 {uang(buku, 'IDR')}; "
			f"dijual ke {cust} {uang(jual, 'IDR')}",
			{"Asset": ("Asset", a.name)},
			f"Buka Asset → Actions → Sell Asset → Sell Qty 1 → Sell → Customer {cust}, Edit Posting Date 30-11-2026, Rate "
			f"{jual:,.0f}, PPN 11% → Save → Submit.",
			f"{'Laba' if lr >= 0 else 'Rugi'} {uang(abs(lr), 'IDR')} di 720006; Grand Total {uang(jual * 1.11, 'IDR')}; Asset Sold.")


def b42():
	"""4.2 Selisih kurs: invoice USD (kurs 18.407 / 18.300) belum dibayar, dibayar dengan kurs 18.450."""
	po = buat_po(RDB, "100006", 10000, 0.35)
	pi = buat_pi(buat_pr(po, None, "SJ-LAT42A"), "INV-LAT42A")
	catat("4.2", "A", f"{RDB}: tagihan {uang(pi.grand_total, 'USD')} kurs 18.407", {"Purchase Invoice": doc(pi)},
		"Create → Payment → Source Exchange Rate 18.450 → Save → Submit → General Ledger akun 720004.",
		"Rugi kurs 3.500 × (18.450 − 18.407) = Rp 150.500 (debit 720004).")
	for h, cust, item, qty, rate, kurs, knt in [
		("B", C2, "100394", 6400, 0.60, KURS, [("TCLU4567890", "S-501", "100394", 8, 6400, 6480, 8680)]),
		("C", GLOBAL, "101103", 5000, 0.45, 18300, [("MSKU4567893", "S-502", "101103", 6, 5000, 5060, 7300)]),
	]:
		so = buat_so(cust, [(item, qty, rate)], kurs=kurs, incoterm="FOB", named_place="Batam", po_no=f"PO-LAT42{h}")
		si = buat_si(buat_dn(so, kontainer=knt))
		laba = si.grand_total * (18450 - kurs)
		catat("4.2", h, f"{cust}: invoice {uang(si.grand_total, 'USD')} kurs {kurs:,}".replace(",", "."), {"Sales Invoice": doc(si)},
			"Create → Payment → Target Exchange Rate 18.450 → Save → Submit → General Ledger akun 720004.",
			f"Laba kurs {uang(si.grand_total, 'USD')} × {18450 - kurs} = {uang(laba, 'IDR')} (kredit 720004).")


def b43():
	"""4.3 Payment Reconciliation: invoice dan pembayaran/DP yang belum dicocokkan."""
	# A: customer lokal membayar tanpa memilih invoice (contoh Manual Book).
	so = buat_so(XINGLONG, [("100394", 5000, 9000)], po_no="PO-LAT43A")
	si = buat_si(buat_dn(so, qty={"100394": 4985}), faktur="04002600000430001")
	pe = frappe.get_doc({
		"doctype": "Payment Entry", "payment_type": "Receive", "company": CO, "posting_date": today(),
		"mode_of_payment": BANK["IDR"][0], "party_type": "Customer", "party": XINGLONG, "paid_to": BANK["IDR"][1],
		"paid_amount": si.grand_total, "received_amount": si.grand_total,
		"reference_no": "TRF-XL-LAT43A", "reference_date": today(),
	})
	pe.setup_party_account_field()
	pe.set_missing_values()
	pe.insert()
	pe.submit()
	catat("4.3", "A", f"{XINGLONG}: invoice {uang(si.grand_total, 'IDR')} dan pembayaran tanpa invoice {uang(pe.paid_amount, 'IDR')}",
		{"Sales Invoice": doc(si), "Payment Entry": doc(pe)},
		"Payment Reconciliation: Party Type Customer, Party XINGLONG → Get Unreconciled Entries → centang keduanya → Allocate → Reconcile.",
		"Invoice Paid.")
	# B: DP customer USD lupa ditarik di invoice.
	so = buat_so(C2, [("100394", 6400, 0.60)], incoterm="FOB", named_place="Batam", po_no="PO-LAT43B")
	dp = bayar_prq(buat_prq("Sales Order", so.name, "Customer", C2, 1000), "TRF-DP-LAT43B")
	si = buat_si(buat_dn(so, kontainer=[("TCLU5678901", "S-601", "100394", 8, 6400, 6480, 8680)]))
	catat("4.3", "B", f"{C2}: invoice USD 3.840 tanpa potong DP; DP USD 1.000 sudah diterima", {"Sales Invoice": doc(si),
		"Payment Entry DP": doc(dp)},
		"Payment Reconciliation: Customer C2 POLYMER (akun piutang USD) → Get Unreconciled Entries → centang invoice dan DP → "
		"Allocate → Reconcile.",
		"Outstanding invoice USD 2.840, status Partly Paid.")
	# C: DP supplier USD lupa ditarik di tagihan.
	po = buat_po(RDB, "100006", 10000, 0.35)
	dp = bayar_prq(buat_prq("Purchase Order", po.name, "Supplier", RDB, 1050), "TRF-DP-LAT43C")
	pi = buat_pi(buat_pr(po, None, "SJ-LAT43C"), "INV-LAT43C")
	catat("4.3", "C", f"{RDB}: tagihan USD 3.500 tanpa potong DP; DP USD 1.050 sudah dibayar", {"Purchase Invoice": doc(pi),
		"Payment Entry DP": doc(dp)},
		"Payment Reconciliation: Supplier RDB Plastics GmbH → Get Unreconciled Entries → centang tagihan dan DP → Allocate → Reconcile.",
		"Outstanding tagihan USD 2.450, status Partly Paid.")


BAGIAN = [
	("3.2", "Membayar DP supplier (dari Payment Request)", b32),
	("3.3", "Purchase Invoice (tagihan supplier)", b33),
	("3.5", "Pelunasan tagihan supplier", b35),
	("3.6", "Debit Note pembelian", b36),
	("3.7", "Aset tetap: tagihan dan dokumen Asset", b37),
	("3.8", "Mencatat DP dari customer (dari Payment Request)", b38),
	("3.9", "Sales Invoice (tagihan ke customer)", b39),
	("3.10", "Penjualan lokal ber-PPN", b310),
	("3.11", "Menerima pelunasan customer dan biaya bank", b311),
	("3.12", "Credit Note penjualan", b312),
	("3.13", "Penjualan aset tetap", b313),
	("4.2", "Selisih kurs", b42),
	("4.3", "Payment Reconciliation", b43),
]

TANPA_DATA = {
	"3.4": ("Tagihan jasa dan barang non-stok (dibuat langsung, tanpa data siapan)", [
		("A", "CV. FUJI BATAM: 5 Roll 100478 Kertas SIDU A4 @ Rp 150.000; Expense Head diganti 600028; Supplier Invoice No LAT-3.4-A."),
		("B", "CV Mitra Dinamis: 1 × 100008 Perbaikan Dinamo Rp 2.500.000 + PPN 11%; Expense Head bawaan; Supplier Invoice No LAT-3.4-B."),
		("C", "Empower Logistics (Singapore) PTE LTD (USD): 1 × 100133 Freight Charge USD 850; Expense Head diganti 210215; Supplier Invoice No LAT-3.4-C."),
	]),
	"4.4": ("Journal Entry (dibuat baru, tanpa data siapan)", [
		("A", "Bank Entry listrik Rp 3.250.000: debit 600011 Beban Listrik, kredit 1101071 MAYBANK IDR; Remark \"LATIHAN 4.4 A Listrik PLN November 2026\"."),
		("B", "Journal Entry gaji dicadangkan Rp 25.000.000: debit 600004, kredit 210206 Rp 24.500.000 dan 21020501 Rp 500.000; Remark \"LATIHAN 4.4 B Gaji Desember 2026\"."),
		("C", "Cash Entry pembelian kecil Rp 350.000: debit 600028, kredit 110101 Kas Kecil; Remark \"LATIHAN 4.4 C ATK\"."),
	]),
}


def format_id(s):
	"""Angka gaya Indonesia di daftar: 20,000 → 20.000; $ 3.840.00 → $ 3.840,00; × 4800 → × 4.800; × 0.35 → × 0,35."""
	import re

	s = re.sub(r"(\d{1,3}(?:,\d{3})+)(?!\d)", lambda m: m.group(1).replace(",", "."), s)
	s = re.sub(r"\$ (\d{1,3}(?:\.\d{3})*)\.(\d{2})\b", r"$ \1,\2", s)
	s = re.sub(r"× (\d)(\d{3})\b", r"× \1.\2", s)
	return re.sub(r"× 0\.(\d+)", lambda m: "× 0," + m.group(1).ljust(2, "0"), s)


def tulis_daftar(state):
	baris = ["# Data Latihan Training Accounting", "",
		f"Dibuat {state['dibuat']} di site {state.get('site')} oleh `cng_custom.setup.data_latihan_accounting.buat`.",
		"Setiap bagian Manual Book Accounting punya 3 set data (A, B, C). Set A memakai angka contoh Manual Book.",
		"Semua dokumen bertag **Latihan <bagian>**: di list view buka sidebar **Tags** dan pilih tag-nya.",
		"Untuk 3.4 dan 4.4 peserta membuat dokumen dari nol: **wajib** pakai penandanya (Supplier Invoice No `LAT-…`, "
		"Remark memuat `LATIHAN`) supaya ikut terhapus saat data latihan dibersihkan.",
		f"Backup sebelum data dibuat: `{state.get('backup', '-')}`.", ""]
	urut = sorted({h["bagian"] for h in state["hasil"]} | set(TANPA_DATA), key=lambda b: [int(x) for x in b.split(".")])
	judul = {k: j for k, j, _f in BAGIAN}
	for b in urut:
		if b in TANPA_DATA:
			j, isi = TANPA_DATA[b]
			baris += [f"## {b} {j}", "", "| Set | Skenario |", "|---|---|"] + [f"| {h} | {t} |" for h, t in isi] + [""]
			continue
		baris += [f"## {b} {judul[b]}", "", "| Set | Data | Dokumen | Yang dikerjakan peserta | Hasil yang seharusnya |",
			"|---|---|---|---|---|"]
		for h in [x for x in state["hasil"] if x["bagian"] == b]:
			dok = "<br>".join(f"{k}: **{v[1]}**" for k, v in h["dokumen"].items())
			baris.append(f"| {h['set']} | {h['isi']} | {dok} | {h['tugas']} | {h['hasil']} |")
		baris.append("")
	baris += ["## Bagian lain", "",
		"- 3.1 dan 4.1: cukup membuka dokumen di atas dan tab Connections / tombol Ledger.",
		"- 4.5 Laporan: General Ledger, Trial Balance, Accounts Receivable, dan Accounts Payable menampilkan semua data di atas "
		"(filter customer/supplier set A agar mudah dibaca).", ""]
	DAFTAR().write_text(format_id("\n".join(baris)))
	print("daftar:", DAFTAR())


@aman
def cek_awal():
	"""Periksa master yang dipakai skrip. Mengembalikan jumlah kekurangan (0 = siap)."""
	from erpnext.accounts.utils import get_fiscal_year

	kurang, catatan = [], []

	def ada(dt, name, ket=None):
		if not frappe.db.exists(dt, name):
			kurang.append(f"{dt} {name!r} tidak ada" + (f" ({ket})" if ket else ""))
			return False
		return True

	if ada("Company", CO):
		for tgl in ("2026-10-31", today()):
			try:
				get_fiscal_year(tgl, company=CO)
			except Exception:
				kurang.append(f"Fiscal Year untuk {tgl} belum ada")
		for f in ("disposal_account", "depreciation_cost_center", "exchange_gain_loss_account"):
			if not frappe.get_cached_value("Company", CO, f):
				kurang.append(f"Company {CO}: {f} kosong")
	ada("Warehouse", GUDANG)
	for mop, akun in BANK.values():
		ada("Mode of Payment", mop)
		ada("Account", akun)
	for no in ("720002", "720004", "720006"):
		if not frappe.db.exists("Account", {"account_number": no, "company": CO}):
			kurang.append(f"akun {no} tidak ada")
	for t in ("PPN Keluaran 11% - CNG",):
		ada("Sales Taxes and Charges Template", t)
	for t in ("PPN Masukan 11% - CNG", "Tanpa PPN - CNG"):
		ada("Purchase Taxes and Charges Template", t)
	for i in ("FOB", "CFR"):
		ada("Incoterm", i)

	harap = {RDB: "USD", GDB: "USD", CJS: "IDR", ARYA: "IDR", FUJI: "IDR", MITRA: "IDR"}
	for sup, cur in harap.items():
		if ada("Supplier", sup) and frappe.db.get_value("Supplier", sup, "default_currency") != cur:
			kurang.append(f"Supplier {sup}: mata uang bukan {cur}")
		elif frappe.db.get_value("Supplier", sup, "tax_withholding_category"):
			catatan.append(f"Supplier {sup} punya Tax Withholding Category: PPh bisa ikut terpotong, angka di daftar bisa beda")
	harap = {C2: "USD", GLOBAL: "USD", XINGLONG: "IDR", CENTRA: "IDR", ADIRA: "IDR", "PT Citra Gemilang Plastindo": "IDR",
		"UD Tegal Sari Plastik": "IDR", "PT Karya Bersama Fiberindo": "IDR"}
	for cust, cur in harap.items():
		if ada("Customer", cust) and (frappe.db.get_value("Customer", cust, "default_currency") or "IDR") != cur:
			kurang.append(f"Customer {cust}: mata uang bukan {cur}")
	for item in ("100006", "100394", "100502", "100789", "101103"):
		if ada("Item", item) and not frappe.db.get_value("Item", item, "is_stock_item"):
			kurang.append(f"Item {item} bukan barang stok")
	for item in ("100394", "100502", "101103"):
		stok = flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": GUDANG}, "actual_qty"))
		catatan.append(f"stok {item} di gudang latihan {stok:,.0f} Kg; kekurangan ditambah Material Receipt @ {HARGA_POKOK[item]:,}")

	ada("Item Group", "Aset")
	for kat in ("Gedung", "Kendaraan", "Mesin dan Peralatan", "Peralatan Kantor"):
		if ada("Asset Category", kat) and not frappe.db.exists("Asset Category Account", {"parent": kat, "company_name": CO}):
			kurang.append(f"Asset Category {kat}: akun untuk {CO} belum diisi")
	for lok in ("Kantor", "Pabrik"):
		ada("Location", lok)
	if SERI_ASET not in (frappe.get_meta("Asset").get_field("naming_series").options or ""):
		kurang.append(f"naming series Asset {SERI_ASET} tidak ada")
	for dt, f in (("Delivery Note", "cng_kontainer"), ("Sales Order", "cng_ongkos_laut_per_kg"),
			("Sales Invoice", "cng_no_faktur_pajak")):
		if not frappe.get_meta(dt).has_field(f):
			kurang.append(f"field {dt}.{f} tidak ada (cng_custom belum di-migrate?)")

	if frappe.db.exists("Accounting Period", {"company": CO, "end_date": [">=", "2026-10-31"]}):
		catatan.append("ada Accounting Period yang mencakup Okt–Des 2026: pastikan tidak menutup dokumen yang dibuat")
	if frappe.get_cached_value("Company", CO, "accounts_frozen_till_date"):
		catatan.append("Company punya Accounts Frozen Till Date")
	if frappe.get_single_value("Accounts Settings", "enable_immutable_ledger"):
		catatan.append("Immutable Ledger aktif: tahap hapus hanya bisa meng-Cancel, tidak menghapus")
	if STATE().exists():
		kurang.append(f"file {STATE()} sudah ada: data latihan sudah pernah dibuat (jalankan hapus dulu)")

	print(f"site {frappe.local.site}, perusahaan {CO}, user {frappe.session.user}")
	for c in catatan:
		print("  info :", c)
	for k in kurang:
		print("  KURANG:", k)
	print("SIAP" if not kurang else f"{len(kurang)} kekurangan, data belum bisa dibuat")
	return len(kurang)


@aman
def buat(backup=None):
	if cek_awal.__wrapped__():
		return
	STATE_DATA.update({"site": frappe.local.site, "user": frappe.session.user, "dibuat": today(), "mulai": now(),
		"backup": backup, "dokumen": [], "hasil": HASIL})
	simpan_state()
	pasang_pelacak()
	for b, _judul, fungsi in BAGIAN:
		try:
			fungsi()
		except Exception:
			frappe.db.rollback()
			STATE_DATA["dokumen"] = [d for d in STATE_DATA["dokumen"] if frappe.db.exists(*d)]
			simpan_state()
			traceback.print_exc()
			print(f"\nGAGAL di bagian {b}. Bagian ini dibatalkan; bagian sebelumnya sudah tersimpan.")
			print("Bersihkan dengan hapus lalu hapus ya=1, perbaiki penyebabnya, lalu buat lagi.")
			return
		frappe.db.commit()
	simpan_state()
	tulis_daftar(STATE_DATA)


def baca_state():
	if not STATE().exists():
		frappe.throw(f"{STATE()} tidak ada: belum ada data latihan dari skrip ini.")
	return json.loads(STATE().read_text())


@aman
def cek():
	for h in baca_state()["hasil"]:
		st = []
		for _k, (dt, name) in h["dokumen"].items():
			if not frappe.db.exists(dt, name):
				st.append(f"{name} (sudah dihapus)")
				continue
			st.append(f"{name} {frappe.db.get_value(dt, name, 'status') or frappe.db.get_value(dt, name, 'docstatus')}")
		print(h["bagian"], h["set"], "; ".join(st))


@aman
def daftar():
	tulis_daftar(baca_state())
	print(DAFTAR().read_text())


# ------------------------------------------------------------------ pembersihan
# Dokumen buatan peserta yang terhubung ke data latihan ikut dibersihkan bila doctype-nya ada di sini.
BOLEH_HAPUS = LACAK | {"Asset Movement", "Asset Depreciation Schedule", "Asset Value Adjustment", "Asset Repair",
	"Asset Capitalization", "Landed Cost Voucher", "Dunning", "Quality Inspection"}


def dokumen_latihan(state):
	"""Dokumen yang dibuat skrip dan masih ada, urutan pembuatan."""
	hasil, mulai = [], state["mulai"]
	for dt, name in state["dokumen"]:
		c = frappe.db.get_value(dt, name, "creation")
		if c and str(c) >= mulai and [dt, name] not in hasil:
			hasil.append([dt, name])
	return hasil


def dokumen_berpenanda(mulai):
	"""Dokumen latihan 3.4 dan 4.4 yang dibuat peserta dari nol, dikenali dari penandanya."""
	pi = frappe.get_all("Purchase Invoice", filters={"bill_no": ["like", "LAT-%"], "creation": [">=", mulai]}, pluck="name")
	je = frappe.get_all("Journal Entry", filters={"user_remark": ["like", "%LATIHAN%"], "creation": [">=", mulai]},
		pluck="name")
	return [("Purchase Invoice", n) for n in pi] + [("Journal Entry", n) for n in je]


def kumpulkan(latihan, mulai):
	"""Dokumen lain (buatan peserta) yang perlu di-Cancel / dihapus sebelum dokumen latihan."""
	from frappe.desk.form.linked_with import collect_cancellation_blockers, collect_deletion_blockers

	kunci = {tuple(d) for d in latihan}
	penanda = [d for d in dokumen_berpenanda(mulai) if d not in kunci]
	batal, hapus = [], []
	for dt, name in reversed(latihan + [list(d) for d in penanda]):
		if frappe.db.get_value(dt, name, "docstatus") == 1:
			for d in collect_cancellation_blockers(dt, name)[0]:
				k = (d["doctype"], d["name"])
				if k not in kunci and k not in batal:
					batal.append(k)
		for d in collect_deletion_blockers(dt, name)[0]:
			k = (d["doctype"], d["name"])
			if k not in kunci and k not in hapus and d["doctype"] in BOLEH_HAPUS:
				hapus.append(k)
	batal += [d for d in penanda if d not in batal]
	return batal, hapus


@aman
def hapus(ya=0):
	from frappe.desk.form.linked_with import (cancel_linked_doc, delete_linked_doc,
		process_linked_docs_in_dependency_order)

	state = baca_state()
	latihan = dokumen_latihan(state)
	batal, lain = kumpulkan(latihan, state["mulai"])
	tambahan = list(dict.fromkeys(batal + lain))
	jumlah = {}
	for dt, _n in latihan:
		jumlah[dt] = jumlah.get(dt, 0) + 1
	print(f"Dokumen latihan ({len(latihan)}): " + ", ".join(f"{v} {k}" for k, v in sorted(jumlah.items())))
	print(f"Dokumen lain yang terhubung, ikut dibersihkan ({len(tambahan)}):")
	for dt, name in tambahan:
		v = frappe.db.get_value(dt, name, ["docstatus", "owner", "creation"], as_dict=True)
		print(f"  {dt} {name}  docstatus {v.docstatus}  oleh {v.owner}  {str(v.creation)[:16]}")
	luar = [d for d in tambahan if str(frappe.db.get_value(*d, "creation")) < state["mulai"]]
	if luar:
		print("PERHATIAN: dokumen ini dibuat SEBELUM data latihan, periksa dulu:", luar)
	if not ya:
		print("\nPratinjau saja. Jalankan hapus dengan --kwargs \"{'ya': 1}\" untuk Cancel dan menghapus semua dokumen di atas.")
		return

	def batalkan(daftar):
		kirim = [frappe._dict(doctype=dt, name=n) for dt, n in daftar if frappe.db.get_value(dt, n, "docstatus") == 1]
		if kirim:
			process_linked_docs_in_dependency_order(kirim, cancel_linked_doc)
		frappe.db.commit()

	batalkan(tambahan + list(reversed(latihan)))
	# Membatalkan dokumen bisa memunculkan dokumen baru (misalnya jadwal penyusutan saat penjualan aset dibatalkan):
	# kumpulkan sekali lagi sebelum menghapus.
	latihan = [d for d in latihan if frappe.db.exists(*d)]
	batal, lain = kumpulkan(latihan, state["mulai"])
	tambahan = [d for d in dict.fromkeys(tambahan + batal + lain) if frappe.db.exists(*d)]
	batalkan(tambahan)
	print("semua dokumen sudah di-Cancel")

	if frappe.get_single_value("Accounts Settings", "enable_immutable_ledger"):
		print("Immutable Ledger aktif: dokumen dibiarkan berstatus Cancelled.")
		return
	semua = [frappe._dict(doctype=dt, name=n) for dt, n in tambahan + list(reversed(latihan))]
	asal = frappe.get_single_value("Accounts Settings", "delete_linked_ledger_entries")
	frappe.db.set_single_value("Accounts Settings", "delete_linked_ledger_entries", 1)
	frappe.db.commit()
	try:
		process_linked_docs_in_dependency_order(semua, delete_linked_doc)
		frappe.db.commit()
	except Exception as e:
		frappe.db.rollback()
		print("GAGAL menghapus sebagian dokumen:", repr(e)[:400])
	finally:
		frappe.db.set_single_value("Accounts Settings", "delete_linked_ledger_entries", asal)
		frappe.db.commit()

	sisa = [d for d in semua if frappe.db.exists(d.doctype, d.name)]
	if sisa:
		print("belum terhapus (jalankan hapus ya=1 sekali lagi, atau hapus manual):", [tuple(d.values()) for d in sisa])
		return
	for t in frappe.get_all("Tag", filters={"name": ["like", "Latihan %"]}, pluck="name"):
		frappe.db.delete("Tag Link", {"tag": t})
		frappe.delete_doc("Tag", t, ignore_permissions=True)
	# Bin kosong untuk pasangan barang-gudang yang baru muncul karena data latihan.
	frappe.db.sql("""delete from `tabBin` where creation >= %s and actual_qty = 0 and projected_qty = 0
		and ordered_qty = 0 and reserved_qty = 0 and indented_qty = 0 and planned_qty = 0""", state["mulai"])
	kembalikan_nomor(semua + [frappe._dict(doctype=dt, name=n) for dt, n in state["dokumen"]])
	frappe.db.commit()
	print("semua dokumen sudah dihapus; jurnal GL/stok ikut terhapus. Repost Item Valuation yang muncul akan")
	print("menghitung ulang nilai stok barang terkait lewat scheduler (biarkan berjalan).")
	st = STATE()
	st.rename(st.with_name(f"{st.stem}.dihapus-{now()[:19].replace(' ', '_').replace(':', '')}.json"))


def kembalikan_nomor(dokumen):
	"""Turunkan penghitung naming series ke nomor tertinggi yang masih dipakai, supaya nomor dokumen
	berikutnya melanjutkan dokumen asli (tidak meloncati nomor bekas data latihan)."""
	import re

	seri = {}
	for d in dokumen:
		m = re.match(r"^(.*?)(\d+)$", d.name)
		if m:
			seri[(d.doctype, m.group(1))] = len(m.group(2))
	for (dt, awalan), lebar in seri.items():
		baris = frappe.db.sql("select current from `tabSeries` where name = %s", awalan)
		if not baris:
			continue
		sekarang = baris[0][0]
		pakai = [int(n[len(awalan):]) for n in frappe.get_all(dt, filters={"name": ["like", awalan + "%"]}, pluck="name")
			if re.fullmatch(r"\d{%d}" % lebar, n[len(awalan):])]
		tertinggi = max(pakai, default=0)
		if sekarang > tertinggi:
			frappe.db.sql("update `tabSeries` set current = %s where name = %s", (tertinggi, awalan))
			print(f"   nomor {awalan} dikembalikan {sekarang} → {tertinggi}")
