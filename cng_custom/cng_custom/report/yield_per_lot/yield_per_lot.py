# Copyright (c) 2026, CNG and contributors
# For license information, please see license.txt

"""Yield per Lot.

For each root lot (Batch without cng_lot_induk) the genealogy is collected through
cng_lot_induk. Every submitted Repack Stock Entry consuming a batch of that genealogy
(read from its source rows: batch field or Serial and Batch Bundle) is a process stage.
Outputs are classified by Item.cng_jenis_output.

When one entry consumes batches of several root lots ("Lot Campur"), each root lot gets
the share of input qty, output qty and value proportional to the batch qty it put in.
"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt, getdate

STAGE_PURPOSES = ("Repack",)
RECEIPT_VOUCHERS = ("Purchase Receipt", "Purchase Invoice", "Stock Reconciliation")
RECEIPT_SE_PURPOSES = ("Material Receipt", "Repack")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.company:
		frappe.throw(_("Perusahaan wajib diisi."))
	for key in ("from_date", "to_date"):
		if filters.get(key):
			filters[key] = getdate(filters[key])
	if filters.from_date and filters.to_date and filters.from_date > filters.to_date:
		frappe.throw(_("Dari Tanggal tidak boleh setelah Sampai Tanggal."))

	return get_columns(), get_data(filters)


def get_columns():
	cur = {"options": "currency"}
	return [
		{"fieldname": "lot_akar", "label": _("Lot Akar"), "fieldtype": "Link", "options": "Batch", "width": 130},
		{"fieldname": "tahap", "label": _("Tahap"), "fieldtype": "Data", "width": 140},
		{"fieldname": "posting_date", "label": _("Tanggal"), "fieldtype": "Date", "width": 95},
		{
			"fieldname": "stock_entry",
			"label": _("Stock Entry"),
			"fieldtype": "Link",
			"options": "Stock Entry",
			"width": 150,
		},
		{"fieldname": "batch_input", "label": _("Batch Input"), "fieldtype": "Data", "width": 140},
		{"fieldname": "lot_campur", "label": _("Lot Campur"), "fieldtype": "Data", "width": 90},
		{"fieldname": "item_input", "label": _("Item Input"), "fieldtype": "Data", "width": 160},
		{"fieldname": "qty_input", "label": _("Qty Input"), "fieldtype": "Float", "width": 100},
		{"fieldname": "qty_produk", "label": _("Qty Produk"), "fieldtype": "Float", "width": 100},
		{"fieldname": "qty_residu", "label": _("Qty Residu"), "fieldtype": "Float", "width": 100},
		{"fieldname": "qty_susut", "label": _("Qty Susut"), "fieldtype": "Float", "width": 100},
		{"fieldname": "persen_produk", "label": _("% Produk"), "fieldtype": "Percent", "width": 85},
		{"fieldname": "persen_residu", "label": _("% Residu"), "fieldtype": "Percent", "width": 85},
		{"fieldname": "persen_susut", "label": _("% Susut"), "fieldtype": "Percent", "width": 85},
		{"fieldname": "nilai_input", "label": _("Nilai Input"), "fieldtype": "Currency", "width": 140, **cur},
		{"fieldname": "nilai_produk", "label": _("Nilai Produk"), "fieldtype": "Currency", "width": 140, **cur},
		{
			"fieldname": "hpp_per_kg",
			"label": _("Harga Pokok per Kg Produk"),
			"fieldtype": "Currency",
			"width": 140,
			**cur,
		},
		{
			"fieldname": "item_produk_akhir",
			"label": _("Item Produk Akhir"),
			"fieldtype": "Link",
			"options": "Item",
			"width": 170,
		},
		{"fieldname": "yield_berantai", "label": _("Yield Berantai"), "fieldtype": "Percent", "width": 100},
		{"fieldname": "currency", "label": _("Mata Uang"), "fieldtype": "Link", "options": "Currency", "hidden": 1},
	]


# --------------------------------------------------------------------------- data


def get_data(filters):
	currency = frappe.get_cached_value("Company", filters.company, "default_currency")

	if filters.lot:
		roots = [filters.lot]
	else:
		roots = find_roots_with_stages(filters)

	data = []
	for root in roots:
		genealogy = get_genealogy(root)
		stages = get_stages(genealogy, filters.company)
		visible = [s for s in stages if in_date_range(s.posting_date, filters)]
		if not visible and not filters.lot:
			continue

		for s in visible:
			data.append(stage_row(root, s, currency))
		data.extend(summary_rows(root, stages, currency))
		data.append({})  # spacer between roots

	if data and not data[-1]:
		data.pop()
	return data


def in_date_range(posting_date, filters):
	d = getdate(posting_date)
	if filters.from_date and d < filters.from_date:
		return False
	if filters.to_date and d > filters.to_date:
		return False
	return True


def find_roots_with_stages(filters):
	"""Root lots whose genealogy has a stage within the date range."""
	se = frappe.qb.DocType("Stock Entry")
	query = (
		frappe.qb.from_(se)
		.select(se.name)
		.where(
			(se.docstatus == 1) & (se.company == filters.company) & (se.purpose.isin(STAGE_PURPOSES))
		)
	)
	if filters.from_date:
		query = query.where(se.posting_date >= filters.from_date)
	if filters.to_date:
		query = query.where(se.posting_date <= filters.to_date)
	entries = [r[0] for r in query.run()]
	if not entries:
		return []

	source_batches = set()
	for rows in get_entry_rows(entries).values():
		for r in rows:
			if r.s_warehouse and not r.t_warehouse:
				source_batches.update(b for b, _q in r.batches)

	roots = {get_root(b) for b in source_batches}
	return sorted(roots)


def get_root(batch_no):
	seen = set()
	while batch_no and batch_no not in seen:
		seen.add(batch_no)
		parent = frappe.db.get_value("Batch", batch_no, "cng_lot_induk")
		if not parent:
			return batch_no
		batch_no = parent
	return batch_no


def get_genealogy(root):
	"""Root and all descendants through cng_lot_induk."""
	result, frontier = [root], [root]
	seen = {root}
	while frontier:
		children = frappe.get_all("Batch", filters={"cng_lot_induk": ("in", frontier)}, pluck="name")
		frontier = [c for c in children if c not in seen]
		seen.update(frontier)
		result.extend(frontier)
	return result


def get_stages(genealogy, company):
	"""Submitted Repack entries consuming a genealogy batch, oldest first."""
	entries = entries_consuming(genealogy)
	if not entries:
		return []

	headers = frappe.get_all(
		"Stock Entry",
		filters={
			"name": ("in", entries),
			"docstatus": 1,
			"company": company,
			"purpose": ("in", STAGE_PURPOSES),
		},
		fields=[
			"name",
			"purpose",
			"stock_entry_type",
			"posting_date",
			"posting_time",
			"total_additional_costs",
		],
		order_by="posting_date asc, posting_time asc, creation asc",
	)
	rows_by_entry = get_entry_rows([h.name for h in headers])
	in_genealogy = set(genealogy)

	stages = []
	for h in headers:
		rows = rows_by_entry.get(h.name, [])
		stages.append(build_stage(h, rows, in_genealogy))
	return stages


def entries_consuming(batches):
	"""Stock Entry names with an outgoing row of one of `batches` (batch field or bundle)."""
	sed = frappe.qb.DocType("Stock Entry Detail")
	direct = (
		frappe.qb.from_(sed)
		.select(sed.parent)
		.distinct()
		.where((sed.batch_no.isin(batches)) & (sed.s_warehouse.isnotnull()) & (sed.s_warehouse != ""))
		.run()
	)

	sbb = frappe.qb.DocType("Serial and Batch Bundle")
	sbe = frappe.qb.DocType("Serial and Batch Entry")
	via_bundle = (
		frappe.qb.from_(sbb)
		.join(sbe)
		.on(sbe.parent == sbb.name)
		.select(sbb.voucher_no)
		.distinct()
		.where(
			(sbb.voucher_type == "Stock Entry")
			& (sbb.type_of_transaction == "Outward")
			& (sbb.docstatus == 1)
			& (sbb.is_cancelled == 0)
			& (sbe.batch_no.isin(batches))
		)
		.run()
	)
	return list({r[0] for r in direct} | {r[0] for r in via_bundle})


def get_entry_rows(entries):
	"""{stock_entry: [row]} with resolved `batches` [(batch_no, qty)] and item output type."""
	if not entries:
		return {}

	rows = frappe.get_all(
		"Stock Entry Detail",
		filters={"parent": ("in", entries)},
		fields=[
			"name",
			"parent",
			"idx",
			"item_code",
			"s_warehouse",
			"t_warehouse",
			"transfer_qty",
			"basic_amount",
			"amount",
			"batch_no",
			"serial_and_batch_bundle",
		],
		order_by="parent asc, idx asc",
	)

	bundles = [r.serial_and_batch_bundle for r in rows if not r.batch_no and r.serial_and_batch_bundle]
	bundle_batches = defaultdict(list)
	if bundles:
		for e in frappe.get_all(
			"Serial and Batch Entry",
			filters={"parent": ("in", bundles)},
			fields=["parent", "batch_no", "qty"],
		):
			if e.batch_no:
				bundle_batches[e.parent].append((e.batch_no, abs(flt(e.qty))))

	jenis = {}
	result = defaultdict(list)
	for r in rows:
		if r.batch_no:
			r.batches = [(r.batch_no, flt(r.transfer_qty))]
		else:
			r.batches = bundle_batches.get(r.serial_and_batch_bundle, [])
		if r.item_code not in jenis:
			jenis[r.item_code] = frappe.get_cached_value("Item", r.item_code, "cng_jenis_output")
		r.jenis_output = jenis[r.item_code]
		result[r.parent].append(r)
	return result


def build_stage(header, rows, in_genealogy):
	source = [r for r in rows if r.s_warehouse and not r.t_warehouse]
	output = [r for r in rows if r.t_warehouse and not r.s_warehouse]

	produk, residu = [], []
	for r in output:
		(residu if r.jenis_output == "Residu" else produk).append(r)

	# share of this genealogy in the batch qty consumed by the entry (1 unless lots are mixed)
	source_batches = [(b, flt(q)) for r in source for b, q in r.batches]
	qty_batched = sum(q for _b, q in source_batches)
	qty_own = sum(q for b, q in source_batches if b in in_genealogy)
	share = qty_own / qty_batched if qty_batched else 1.0
	lot_campur = any(b not in in_genealogy for b, _q in source_batches)

	qty_input = sum(flt(r.transfer_qty) for r in source) * share
	qty_produk = sum(flt(r.transfer_qty) for r in produk) * share
	qty_residu = sum(flt(r.transfer_qty) for r in residu) * share
	qty_susut = qty_input - qty_produk - qty_residu

	input_batches = []
	for r in source:
		for b, _q in r.batches:
			if b in in_genealogy and b not in input_batches:
				input_batches.append(b)
	input_items = []
	for r in source:
		if r.item_code not in input_items:
			input_items.append(r.item_code)

	nilai_input = (sum(flt(r.amount) for r in source) + flt(header.total_additional_costs)) * share
	nilai_produk = sum(flt(r.amount) for r in produk) * share

	product_batches = defaultdict(float)
	for r in produk:
		for b, q in r.batches:
			product_batches[(b, r.item_code)] += flt(q) * share

	consumed = set()
	for r in source:
		consumed.update(b for b, _q in r.batches)

	return frappe._dict(
		name=header.name,
		purpose=header.purpose,
		tahap=header.stock_entry_type or header.purpose,
		posting_date=header.posting_date,
		input_batches=input_batches,
		lot_campur=lot_campur,
		input_items=input_items,
		qty_input=qty_input,
		qty_produk=qty_produk,
		qty_residu=qty_residu,
		qty_susut=qty_susut,
		nilai_input=nilai_input,
		nilai_produk=nilai_produk,
		product_batches=product_batches,
		consumed=consumed,
	)


def pct(part, whole):
	return flt(flt(part) / flt(whole) * 100, 2) if flt(whole) else 0.0


def stage_row(root, s, currency):
	return {
		"lot_akar": root,
		"tahap": s.tahap,
		"posting_date": s.posting_date,
		"stock_entry": s.name,
		"batch_input": ", ".join(s.input_batches),
		"lot_campur": _("Ya") if s.lot_campur else "",
		"item_input": ", ".join(s.input_items),
		"qty_input": s.qty_input,
		"qty_produk": s.qty_produk,
		"qty_residu": s.qty_residu,
		"qty_susut": s.qty_susut,
		"persen_produk": pct(s.qty_produk, s.qty_input),
		"persen_residu": pct(s.qty_residu, s.qty_input),
		"persen_susut": pct(s.qty_susut, s.qty_input),
		"nilai_input": s.nilai_input,
		"nilai_produk": s.nilai_produk,
		"hpp_per_kg": flt(s.nilai_produk / s.qty_produk) if s.qty_produk else 0.0,
		"currency": currency,
	}


def summary_rows(root, stages, currency):
	"""Final product per item: product batches that were not processed again."""
	consumed = set()
	for s in stages:
		consumed |= s.consumed

	per_item = defaultdict(float)
	for s in stages:
		for (batch_no, item_code), qty in s.product_batches.items():
			if batch_no not in consumed:
				per_item[item_code] += qty

	qty_root = get_received_qty(root)
	rows = []
	for item_code, qty in sorted(per_item.items(), key=lambda x: -x[1]):
		rows.append(
			{
				"lot_akar": root,
				"tahap": _("Produk Akhir"),
				"item_produk_akhir": item_code,
				"qty_input": qty_root,
				"qty_produk": qty,
				"yield_berantai": pct(qty, qty_root),
				"is_summary": 1,
				"currency": currency,
			}
		)
	if rows:
		total = sum(per_item.values())
		rows.append(
			{
				"lot_akar": root,
				"tahap": _("Total Produk Akhir"),
				"qty_input": qty_root,
				"qty_produk": total,
				"yield_berantai": pct(total, qty_root),
				"is_summary": 1,
				"is_total": 1,
				"currency": currency,
			}
		)
	return rows


def get_received_qty(batch_no):
	"""Qty of a root lot when it was received (inward receipts / production of the batch)."""
	sbb = frappe.qb.DocType("Serial and Batch Bundle")
	sbe = frappe.qb.DocType("Serial and Batch Entry")
	rows = (
		frappe.qb.from_(sbb)
		.join(sbe)
		.on(sbe.parent == sbb.name)
		.select(sbb.voucher_type, sbb.voucher_no, sbe.qty)
		.where(
			(sbe.batch_no == batch_no)
			& (sbb.type_of_transaction == "Inward")
			& (sbb.docstatus == 1)
			& (sbb.is_cancelled == 0)
		)
		.run(as_dict=True)
	)
	total = 0.0
	purposes = {}
	for r in rows:
		if r.voucher_type == "Stock Entry":
			if r.voucher_no not in purposes:
				purposes[r.voucher_no] = frappe.db.get_value("Stock Entry", r.voucher_no, "purpose")
			if purposes[r.voucher_no] not in RECEIPT_SE_PURPOSES:
				continue
		elif r.voucher_type not in RECEIPT_VOUCHERS:
			continue
		total += abs(flt(r.qty))
	return total
