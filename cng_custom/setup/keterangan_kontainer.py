"""Keterangan kontainer (NO KONTAINER / SEGEL) di print format bawaan ERPNext Purchase Invoice Classic.

Format itu milik ERPNext (module Accounts), jadi filenya tidak diubah. Setiap migrate (after_migrate), section
Keterangan disalin dari print format cng_custom "Purchase Receipt Classic" ke format_data-nya, tepat setelah
In Words. Bila ERPNext memperbarui Purchase Invoice Classic, sync ERPNext menimpa format_data lebih dulu lalu
hook ini memasang lagi section-nya. Kolom modified tidak diubah, supaya sync ERPNext tetap membandingkan dengan
file aslinya. Idempoten: section lama (fieldname sama) dibuang dulu sebelum dipasang.
"""

import json

import frappe

SUMBER = ("cng_custom", "cng_custom", "print_format", "purchase_receipt_classic", "purchase_receipt_classic.json")
TUJUAN = ("Purchase Invoice Classic",)
FIELD_KETERANGAN = "custom_html_cngKntnr"


def punya_field(section, fieldname):
	return any(f.get("fieldname") == fieldname for c in section.get("columns", []) for f in c.get("fields", []))


def section_keterangan():
	with open(frappe.get_app_path(*SUMBER)) as f:
		format_data = json.loads(json.load(f)["format_data"])
	return next(s for s in format_data["sections"] if punya_field(s, FIELD_KETERANGAN))


def pasang():
	section = section_keterangan()
	for name in TUJUAN:
		lama = frappe.db.get_value("Print Format", name, "format_data")
		if not lama:
			continue
		format_data = json.loads(lama)
		sections = [s for s in format_data["sections"] if not punya_field(s, FIELD_KETERANGAN)]
		posisi = next((i + 1 for i, s in enumerate(sections) if punya_field(s, "in_words")), len(sections))
		sections.insert(posisi, section)
		format_data["sections"] = sections
		baru = json.dumps(format_data, ensure_ascii=False)
		if json.loads(baru) != json.loads(lama):
			frappe.db.set_value("Print Format", name, "format_data", baru, update_modified=False)
			frappe.clear_document_cache("Print Format", name)
