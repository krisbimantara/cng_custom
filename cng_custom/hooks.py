app_name = "cng_custom"
app_title = "CNG Custom"
app_publisher = "CNG"
app_description = "Custom app ERPNext v16 untuk PT Cakra Niaga Gunatama (daur ulang plastik)"
app_email = "dev@cng.local"
app_license = "mit"

from cng_custom.overrides.pembelian import DOCTYPES as _PEMBELIAN
from cng_custom.overrides.penomoran import SERI as _SERI  # underscore: bukan hook

required_apps = ["erpnext"]

# Tabel item pembelian: field yang disembunyikan (Price List Rate, WIP Composite Asset, section Manufacture dan
# Item Weight Details). Material Request Item tidak punya price list rate (sudah hidden bawaan) dan berat.
_HIDDEN_ITEM_PEMBELIAN = {
	"Supplier Quotation Item": ["price_list_rate", "base_price_list_rate", "manufacture_details", "item_weight_details"],
	"Purchase Order Item": [
		"price_list_rate", "base_price_list_rate", "wip_composite_asset", "manufacture_details", "item_weight_details",
	],
	"Purchase Receipt Item": [
		"price_list_rate", "base_price_list_rate", "wip_composite_asset", "manufacture_details", "item_weight_details",
	],
	"Purchase Invoice Item": [
		"price_list_rate", "base_price_list_rate", "wip_composite_asset", "manufacture_details", "item_weight_details",
	],
	"Material Request Item": ["wip_composite_asset", "manufacture_details"],
}  # fmt: skip
# Tabel item penjualan: Price List Rate dan section Item Weight Details disembunyikan (tidak ada WIP Composite
# Asset / section Manufacture). Di Sales Invoice Item section berat bernama section_break_18.
_HIDDEN_ITEM_PENJUALAN = {
	"Quotation Item": ["price_list_rate", "base_price_list_rate", "item_weight_details"],
	"Sales Order Item": ["price_list_rate", "base_price_list_rate", "item_weight_details"],
	"Delivery Note Item": ["price_list_rate", "base_price_list_rate", "item_weight_details"],
	"Sales Invoice Item": ["price_list_rate", "base_price_list_rate", "section_break_18"],
}

# Tabel item (grid): kolom tanggal (Required By / Delivery Date) tidak tampil, diganti Item Name selebar 2 kolom.
# Tanggalnya tetap ada di form baris dan terisi default (overrides/tanggal_default.py).
_KOLOM_TANGGAL_ITEM = {
	"Material Request Item": "schedule_date",
	"Purchase Order Item": "schedule_date",
	"Sales Order Item": "delivery_date",
}

# Tabel item penjualan (grid): kolom UOM sempit setelah Quantity, Item Name setelah Item Code, Item Code SO/DN dan
# Rate DN dikecilkan, Warehouse tidak tampil di Sales Invoice. (doctype, field, property) -> value.
# `width` (px) menang atas `columns`.
_KOLOM_ITEM_PENJUALAN = {
	("Sales Order Item", "item_code", "width"): "100px",
	("Sales Order Item", "uom", "in_list_view"): "1",
	("Sales Order Item", "uom", "width"): "70px",
	("Delivery Note Item", "item_code", "width"): "100px",
	("Delivery Note Item", "item_name", "in_list_view"): "1",
	("Delivery Note Item", "rate", "width"): "100px",
	("Delivery Note Item", "uom", "width"): "70px",
	("Sales Invoice Item", "item_name", "in_list_view"): "1",
	("Sales Invoice Item", "uom", "in_list_view"): "1",
	("Sales Invoice Item", "uom", "width"): "70px",
	("Sales Invoice Item", "warehouse", "in_list_view"): "0",
}

# Kurs 2 desimal seperti kurs BI (bawaan ERPNext 9). Field kurs tanpa presisi sendiri sudah ikut Float Precision 2
# (patch presisi_dua_digit). Field ledger hasil hitungan (GL Entry, Account Closing Balance, Advance Payment Ledger
# Entry) dan BOM tidak diubah. Faktor konversi UOM tetap 9.
_KURS_2_DIGIT = {
	"Currency Exchange": ("exchange_rate",),
	"Quotation": ("conversion_rate", "plc_conversion_rate"),
	"Sales Order": ("conversion_rate", "plc_conversion_rate"),
	"Delivery Note": ("conversion_rate", "plc_conversion_rate"),
	"Sales Invoice": ("conversion_rate", "plc_conversion_rate"),
	"POS Invoice": ("conversion_rate", "plc_conversion_rate"),
	"Blanket Order": ("conversion_rate", "plc_conversion_rate"),
	"Supplier Quotation": ("conversion_rate", "plc_conversion_rate"),
	"Purchase Order": ("conversion_rate", "plc_conversion_rate"),
	"Purchase Receipt": ("conversion_rate", "plc_conversion_rate"),
	"Purchase Invoice": ("conversion_rate", "plc_conversion_rate"),
	"Subcontracting Order": ("conversion_rate",),
	"Payment Entry": ("source_exchange_rate", "target_exchange_rate"),
	"Journal Entry Account": ("exchange_rate",),
	"Landed Cost Taxes and Charges": ("exchange_rate",),
	"Exchange Rate Revaluation Account": ("current_exchange_rate", "new_exchange_rate"),
	"Tax Withholding Entry": ("conversion_rate",),
}

# Fixtures: custom fields, property setters, stock entry types and site sidebars owned by this app.
fixtures = [
	{"dt": "Custom Field", "filters": [["fieldname", "like", "cng_%"]]},
	{
		"dt": "Property Setter",
		"filters": [
			[
				"name",
				"in",
				[
					# Rate item pembelian 2 desimal (sebelumnya 3, awalnya 6 warisan cng_poc).
					"Purchase Order Item-rate-precision",
					"Purchase Receipt Item-rate-precision",
					"Purchase Invoice Item-rate-precision",
					*[f"{dt}-{f}-precision" for dt, fields in _KURS_2_DIGIT.items() for f in fields],
					# Buying: sembunyikan Price List (tetap terisi default), Scan Barcode, Is Subcontracted,
					# Ignore Pricing Rule. Request for Quotation tidak punya keempat field ini; Material Request
					# tidak punya is_subcontracted / ignore_pricing_rule; Supplier Quotation tidak punya scan_barcode.
					"Material Request-buying_price_list-hidden",
					"Material Request-scan_barcode-hidden",
					"Supplier Quotation-buying_price_list-hidden",
					"Supplier Quotation-is_subcontracted-hidden",
					"Purchase Order-buying_price_list-hidden",
					"Purchase Order-scan_barcode-hidden",
					"Purchase Order-is_subcontracted-hidden",
					"Purchase Receipt-buying_price_list-hidden",
					"Purchase Receipt-scan_barcode-hidden",
					"Purchase Receipt-is_subcontracted-hidden",
					"Purchase Invoice-buying_price_list-hidden",
					"Purchase Invoice-scan_barcode-hidden",
					"Purchase Invoice-is_subcontracted-hidden",
					"Supplier Quotation-ignore_pricing_rule-hidden",
					"Purchase Order-ignore_pricing_rule-hidden",
					"Purchase Receipt-ignore_pricing_rule-hidden",
					"Purchase Invoice-ignore_pricing_rule-hidden",
					*[
						name
						for dt, tanggal in _KOLOM_TANGGAL_ITEM.items()
						for name in (
							f"{dt}-{tanggal}-in_list_view",
							f"{dt}-item_name-in_list_view",
							f"{dt}-item_name-columns",
						)
					],
					*[f"{dt}-{f}-{prop}" for dt, f, prop in _KOLOM_ITEM_PENJUALAN],
					*[
						f"{dt}-{f}-hidden"
						for hidden in (_HIDDEN_ITEM_PEMBELIAN, _HIDDEN_ITEM_PENJUALAN)
						for dt, fields in hidden.items()
						for f in fields
					],
					# Selling: sembunyikan Price List (wajib, tetap terisi default Selling Settings), Scan Barcode,
					# Ignore Pricing Rule; Is Subcontracted hanya ada di Sales Order.
					# Price List wajib, jadi butuh default agar boleh hidden. Tanpa ini setiap validasi ulang doctype di
					# luar migrate (Customize Form, Custom Field baru, Workflow) gagal "hidden and mandatory".
					"Quotation-selling_price_list-default",
					"Sales Order-selling_price_list-default",
					"Delivery Note-selling_price_list-default",
					"Sales Invoice-selling_price_list-default",
					"Quotation-selling_price_list-hidden",
					"Quotation-scan_barcode-hidden",
					"Quotation-ignore_pricing_rule-hidden",
					"Sales Order-selling_price_list-hidden",
					"Sales Order-scan_barcode-hidden",
					"Sales Order-is_subcontracted-hidden",
					"Sales Order-ignore_pricing_rule-hidden",
					"Delivery Note-selling_price_list-hidden",
					"Delivery Note-scan_barcode-hidden",
					"Delivery Note-ignore_pricing_rule-hidden",
					"Sales Invoice-selling_price_list-hidden",
					"Sales Invoice-scan_barcode-hidden",
					# Penjualan CNG tidak lewat kasir: Include Payment (POS) disembunyikan.
					"Sales Invoice-is_pos-hidden",
					"Sales Invoice-ignore_pricing_rule-hidden",
					# Order Type selalu Sales (default bawaan). Maintenance menghilangkan tombol Create → Delivery Note,
					# Shopping Cart untuk webshop; keduanya tidak dipakai CNG.
					"Quotation-order_type-hidden",
					"Sales Order-order_type-hidden",
					# Label section "Currency and Price List" -> "Currency" (Price List sudah disembunyikan).
					"Supplier Quotation-currency_and_price_list-label",
					"Purchase Order-currency_and_price_list-label",
					"Purchase Receipt-currency_and_price_list-label",
					"Purchase Invoice-currency_and_price_list-label",
					"Quotation-currency_and_price_list-label",
					"Sales Order-currency_and_price_list-label",
					"Delivery Note-currency_and_price_list-label",
					"Sales Invoice-currency_and_price_list-label",
					# Accounts: seluruh tab Tax di form Item disembunyikan. Pajak hanya diatur di level transaksi
					# (template di invoice) dan PPh di master Supplier/Customer, bukan per item.
					"Item-item_tax_section_break-hidden",
					"Item-taxes-hidden",
					# Stock: Putaway Rule tidak dipakai (satu gudang per tahap), checkbox-nya disembunyikan.
					"Purchase Receipt-apply_putaway_rule-hidden",
					"Stock Entry-apply_putaway_rule-hidden",
					# Print: Sales Order, Delivery Note dan Sales Invoice memakai format dokumen ekspor CNG (Sales Order
					# Confirmation, Packing List, Invoice); pembelian, pembayaran dan jurnal dicetak bersama bukti jurnalnya
					# (print format di cng_custom/print_format). Nama mengikuti property setter bawaan ERPNext ("-main-"),
					# jadi fixture menimpa nilai Classic.
					"Sales Order-main-default_print_format",
					"Sales Invoice-main-default_print_format",
					"Purchase Invoice-main-default_print_format",
					"Delivery Note-main-default_print_format",
					"Purchase Receipt-main-default_print_format",
					"Payment Entry-main-default_print_format",
					"Journal Entry-main-default_print_format",
					# Penomoran: Item Code boleh dikosongkan (nomor otomatis), Item Name wajib; seri dokumen
					# SO/SI/DO/PO/PR/PI <KODE>.<TAHUN>.<BULAN>.####, lainnya <AWALAN>-<BULAN>-<TAHUN>-####
					# (lihat overrides/penomoran.py).
					"Item-item_code-reqd",
					"Item-item_code-description",
					"Item-item_name-reqd",
					*[f"{dt}-naming_series-options" for dt in _SERI],
					# Accounts: Cheque/Reference No dan Date di Payment Entry dan Reference Number/Date di Journal Entry
					# (Bank Entry) tidak wajib (lihat overrides/payment_entry.py dan overrides/journal_entry.py).
					"Payment Entry-reference_no-mandatory_depends_on",
					"Payment Entry-reference_date-mandatory_depends_on",
					# Accounts: bagian Reference (Get Outstanding Invoices/Orders) tampil begitu Party dan kedua akun
					# terisi, tanpa menunggu Paid/Received Amount. Bila Paid Amount masih kosong, ERPNext mengisinya
					# dengan total sisa invoice yang diambil.
					"Payment Entry-section_break_14-depends_on",
					"Journal Entry-cheque_no-mandatory_depends_on",
					"Journal Entry-cheque_date-mandatory_depends_on",
					# Payment Request: email ke customer tidak dipakai (lihat overrides/payment_request.py), jadi
					# section penerima/pesan email dan payment gateway (hanya tampil untuk Inward) disembunyikan.
					"Payment Request-recipient_and_message-hidden",
					"Payment Request-section_break_10-hidden",
					"Payment Request-section_break_7-hidden",
				],
			]
		],
	},
	{"dt": "Stock Entry Type", "filters": [["name", "in", ["Crushing"]]]},
	# Sidebar (layer site, bukan per user): Home di setiap module dan menu Accounts
	# yang tidak dipakai disembunyikan. Satu dokumen per module, nama "cng-custom-<module>".
	{"dt": "Custom Sidebar", "filters": [["user", "is", "not set"]]},
	# Ikon SVG sidebar CNG (desain sendiri, sumber: doc/Icon/Ikon Sidebar CNG.zip). Dipakai oleh
	# header_icon dan icon pada layer Custom Sidebar di atas (modul Accounts/Selling/Buying/Stock/Assets).
	{"dt": "Custom Icon", "filters": [["icon_name", "like", "cng-%"]]},
]

# Dropdown Entry Type di Journal Entry dan Stock Entry Type di Stock Entry hanya menampilkan tipe yang dipakai
# (kecuali Administrator).
doctype_js = {
	"Journal Entry": "public/js/journal_entry.js",
	"Stock Entry": "public/js/stock_entry.js",
	"Payment Entry": "public/js/payment_entry.js",
	"Payment Request": "public/js/payment_request.js",
	# Default Required By / Delivery Date = tanggal transaksi + 7 hari (cadangan server: overrides/tanggal_default.py).
	"Purchase Order": "public/js/tanggal_default.js",
	# Info Purchase Deposit supplier yang masih terbuka (bisa dipotong ke invoice ini).
	"Purchase Invoice": "public/js/purchase_deposit_pi.js",
	# Tombol Create / Get Items From → Pick List / Packing Slip disembunyikan (keduanya tidak dipakai CNG).
	# Company Bank Account (cng_rekening_bank): default dari Customer, dicetak di Bank Detail SO dan Invoice.
	"Sales Order": [
		"public/js/tanggal_default.js",
		"public/js/sembunyi_pick_packing.js",
		"public/js/rekening_bank.js",
	],
	"Sales Invoice": "public/js/rekening_bank.js",
	"Delivery Note": "public/js/sembunyi_pick_packing.js",
	"Material Request": "public/js/sembunyi_pick_packing.js",
	# Tombol View → Statement of Account: pilih periode, langsung cetak rekening koran party (General Ledger).
	"Customer": "public/js/statement_of_account.js",
	"Supplier": "public/js/statement_of_account.js",
}

# Dashboard (Connections) Purchase Order dan Supplier: dokumen Purchase Deposit.
override_doctype_dashboards = {
	"Purchase Order": "cng_custom.overrides.purchase_deposit.dashboard_purchase_order",
	"Supplier": "cng_custom.overrides.purchase_deposit.dashboard_supplier",
}

override_doctype_class = {
	"Payment Entry": "cng_custom.overrides.payment_entry.CNGPaymentEntry",
	"Journal Entry": "cng_custom.overrides.journal_entry.CNGJournalEntry",
	"Payment Request": "cng_custom.overrides.payment_request.CNGPaymentRequest",
}

# Letter Head CNG (kop seragam). Site baru: setup wizard membuat letter head generik setelah install, jadi
# initial_config (step_kop) memasangnya lagi; site lama lewat patch pasang_letter_head_cng.
after_install = "cng_custom.setup.kop.pasang"
# Keterangan kontainer di print format bawaan ERPNext Purchase Invoice Classic, dipasang lagi setiap migrate.
# Print format default laporan General Ledger = General Ledger CNG (daftar jurnal per voucher).
after_migrate = [
	"cng_custom.setup.keterangan_kontainer.pasang",
	"cng_custom.setup.ikon_sidebar.pasang",
	"cng_custom.setup.print_laporan.pasang",
]

doc_events = {
	"Stock Entry": {
		"before_validate": "cng_custom.overrides.stock_entry.before_validate",
		"validate": "cng_custom.overrides.stock_entry.validate",
	},
	# Detail kontainer ekspor: SI dari DN menyalin kontainer DN; satu kontainer boleh berisi beberapa barang
	# (beberapa baris, segel/VGM disamakan); barang wajib bila dokumen multi-barang; peringatan bila berat tidak cocok.
	"Delivery Note": {
		"before_validate": "cng_custom.overrides.kontainer.before_validate",
		"validate": "cng_custom.overrides.kontainer.validate",
		"before_update_after_submit": "cng_custom.overrides.kontainer.before_update_after_submit",
	},
	"Sales Invoice": {
		"before_validate": "cng_custom.overrides.kontainer.before_validate",
		"validate": "cng_custom.overrides.kontainer.validate",
		"before_update_after_submit": "cng_custom.overrides.kontainer.before_update_after_submit",
	},
	# Penerimaan kontainer (impor/beli): hanya No. Kontainer dan No. Segel, dirapikan seperti di DN; PI dari PR
	# membawa kontainer PR, retur dimulai kosong.
	"Purchase Receipt": {
		"before_validate": "cng_custom.overrides.kontainer.penerimaan",
		"before_update_after_submit": "cng_custom.overrides.kontainer.penerimaan",
	},
	"Purchase Invoice": {
		"before_validate": "cng_custom.overrides.kontainer.penerimaan",
		"before_update_after_submit": "cng_custom.overrides.kontainer.penerimaan",
	},
}

# Purchase Deposit: jurnal buatannya boleh dibatalkan dari Journal Entry, dokumen depositnya menyesuaikan.
doc_events["Journal Entry"] = {
	"before_cancel": "cng_custom.overrides.purchase_deposit.je_before_cancel",
	"on_cancel": "cng_custom.overrides.purchase_deposit.je_on_cancel",
}

# Penomoran: Item Code otomatis bila dikosongkan; seri dokumen per bulan dari tanggal dokumen (token BLN, THN, PERIODE, RTR).
doc_events["Item"] = {
	"before_insert": "cng_custom.overrides.penomoran.item_before_insert",
	# Item Name dirapikan (kode jenis plastik tetap di depan) dan tidak boleh sama dengan item lain; ID tetap Item Code.
	"before_validate": "cng_custom.overrides.item.before_validate",
	"validate": "cng_custom.overrides.item.validate",
}
# Customer/Supplier Name dirapikan (Title Case bila diketik huruf besar semua, awalan "PT." → "PT") sebelum menjadi ID.
for _dt in ("Customer", "Supplier"):
	doc_events[_dt] = {
		"before_insert": "cng_custom.overrides.nama_pihak.before_insert",
		"validate": "cng_custom.overrides.nama_pihak.validate",
	}
# Pembelian: gudang baris barang non-stok (bukan aset) dikosongkan.
for _dt in _PEMBELIAN:
	doc_events.setdefault(_dt, {})["validate"] = "cng_custom.overrides.pembelian.validate"
for _dt in _SERI:
	doc_events.setdefault(_dt, {})["before_insert"] = "cng_custom.overrides.penomoran.pilih_seri"
for _dt in ("Purchase Order", "Sales Order"):
	doc_events.setdefault(_dt, {})["before_validate"] = "cng_custom.overrides.tanggal_default.before_validate"

# Company Bank Account (cng_rekening_bank): default bila kosong + cek rekening perusahaan aktif milik company dokumen.
# DN hanya pembawa nilai SO → SI. Ditambahkan ke hook yang sudah ada (kontainer, tanggal_default), bukan menimpa.
for _dt in ("Sales Order", "Delivery Note", "Sales Invoice"):
	_ev = doc_events.setdefault(_dt, {})
	for _event in ("before_validate", "validate", "before_update_after_submit"):
		_ada = _ev.get(_event) or []
		_ev[_event] = ([_ada] if isinstance(_ada, str) else _ada) + [f"cng_custom.overrides.rekening_bank.{_event}"]

# Approval: Submit/Cancel 8 dokumen hanya lewat aksi workflow (Approve / Cancel), lihat setup/approval.py.
for _dt in (
	"Sales Order",
	"Delivery Note",
	"Sales Invoice",
	"Purchase Order",
	"Purchase Receipt",
	"Purchase Invoice",
	"Stock Entry",
	"Purchase Deposit",
):
	_ev = doc_events.setdefault(_dt, {})
	for _event in ("before_submit", "before_cancel"):
		_ada = _ev.get(_event) or []
		_ev[_event] = ([_ada] if isinstance(_ada, str) else _ada) + [f"cng_custom.overrides.approval.{_event}"]

# Notifikasi approval: pop-up di layar penyetuju saat Notification Log bertipe Approval dibuat.
doc_events["Notification Log"] = {"after_insert": "cng_custom.overrides.approval.notifikasi_popup"}
# ikon_gradien.js: gradien ikon sidebar CNG (Custom Icon cng-*) agar tampil walau sprite display:none.
app_include_js = ["/assets/cng_custom/js/approval_popup.js", "/assets/cng_custom/js/ikon_gradien.js"]
# Tipe Approval tidak dikirim lagi lewat email oleh Notification Log (email, bila nanti dipakai, diatur aturan Notification).
notification_skip_email_types = ["Approval"]

naming_series_variables = {
	"BLN": "cng_custom.overrides.penomoran.bulan",
	"THN": "cng_custom.overrides.penomoran.tahun",
	"PERIODE": "cng_custom.overrides.penomoran.periode",
	"RTR": "cng_custom.overrides.penomoran.retur",
}

# Kurs harian valas→IDR: kurs tengah Kurs Transaksi BI ke Currency Exchange. 08:15 WIB setelah BI terbit (08:00),
# 13:15 WIB sebagai susulan; setiap jalan mengisi hari yang terlewat dalam 10 hari terakhir.
scheduler_events = {
	"cron": {
		"15 8,13 * * *": ["cng_custom.kurs_harian.ambil_harian"],
	},
}
