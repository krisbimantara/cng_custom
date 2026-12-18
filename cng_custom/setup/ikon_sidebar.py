"""Ikon modul CNG di dock (rail kiri) dan header sidebar.

Ikon SVG-nya sendiri (Custom Icon "cng-*") dan ikon item sidebar dibawa fixture (custom_icon.json dan
layer Custom Sidebar). Ikon header modul berbeda: desk v16 mengambil ikon header dari baris dock app
ERPNext, bukan dari header_icon sidebar (frappe/ui/sidebar/sidebar.js, get_module_icon). Dock site
layer bernama hash, jadi tidak cocok untuk fixture; hook ini memasangnya lewat save_site_dock.

Susunan dock yang sedang berlaku (app + site layer, termasuk yang disembunyikan) dipertahankan; hanya
ikon kelima modul yang diganti. Idempoten: bila ikon sudah benar, tidak menyimpan apa pun.
"""

import frappe

APP = "erpnext"
IKON_MODUL = {
	"Accounts": "cng-modul-accounts",
	"Selling": "cng-modul-selling",
	"Buying": "cng-modul-buying",
	"Stock": "cng-modul-stock",
	"Assets": "cng-modul-assets",
}


def pasang():
	from frappe.desk.doctype.dock.dock import resolve_app_dock, save_site_dock

	if not frappe.db.exists("Dock", {"app": APP, "standard": 1}):
		return
	if not frappe.db.exists("Custom Icon", next(iter(IKON_MODUL.values()))):
		# fixture Custom Icon belum masuk; jangan pasang ikon yang belum ada
		return

	rail = resolve_app_dock(APP, upto="site", gated=False)
	if all(
		e.get("icon") == IKON_MODUL[e.get("link_to")]
		for e in rail
		if e.get("link_type") == "Sidebar" and e.get("link_to") in IKON_MODUL
	):
		return

	items = []
	for e in rail:
		row = {k: e.get(k) for k in ("link_type", "link_to", "url", "icon", "title", "hidden")}
		if e.get("link_type") == "Sidebar" and e.get("link_to") in IKON_MODUL:
			row["icon"] = IKON_MODUL[e["link_to"]]
		items.append(row)

	save_site_dock(APP, items)
