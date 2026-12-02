"""Letter Head "CNG": kop seragam untuk semua print format CNG.

Isi letter head hanya meng-include SVG kop dari app (templates/print_formats/kop_cng.svg), jadi kop ikut ter-deploy
bersama app dan tidak perlu dimuat dari web server saat PDF dibuat. Kop bisa tetap diganti dari UI dengan mengubah
isi record Letter Head ini.
"""

import frappe

NAMA = "CNG"
LETTER_HEAD_LAMA = ("Company Letterhead", "Company Letterhead - Grey")
ISI = """<div class="cng-kop">{% include "cng_custom/templates/print_formats/kop_cng.svg" %}</div>
<style>
	.cng-kop svg { display: block; width: 100%; height: auto; }
</style>"""


def pasang():
	"""Buat/aktifkan Letter Head CNG sebagai default, nonaktifkan letter head generik, dan pindahkan dokumen lama."""
	if not frappe.db.exists("Letter Head", NAMA):
		frappe.get_doc(
			{"doctype": "Letter Head", "letter_head_name": NAMA, "source": "HTML", "content": ISI, "footer_source": "HTML"}
		).insert(ignore_permissions=True)

	lh = frappe.get_doc("Letter Head", NAMA)
	lh.disabled = 0
	lh.is_default = 1
	lh.save(ignore_permissions=True)

	for company in frappe.get_all("Company", pluck="name"):
		frappe.db.set_value("Company", company, "default_letter_head", NAMA, update_modified=False)

	lama = [n for n in LETTER_HEAD_LAMA if frappe.db.exists("Letter Head", n)]
	for name in lama:
		frappe.db.set_value("Letter Head", name, {"is_default": 0, "disabled": 1}, update_modified=False)

	if lama:
		pindahkan_dokumen(lama)


def pindahkan_dokumen(lama):
	"""Dokumen yang tersimpan dengan letter head generik dicetak ulang dengan kop CNG."""
	for dt in frappe.get_all(
		"DocField", filters={"fieldname": "letter_head", "fieldtype": "Link", "options": "Letter Head"}, pluck="parent"
	):
		meta = frappe.get_meta(dt)
		if meta.issingle or meta.istable or meta.is_virtual or not frappe.db.table_exists(dt):
			continue
		frappe.db.sql(
			f"update `tab{dt}` set letter_head = %s where letter_head in %s",  # noqa: S608 - nama doctype dari meta
			(NAMA, tuple(lama)),
		)
