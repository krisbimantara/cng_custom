"""Rapikan Item Name item yang sudah ada (keputusan 18 Des 2026), aturan di overrides/item.py.

"PP Plastic scrap BENING" → "PP Plastic Scrap Bening"; kode jenis plastik tetap di depan. Disimpan lewat
doc.save() supaya Description yang diawali Item Name dan item_name di Item Price ikut berubah. Item yang gagal
disimpan (mis. nama hasil perapian ternyata ganda) dilewati dan dilaporkan. ID (Item Code) tidak berubah.

Idempotent: item yang sudah rapi dilewati. Pratinjau tanpa menyimpan:
	bench --site <site> execute cng_custom.patches.rapikan_item_name.pratinjau
"""

import frappe

from cng_custom.overrides.item import rapikan_item_name


def _usulan():
	for it in frappe.get_all(
		"Item", fields=["name", "item_name", "cng_jenis_plastik"], order_by="item_group, name"
	):
		baru = rapikan_item_name(it.item_name, it.cng_jenis_plastik)
		if baru != it.item_name:
			yield it.name, it.item_name, baru


def pratinjau():
	usulan = list(_usulan())
	for code, lama, baru in usulan:
		print(f"{code}\t{lama}\t=> {baru}")
	print(f"{len(usulan)} item akan dirapikan")


def execute():
	diubah, gagal = 0, []
	for code, lama, baru in _usulan():
		frappe.db.savepoint("rapikan_item_name")
		try:
			doc = frappe.get_doc("Item", code)
			doc.item_name = baru
			doc.save(ignore_permissions=True)
			diubah += 1
		except Exception as e:
			frappe.db.rollback(save_point="rapikan_item_name")
			gagal.append(f"{code} {lama!r} → {baru!r}: {frappe.utils.strip_html(str(e))}")
	print(f"Item: {diubah} Item Name dirapikan, {len(gagal)} dilewati")
	for g in gagal:
		print(f"  DILEWATI: {g}")
