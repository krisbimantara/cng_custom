"""Charge Export: rekap pengiriman ekspor satu bulan, per Sales Invoice dan kontainernya.

Format mengikuti laporan Excel "Charge Export - Import" CNG: satu nomor per pengiriman (Sales Invoice),
baris pertama berisi Consignee, Nama Barang, Tujuan, dan Charge; baris berikutnya hanya No. Kontainer
dan Customs Charge. Di bawahnya jumlah kontainer dan total.

- Pengiriman = Sales Invoice (Submitted, bukan retur) dengan tab Kontainer terisi, tanggal di bulan itu.
- Kontainer diambil dari tab Kontainer (CNG Container Detail); satu kontainer berisi beberapa barang tetap
  dihitung satu.
- Charge: sementara tarif tetap SGD 80 per pengiriman. Customs Charge: sementara IDR 0 per kontainer.
- Tujuan = Named Place (seperti cetakan Packing List); kosong → negara alamat kirim/customer.
"""

import frappe
from frappe import _
from frappe.utils import flt

from cng_custom.cng_custom.report.rekap_pajak_masa.rekap_pajak_masa import masa

# Tarif sementara (Des 2026). Kalau nanti per pengiriman/kontainer berbeda, pindahkan ke field dokumen.
CHARGE = 80
CHARGE_CURRENCY = "SGD"
CUSTOMS_CHARGE = 0
CUSTOMS_CURRENCY = "IDR"


def execute(filters=None):
	f = frappe._dict(filters or {})
	if not f.company:
		frappe.throw(_("Pilih Company."))
	from_date, to_date = masa(f.bulan, f.tahun)

	invoices = ambil_invoice(f, from_date, to_date)
	kontainer = ambil_kontainer([si.name for si in invoices])
	rows = susun_baris(invoices, kontainer)
	return kolom(), rows


def ambil_invoice(f, from_date, to_date):
	si = frappe.qb.DocType("Sales Invoice")
	k = frappe.qb.DocType("CNG Container Detail")
	q = (
		frappe.qb.from_(si)
		.select(
			si.name, si.posting_date, si.customer, si.customer_name, si.named_place,
			si.shipping_address_name, si.customer_address,
		)
		.where(
			(si.docstatus == 1)
			& (si.is_return == 0)
			& (si.company == f.company)
			& (si.posting_date[from_date:to_date])
			& si.name.isin(
				frappe.qb.from_(k).select(k.parent).where(k.parenttype == "Sales Invoice").distinct()
			)
		)
		.orderby(si.posting_date)
		.orderby(si.name)
	)
	if f.customer:
		q = q.where(si.customer == f.customer)
	return q.run(as_dict=True)


def ambil_kontainer(names):
	"""{invoice: [(no kontainer, [nama barang, ...]), ...]} urut sesuai tabel."""
	if not names:
		return {}
	rows = frappe.get_all(
		"CNG Container Detail",
		filters={"parenttype": "Sales Invoice", "parent": ["in", names]},
		fields=["parent", "container_no", "item_name", "barang"],
		order_by="parent, idx",
	)
	nama_item = {}
	hasil = {}
	for r in rows:
		nama = r.item_name
		if not nama and r.barang:
			nama = nama_item.setdefault(r.barang, frappe.db.get_value("Item", r.barang, "item_name"))
		per_si = hasil.setdefault(r.parent, {})
		per_si.setdefault(r.container_no or "", [])
		if nama and nama not in per_si[r.container_no or ""]:
			per_si[r.container_no or ""].append(nama)
	return {si: list(isi.items()) for si, isi in hasil.items()}


def nama_barang(si_name, isi):
	"""Nama barang unik di seluruh kontainer; kalau tab Kontainer tak menyebut barang, pakai item invoice."""
	nama = []
	for _no, barang in isi:
		for n in barang:
			if n not in nama:
				nama.append(n)
	if not nama:
		nama = frappe.get_all(
			"Sales Invoice Item", filters={"parent": si_name}, pluck="item_name", order_by="idx", distinct=True
		)
	return ", ".join(nama)


def tujuan(si):
	if si.named_place:
		return si.named_place
	alamat = si.shipping_address_name or si.customer_address
	return (frappe.db.get_value("Address", alamat, "country") if alamat else "") or ""


def susun_baris(invoices, kontainer):
	rows = []
	for no, si in enumerate(invoices, start=1):
		isi = kontainer.get(si.name) or []
		for i, (container_no, _barang) in enumerate(isi):
			row = {
				"container_no": container_no,
				"customs_charge": CUSTOMS_CHARGE,
				"customs_currency": CUSTOMS_CURRENCY,
				"charge_currency": CHARGE_CURRENCY,
			}
			if i == 0:
				row.update(
					{
						"no": no,
						"consignee": si.customer_name or si.customer,
						"nama_barang": nama_barang(si.name, isi),
						"tujuan": tujuan(si),
						"charge": CHARGE,
					}
				)
			rows.append(row)

	if rows:
		jumlah = sum(1 for r in rows if r.get("container_no"))
		rows.append({})
		rows.append(
			{
				"container_no": _("Total {0} Container").format(jumlah),
				"charge": sum(flt(r.get("charge")) for r in rows),
				"customs_charge": sum(flt(r.get("customs_charge")) for r in rows),
				"charge_currency": CHARGE_CURRENCY,
				"customs_currency": CUSTOMS_CURRENCY,
				"is_total": 1,
			}
		)
	return rows


def kolom():
	return [
		{"fieldname": "no", "label": _("No"), "fieldtype": "Int", "width": 55},
		{"fieldname": "container_no", "label": _("No Container"), "fieldtype": "Data", "width": 160},
		{"fieldname": "consignee", "label": _("Consignee"), "fieldtype": "Data", "width": 300},
		{"fieldname": "nama_barang", "label": _("Nama Barang"), "fieldtype": "Data", "width": 230},
		{"fieldname": "tujuan", "label": _("Tujuan"), "fieldtype": "Data", "width": 120},
		{
			"fieldname": "charge",
			"label": _("Charge"),
			"fieldtype": "Currency",
			"options": "charge_currency",
			"width": 110,
		},
		{
			"fieldname": "customs_charge",
			"label": _("Customs Charge"),
			"fieldtype": "Currency",
			"options": "customs_currency",
			"width": 140,
		},
		{"fieldname": "charge_currency", "label": "", "fieldtype": "Data", "hidden": 1},
		{"fieldname": "customs_currency", "label": "", "fieldtype": "Data", "hidden": 1},
	]
