"""Stock Entry doc_events for cng_custom (Crushing: one lot in, flakes + residue out)."""

from collections import defaultdict

import frappe
from frappe.utils import flt

CRUSHING = "Crushing"


def before_validate(doc, method=None):
	mark_residue_as_scrap(doc)


def validate(doc, method=None):
	set_susut(doc)


def on_submit(doc, method=None):
	set_lot_induk_from_crushing(doc)


def is_crushing(doc):
	return doc.purpose == "Repack" and doc.stock_entry_type == CRUSHING


def source_rows(doc):
	return [d for d in doc.items if d.s_warehouse and not d.t_warehouse]


def target_rows(doc):
	return [d for d in doc.items if d.t_warehouse and not d.s_warehouse]


def mark_residue_as_scrap(doc):
	"""Repack residue rows become Scrap, so the product is the only finished item.

	Must run before ERPNext's own validate: `mark_finished_and_secondary_items()` decides
	`is_finished_item` from `secondary_item_type`, and with more than one finished item
	`validate_repack_entry()` demands a manual basic rate on every finished row. A row the
	user already typed is left alone.

	A bom-less Scrap row is valued at the item's last valuation rate in the warehouse; a new
	residue item has none, and ERPNext rejects the entry unless the row allows a zero rate.
	"""
	if doc.purpose != "Repack":
		return

	for d in target_rows(doc):
		if d.secondary_item_type or not d.item_code:
			continue
		if frappe.get_cached_value("Item", d.item_code, "cng_jenis_output") != "Residu":
			continue
		d.secondary_item_type = "Scrap"
		d.is_finished_item = 0
		d.allow_zero_valuation_rate = 1


def set_susut(doc):
	"""Shrinkage of a Crushing entry: input qty - output qty (rows already recomputed by ERPNext)."""
	if not is_crushing(doc):
		doc.cng_qty_susut = 0
		doc.cng_persen_susut = 0
		return

	qty_input = sum(flt(d.transfer_qty) for d in source_rows(doc))
	qty_output = sum(flt(d.transfer_qty) for d in target_rows(doc))
	doc.cng_qty_susut = flt(qty_input - qty_output, doc.precision("cng_qty_susut"))
	doc.cng_persen_susut = (
		flt(doc.cng_qty_susut / qty_input * 100, doc.precision("cng_persen_susut")) if qty_input else 0
	)


def set_lot_induk_from_crushing(doc):
	"""Link every output batch without a parent lot to the largest consumed batch."""
	if not is_crushing(doc):
		return

	consumed = defaultdict(float)
	for d in source_rows(doc):
		for batch_no, qty in get_row_batches(d):
			consumed[batch_no] += abs(flt(qty))
	if not consumed:
		return

	parent = max(consumed, key=consumed.get)

	for d in target_rows(doc):
		for batch_no, _qty in get_row_batches(d):
			if batch_no == parent or frappe.db.get_value("Batch", batch_no, "cng_lot_induk"):
				continue
			# Derived genealogy link set automatically on submit; the submitting user may not
			# hold write permission on Batch, and Batch.validate has nothing to re-check here.
			frappe.db.set_value("Batch", batch_no, "cng_lot_induk", parent)


def get_row_batches(row):
	"""[(batch_no, qty)] of a stock row, from the batch field or its Serial and Batch Bundle."""
	if row.get("batch_no"):
		return [(row.batch_no, flt(row.transfer_qty))]
	if row.get("serial_and_batch_bundle"):
		return [
			(e.batch_no, flt(e.qty))
			for e in frappe.get_all(
				"Serial and Batch Entry",
				filters={"parent": row.serial_and_batch_bundle},
				fields=["batch_no", "qty"],
			)
			if e.batch_no
		]
	return []
