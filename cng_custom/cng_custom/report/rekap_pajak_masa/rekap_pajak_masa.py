"""Rekap Pajak Masa: PPN, PPh 23, atau PPh 21 satu bulan, per dokumen.

Angka pajak diambil dari GL Entry akun pajak (bukan dari tabel pajak invoice), jadi retur, invoice yang
di-Cancel, dan jurnal koreksi otomatis ikut benar. Data invoice (pihak, NPWP, DPP, No. Faktur Pajak) hanya
pelengkap.

Aturan hitung:
- Jurnal (Journal Entry) yang mengurangi akun pajak (debit akun utang pajak, atau kredit PPN Masukan) dianggap
  setoran / pelunasan: tampil di kolom Setoran dan tidak ikut dihitung.
- PPN Masukan dari invoice yang No. Faktur Pajak-nya kosong tidak ikut dikreditkan (ditunda).
"""

import calendar

import frappe
from frappe import _
from frappe.query_builder.functions import Sum
from frappe.utils import flt

BULAN = [
	"Januari", "Februari", "Maret", "April", "Mei", "Juni",
	"Juli", "Agustus", "September", "Oktober", "November", "Desember",
]

# Nomor akun pajak per jenis (COA Accurate). Sisi "masukan" bersaldo debit, sisi lain bersaldo kredit.
AKUN = {
	"PPN": {"keluaran": "210201", "masukan": "110504"},
	"PPh 23": {"pph": "210202"},
	"PPh 21": {"pph": "21020501"},
}

SISI_LABEL = {"keluaran": "Keluaran", "masukan": "Masukan", "pph": ""}

LENGKAP = "Lengkap"
TANPA_FAKTUR = "Belum ada No. Faktur"
TANPA_BUKPOT = "Belum ada No. Bukti Potong"
RETUR = "Retur"
JURNAL = "Jurnal"
SETORAN = "Setoran / pelunasan"
UANG_MUKA = "Dipotong saat uang muka"


def execute(filters=None):
	return RekapPajakMasa(frappe._dict(filters or {})).run()


class RekapPajakMasa:
	def __init__(self, filters):
		self.f = filters
		self.jenis = filters.jenis_pajak or "PPN"
		if self.jenis not in AKUN:
			frappe.throw(_("Jenis pajak tidak dikenal: {0}").format(self.jenis))
		if not filters.company:
			frappe.throw(_("Pilih Company."))
		self.from_date, self.to_date = masa(filters.bulan, filters.tahun)
		self.akun = self.cari_akun()  # {nama akun: sisi}

	def run(self):
		gl = self.ambil_gl()
		self.docs = self.ambil_dokumen(gl)
		rows = self.susun_baris(gl)
		return self.kolom(), rows, self.pesan(), None, self.ringkasan(rows)

	# ---- data -------------------------------------------------------------------------------------------

	def cari_akun(self):
		akun = {}
		for sisi, nomor in AKUN[self.jenis].items():
			nama = frappe.db.get_value(
				"Account", {"company": self.f.company, "account_number": nomor, "is_group": 0}, "name"
			)
			if not nama:
				frappe.throw(_("Akun nomor {0} tidak ditemukan di {1}.").format(nomor, self.f.company))
			akun[nama] = sisi
		return akun

	def ambil_gl(self):
		gle = frappe.qb.DocType("GL Entry")
		return (
			frappe.qb.from_(gle)
			.select(
				gle.voucher_type,
				gle.voucher_no,
				gle.account,
				gle.posting_date,
				Sum(gle.debit).as_("debit"),
				Sum(gle.credit).as_("credit"),
			)
			.where(
				(gle.company == self.f.company)
				& (gle.account.isin(list(self.akun)))
				& (gle.posting_date >= self.from_date)
				& (gle.posting_date <= self.to_date)
				& (gle.is_cancelled == 0)
			)
			.groupby(gle.voucher_type, gle.voucher_no, gle.account, gle.posting_date)
			.orderby(gle.posting_date)
			.orderby(gle.voucher_no)
			.run(as_dict=True)
		)

	def ambil_dokumen(self, gl):
		"""{(doctype, name): dict} berisi pihak, NPWP, DPP, nomor faktur/bukti potong."""
		per_tipe = {}
		for g in gl:
			per_tipe.setdefault(g.voucher_type, set()).add(g.voucher_no)

		docs = {}
		punya_bukpot = frappe.get_meta("Purchase Invoice").has_field("cng_no_bukti_potong")
		for doctype, names in per_tipe.items():
			names = list(names)
			if doctype in ("Sales Invoice", "Purchase Invoice"):
				pihak = "customer" if doctype == "Sales Invoice" else "supplier"
				fields = [
					"name", f"{pihak} as party", f"{pihak}_name as party_name", "tax_id", "base_net_total",
					"is_return", "return_against", "cng_no_faktur_pajak",
				]
				if doctype == "Purchase Invoice" and punya_bukpot:
					fields.append("cng_no_bukti_potong")
				rows = frappe.get_all(doctype, filters={"name": ["in", names]}, fields=fields)
				asal = {r.return_against for r in rows if r.is_return and r.return_against}
				faktur_asal = dict(
					frappe.get_all(
						doctype, filters={"name": ["in", list(asal)]}, fields=["name", "cng_no_faktur_pajak"],
						as_list=True,
					)
				) if asal else {}
				for r in rows:
					r.party_type = "Customer" if doctype == "Sales Invoice" else "Supplier"
					r.faktur_asal = faktur_asal.get(r.return_against)
					docs[(doctype, r.name)] = r
			elif doctype == "Payment Entry":
				for r in frappe.get_all(
					doctype, filters={"name": ["in", names]},
					fields=["name", "party_type", "party", "party_name", "remarks"],
				):
					docs[(doctype, r.name)] = r
			elif doctype == "Journal Entry":
				for r in frappe.get_all(
					doctype, filters={"name": ["in", names]}, fields=["name", "user_remark"]
				):
					docs[(doctype, r.name)] = r

		self.isi_npwp(docs)
		if self.jenis == "PPh 23":
			self.isi_dpp_pph(docs)
		return docs

	def isi_npwp(self, docs):
		"""NPWP dari master pihak bila dokumen tidak menyimpannya."""
		kurang = {}
		for d in docs.values():
			if d.get("party") and not d.get("tax_id") and d.get("party_type") in ("Customer", "Supplier"):
				kurang.setdefault(d.party_type, set()).add(d.party)
		npwp = {}
		for party_type, parties in kurang.items():
			for name, tax_id in frappe.get_all(
				party_type, filters={"name": ["in", list(parties)]}, fields=["name", "tax_id"], as_list=True
			):
				npwp[(party_type, name)] = tax_id
		for d in docs.values():
			if d.get("party") and not d.get("tax_id"):
				d.tax_id = npwp.get((d.get("party_type"), d.party))

	def isi_dpp_pph(self, docs):
		"""DPP PPh 23 = taxable amount di Tax Withholding Entry dokumen pemotongnya."""
		twe = frappe.qb.DocType("Tax Withholding Entry")
		names = [name for (_dt, name) in docs]
		if not names:
			return
		hasil = (
			frappe.qb.from_(twe)
			.select(twe.withholding_doctype, twe.withholding_name, Sum(twe.taxable_amount).as_("dpp"))
			.where(
				twe.withholding_name.isin(names)
				& (twe.docstatus == 1)
				& twe.status.notin(["Cancelled", "Duplicate"])
			)
			.groupby(twe.withholding_doctype, twe.withholding_name)
			.run(as_dict=True)
		)
		for h in hasil:
			d = docs.get((h.withholding_doctype, h.withholding_name))
			if d is not None:
				d.dpp_pph = h.dpp

	# ---- baris ------------------------------------------------------------------------------------------

	def susun_baris(self, gl):
		rows = []
		for g in gl:
			sisi = self.akun[g.account]
			jumlah = flt(g.debit - g.credit) if sisi == "masukan" else flt(g.credit - g.debit)
			if not jumlah:
				continue
			d = self.docs.get((g.voucher_type, g.voucher_no), frappe._dict())
			row = frappe._dict(
				posting_date=g.posting_date,
				sisi=SISI_LABEL[sisi],
				voucher_type=g.voucher_type,
				voucher_no=g.voucher_no,
				party_type=d.get("party_type"),
				party=d.get("party"),
				party_name=d.get("party_name"),
				tax_id=d.get("tax_id"),
				keterangan=d.get("user_remark") or d.get("remarks"),
			)

			if g.voucher_type == "Journal Entry" and jumlah < 0:
				# Setoran bersih = utang pajak yang dilunasi − PPN Masukan yang dipakai sebagai pengurang.
				row.setoran = jumlah if sisi == "masukan" else -jumlah
				row.status = SETORAN
				row.urut = 2
				rows.append(row)
				continue

			row.urut = 0 if sisi == "keluaran" else 1
			row.update(self.isi_pajak(sisi, jumlah, g.voucher_type, d))
			rows.append(row)

		rows.sort(key=lambda r: (r.urut, r.posting_date, r.voucher_no, r.sisi != "Keluaran"))
		return rows

	def isi_pajak(self, sisi, jumlah, voucher_type, d):
		if self.jenis == "PPN":
			dpp = flt(d.get("base_net_total")) or None
			out = {f"dpp_{sisi}": dpp, f"ppn_{sisi}": jumlah}
			if voucher_type not in ("Sales Invoice", "Purchase Invoice"):
				out["status"] = JURNAL
			elif d.get("is_return"):
				out["nomor"] = d.get("cng_no_faktur_pajak") or d.get("faktur_asal")
				out["status"] = RETUR
				out["keterangan"] = _("Retur atas {0}").format(d.get("return_against"))
			else:
				out["nomor"] = d.get("cng_no_faktur_pajak")
				out["status"] = LENGKAP if out["nomor"] else TANPA_FAKTUR
			return out

		out = {"pph": jumlah}
		if self.jenis == "PPh 23" and voucher_type == "Purchase Invoice":
			out["dpp"] = flt(d.get("dpp_pph")) or flt(d.get("base_net_total")) or None
			out["nomor"] = d.get("cng_no_bukti_potong")
			if d.get("is_return"):
				out["status"] = RETUR
				out["keterangan"] = _("Retur atas {0}").format(d.get("return_against"))
			else:
				out["status"] = LENGKAP if out["nomor"] else TANPA_BUKPOT
		elif self.jenis == "PPh 23" and voucher_type == "Payment Entry":
			out["dpp"] = flt(d.get("dpp_pph")) or None
			out["status"] = UANG_MUKA
		else:
			out["status"] = JURNAL
		return out

	# ---- tampilan ---------------------------------------------------------------------------------------

	def kolom(self):
		cols = [
			{"fieldname": "posting_date", "label": _("Tanggal"), "fieldtype": "Date", "width": 120},
		]
		if self.jenis == "PPN":
			cols.append({"fieldname": "sisi", "label": _("PPN"), "fieldtype": "Data", "width": 85})
		cols += [
			{"fieldname": "voucher_type", "label": _("Jenis Dokumen"), "fieldtype": "Link", "options": "DocType",
				"width": 140},
			{"fieldname": "voucher_no", "label": _("No. Dokumen"), "fieldtype": "Dynamic Link",
				"options": "voucher_type", "width": 225},
			{"fieldname": "party_name", "label": _("Customer / Supplier"), "fieldtype": "Data", "width": 200},
			{"fieldname": "tax_id", "label": _("NPWP"), "fieldtype": "Data", "width": 150},
		]
		uang = {"fieldtype": "Currency", "options": "Company:company:default_currency", "width": 150}
		if self.jenis == "PPN":
			cols += [
				{"fieldname": "dpp_keluaran", "label": _("DPP Keluaran"), **uang},
				{"fieldname": "ppn_keluaran", "label": _("PPN Keluaran"), **uang},
				{"fieldname": "dpp_masukan", "label": _("DPP Masukan"), **uang},
				{"fieldname": "ppn_masukan", "label": _("PPN Masukan"), **uang},
				{"fieldname": "nomor", "label": _("No. Faktur Pajak"), "fieldtype": "Data", "width": 170},
			]
		else:
			cols += [
				{"fieldname": "dpp", "label": _("DPP"), **uang},
				{"fieldname": "pph", "label": _(self.jenis), **uang},
			]
			if self.jenis == "PPh 23":
				cols.append(
					{"fieldname": "nomor", "label": _("No. Bukti Potong"), "fieldtype": "Data", "width": 170}
				)
		cols += [
			{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 175},
			{"fieldname": "setoran", "label": _("Setoran (tidak dihitung)"), **uang},
			{"fieldname": "keterangan", "label": _("Keterangan"), "fieldtype": "Data", "width": 220},
		]
		return cols

	def ringkasan(self, rows):
		hitung = [r for r in rows if r.status != SETORAN]
		setoran = sum(flt(r.setoran) for r in rows)
		if self.jenis == "PPN":
			keluaran = sum(flt(r.ppn_keluaran) for r in hitung)
			masukan_ok = sum(flt(r.ppn_masukan) for r in hitung if r.status != TANPA_FAKTUR)
			masukan_tunda = sum(flt(r.ppn_masukan) for r in hitung if r.status == TANPA_FAKTUR)
			selisih = keluaran - masukan_ok
			tanpa = len([r for r in hitung if r.status == TANPA_FAKTUR])
			if selisih > 0:
				hasil = {"label": _("Kurang bayar (disetor)"), "value": selisih, "indicator": "Red"}
			elif selisih < 0:
				hasil = {"label": _("Lebih bayar"), "value": -selisih, "indicator": "Green"}
			else:
				hasil = {"label": _("Nihil"), "value": 0, "indicator": "Blue"}
			out = [
				{"label": _("PPN Keluaran"), "value": keluaran, "indicator": "Blue"},
				{"label": _("PPN Masukan dikreditkan"), "value": masukan_ok, "indicator": "Blue"},
				{**hasil},
				{"label": _("PPN Masukan ditunda (tanpa faktur)"), "value": masukan_tunda,
					"indicator": "Orange" if masukan_tunda else "Grey"},
				{"label": _("Invoice tanpa No. Faktur"), "value": tanpa, "datatype": "Int",
					"indicator": "Red" if tanpa else "Green"},
			]
		else:
			total = sum(flt(r.pph) for r in hitung)
			out = [{"label": _("{0} harus disetor").format(self.jenis), "value": total, "indicator": "Red" if total else "Grey"}]
			if self.jenis == "PPh 23":
				tanpa = len([r for r in hitung if r.status == TANPA_BUKPOT])
				out.append({"label": _("Invoice tanpa No. Bukti Potong"), "value": tanpa, "datatype": "Int",
					"indicator": "Red" if tanpa else "Green"})
		out.append({"label": _("Setoran bersih dibukukan bulan ini"), "value": setoran, "indicator": "Grey"})
		for o in out:
			o.setdefault("datatype", "Currency")
			if o["datatype"] == "Currency":
				o["currency"] = frappe.get_cached_value("Company", self.f.company, "default_currency")
		return out

	def pesan(self):
		akun = ", ".join(sorted(a.split(" - ")[0] for a in self.akun))
		teks = _("Masa {0} {1}, dari jurnal akun {2}.").format(self.f.bulan, self.f.tahun, akun)
		if self.jenis == "PPN":
			teks += " " + _("PPN Masukan dari invoice tanpa No. Faktur Pajak tidak ikut dikreditkan.")
		teks += " " + _("Jurnal setoran/pelunasan tampil di kolom Setoran dan tidak ikut dihitung.")
		return teks


def masa(bulan, tahun):
	"""(tanggal awal, tanggal akhir) dari nama bulan Indonesia dan tahun."""
	if bulan not in BULAN or not tahun:
		frappe.throw(_("Pilih Bulan dan Tahun."))
	b, t = BULAN.index(bulan) + 1, int(tahun)
	return f"{t}-{b:02d}-01", f"{t}-{b:02d}-{calendar.monthrange(t, b)[1]:02d}"
