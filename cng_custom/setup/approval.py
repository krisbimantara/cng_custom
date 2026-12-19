"""Approval dokumen transaksi (permintaan 18 Des 2026).

Delapan dokumen harus disetujui manager sebelum berlaku (di-Submit):

    Dokumen            Pembuat (Request for Approval) Penyetuju
    Sales Order        Sales User                     Sales Manager
    Delivery Note      Sales User, Stock User         Sales Manager
    Sales Invoice      Accounts User                  Sales Manager
    Purchase Order     Purchase User                  Purchase Manager
    Purchase Receipt   Purchase User, Stock User      Purchase Manager
    Purchase Invoice   Accounts User                  Purchase Manager
    Stock Entry        Stock User                     Stock Manager
    Purchase Deposit  Purchase User                  Purchase Manager   (19 Des 2026)

Alur (satu tingkat, tanpa batas nilai):

    Draft --Request for Approval--> Pending Approval --Approve--> Approved (submitted) --Cancel--> Cancelled
                                            \\--Reject--> Rejected --Request for Approval--> Pending Approval

  State menunggu bernama sama untuk ketujuh dokumen; siapa penyetujunya terlihat dari role di workflow-nya.
  Rejected masih draft (docstatus 0): pembuat merevisi lalu mengajukan ulang; dokumen yang batal dibuat cukup dihapus.
  (Riwayat nama 18 Des: state "Menunggu <Manager>" lalu "Request for Approval", aksi "Ajukan"; pasang() memindahkan
  dokumen ke nama baru dan menghapus state/aksi lama yang tidak dipakai lagi.)

- Penyetuju tidak boleh menyetujui dokumen buatannya sendiri (allow_self_approval 0 pada Approve). Reject,
  Request for Approval, dan Cancel boleh oleh pembuatnya. Administrator selalu boleh (aturan Frappe).
- Manager juga boleh membuat dan mengajukan dokumen; dokumen itu harus disetujui manager lain (atau Administrator).
- Pembuat tetap boleh mengubah field "Allow on Submit" pada dokumen Approved (No. Bukti Potong PI, kontainer DN/PR).
- Batal dokumen Approved hanya lewat aksi Cancel oleh manager penyetujunya (tombol Cancel bawaan disembunyikan Frappe).
- Email ke penyetuju mati (send_email_alert 0) sampai Email Account aktif; tugas persetujuan tetap muncul di daftar
  Workflow Action. Workflow Frappe tidak mengisi lonceng notifikasi, jadi tiap dokumen diberi Notification (kanal
  System Notification) "Approval <Dokumen> - Pending Approval": saat state berubah ke Pending Approval, semua user
  ber-role penyetuju mendapat notifikasi di lonceng (kecuali pengaju sendiri, aturan Frappe). Notifikasinya bertipe
  "Approval" dan juga muncul sebagai pop-up di layar penyetuju yang sedang membuka ERPNext. Saat Approved atau
  Rejected, pembuat dokumen (owner) mendapat notifikasi dan pop-up yang sama ("Approval <Dokumen> - Approved/Rejected").
- Sales Manager diberi hak atas Delivery Note dan Sales Invoice, Purchase Manager atas Purchase Receipt dan Purchase
  Invoice (standarnya tidak punya), supaya bisa Approve / Reject / Cancel.
- Submit atau Cancel langsung yang melewati alur (API, list view) ditolak oleh overrides/approval.py.

pasang() idempoten: workflow ditulis ulang sesuai definisi di bawah. Dijalankan patch pasang_approval; perubahan
lewat layar Workflow sesudahnya tidak ditimpa migrate (patch hanya sekali), kecuali pasang() dijalankan lagi.
"""

import frappe
from frappe.permissions import add_permission, setup_custom_perms, update_permission_property

# doctype -> (role penyetuju, [role pembuat])
ALUR = {
	"Sales Order": ("Sales Manager", ["Sales User"]),
	"Delivery Note": ("Sales Manager", ["Sales User", "Stock User"]),
	"Sales Invoice": ("Sales Manager", ["Accounts User"]),
	"Purchase Order": ("Purchase Manager", ["Purchase User"]),
	"Purchase Receipt": ("Purchase Manager", ["Purchase User", "Stock User"]),
	"Purchase Invoice": ("Purchase Manager", ["Accounts User"]),
	"Stock Entry": ("Stock Manager", ["Stock User"]),
	"Purchase Deposit": ("Purchase Manager", ["Purchase User"]),
}

DRAFT, MENUNGGU, REJECTED, APPROVED, CANCELLED = "Draft", "Pending Approval", "Rejected", "Approved", "Cancelled"
AJUKAN, APPROVE, REJECT, CANCEL = "Request for Approval", "Approve", "Reject", "Cancel"

# Workflow State -> style (indikator)
STATE = {DRAFT: "", MENUNGGU: "Primary", REJECTED: "Danger", APPROVED: "Success", CANCELLED: "Inverse"}
# Nama state menunggu versi awal, diganti MENUNGGU.
STATE_LAMA = [f"Menunggu {p}" for p in ("Sales Manager", "Purchase Manager", "Stock Manager")] + ["Request for Approval"]
AKSI_LAMA = ["Ajukan"]
AKSI = (AJUKAN, APPROVE, REJECT, CANCEL)

# Isi notifikasi lonceng untuk penyetuju (Jinja, konteks doc). Subject maks. 140 karakter. Template dirender dengan
# restrict_globals: _() dan frappe.utils tidak tersedia, frappe.get_fullname tersedia. Panel lonceng hanya menampilkan
# subject (avatar from_user tanpa nama), jadi nama pengaju (modified_by saat aksi) ditulis di subject.
FIELD_PIHAK = {"Stock Entry": "stock_entry_type", "Purchase Deposit": "supplier"}  # selain ini: customer_name (penjualan) / supplier_name (pembelian)
# Pengaju/penyetuju = modified_by saat aksi workflow. "%s" diganti field pihak (lihat _field_pihak).
_ORANG = "{{ frappe.get_fullname(doc.modified_by) }}"
_DOK = "{{ doc.doctype }} {{ doc.name }} – {{ doc.%s }}"
_TOTAL = "{% if doc.get('grand_total') %}<p>Total: {{ doc.get_formatted('grand_total') }}</p>{% endif %}"
# state -> (penerima, subject, pesan). Penerima "penyetuju" = role penyetuju dokumen, "pembuat" = owner dokumen.
NOTIFIKASI = {
	MENUNGGU: (
		"penyetuju",
		f"{_ORANG} meminta persetujuan {_DOK}",
		f"<p>{_DOK} diajukan oleh <b>{_ORANG}</b> dan menunggu persetujuan Anda (Pending Approval).</p>{_TOTAL}"
		"<p>Buka dokumen lalu pilih Actions → Approve atau Reject.</p>",
	),
	APPROVED: (
		"pembuat",
		f"{_ORANG} menyetujui {_DOK}",
		f"<p>{_DOK} sudah disetujui oleh <b>{_ORANG}</b> (Approved) dan sudah di-Submit.</p>{_TOTAL}",
	),
	REJECTED: (
		"pembuat",
		f"{_ORANG} menolak {_DOK}",
		f"<p>{_DOK} ditolak oleh <b>{_ORANG}</b> (Rejected).</p>{_TOTAL}"
		"<p>Perbaiki dokumen bila perlu, lalu ajukan lagi lewat Actions → Request for Approval.</p>",
	),
}


def _field_pihak(doctype):
	if doctype in FIELD_PIHAK:
		return FIELD_PIHAK[doctype]
	return "customer_name" if ALUR[doctype][0] == "Sales Manager" else "supplier_name"


# Notification Log dari aturan di atas bertipe ini; overrides/approval.notifikasi_popup memakai tipe ini untuk
# memunculkan pop-up di layar penyetuju (public/js/approval_popup.js).
TIPE_NOTIFIKASI = "Approval"

# Hak tambahan untuk penyetuju yang standarnya tidak punya akses ke dokumennya.
HAK_PENYETUJU = ("read", "write", "submit", "cancel", "print", "email", "report", "export")


def nama_workflow(doctype):
	return f"Approval {doctype}"


def _pasang_master():
	for state, style in STATE.items():
		if not frappe.db.exists("Workflow State", state):
			frappe.get_doc({"doctype": "Workflow State", "workflow_state_name": state, "style": style}).insert(
				ignore_permissions=True
			)
		elif style:
			frappe.db.set_value("Workflow State", state, "style", style)
	for aksi in AKSI:
		if not frappe.db.exists("Workflow Action Master", aksi):
			frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": aksi}).insert(
				ignore_permissions=True
			)


def _definisi(doctype):
	penyetuju, pembuat = ALUR[doctype]
	pengedit = [*pembuat, penyetuju]

	def st(state, role, doc_status, **kw):
		return {"state": state, "allow_edit": role, "doc_status": doc_status, "send_email": 1, **kw}

	def tr(state, aksi, next_state, role, self_approval=1):
		return {
			"state": state,
			"action": aksi,
			"next_state": next_state,
			"allowed": role,
			"allow_self_approval": self_approval,
			"allow_edit": 0,
		}

	# State pertama harus Draft: dokumen baru dan dokumen lama berstatus draft mendapat state ini.
	states = [st(DRAFT, r, "0") for r in pengedit]
	states.append(st(MENUNGGU, penyetuju, "0"))
	states += [st(REJECTED, r, "0") for r in pengedit]
	states += [st(APPROVED, r, "1", avoid_status_override=1) for r in pengedit]
	states.append(st(CANCELLED, penyetuju, "2", avoid_status_override=1))

	transitions = []
	for asal in (DRAFT, REJECTED):
		transitions += [tr(asal, AJUKAN, MENUNGGU, r) for r in pengedit]
	transitions.append(tr(MENUNGGU, APPROVE, APPROVED, penyetuju, self_approval=0))
	transitions.append(tr(MENUNGGU, REJECT, REJECTED, penyetuju))
	transitions.append(tr(APPROVED, CANCEL, CANCELLED, penyetuju))

	return {
		"workflow_name": nama_workflow(doctype),
		"document_type": doctype,
		"workflow_state_field": "workflow_state",
		"is_active": 1,
		"override_status": 0,
		"send_email_alert": 0,
		"enable_action_confirmation": 1,
		"states": states,
		"transitions": transitions,
	}


def _pasang_workflow(doctype):
	data = _definisi(doctype)
	nama = data["workflow_name"]
	if frappe.db.exists("Workflow", nama):
		doc = frappe.get_doc("Workflow", nama)
		doc.set("states", [])
		doc.set("transitions", [])
		doc.update(data)
		doc.save(ignore_permissions=True)
	else:
		frappe.get_doc({"doctype": "Workflow", **data}).insert(ignore_permissions=True)


def _pasang_hak(doctype, role):
	# Custom DocPerm pertama untuk doctype menyalin hak standar dulu, jadi role lain tidak hilang.
	setup_custom_perms(doctype)
	if not frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": 0}):
		add_permission(doctype, role, 0)
	for hak in HAK_PENYETUJU:
		update_permission_property(doctype, role, 0, hak, 1, validate=False)
	frappe.clear_cache(doctype=doctype)


def kurang_hak():
	"""[(doctype, role penyetuju)] yang belum bisa submit + cancel dokumennya."""
	hasil = []
	for doctype, (penyetuju, _) in ALUR.items():
		tabel = "Custom DocPerm" if frappe.db.exists("Custom DocPerm", {"parent": doctype}) else "DocPerm"
		ada = frappe.db.get_value(
			tabel, {"parent": doctype, "role": penyetuju, "permlevel": 0}, ["submit", "cancel"], as_dict=True
		)
		if not (ada and ada.submit and ada.cancel):
			hasil.append((doctype, penyetuju))
	return hasil


def pasang():
	_pasang_master()
	for doctype, penyetuju in kurang_hak():
		_pasang_hak(doctype, penyetuju)
	for doctype in ALUR:
		_pasang_workflow(doctype)
	_hapus_state_lama()
	if not frappe.db.exists("Notification Type", TIPE_NOTIFIKASI):
		frappe.get_doc({"doctype": "Notification Type", "type_name": TIPE_NOTIFIKASI}).insert(ignore_permissions=True)
	for doctype in ALUR:
		for state in NOTIFIKASI:
			_pasang_notifikasi(doctype, state)
	frappe.db.commit()


def nama_notifikasi(doctype, state=MENUNGGU):
	return f"{nama_workflow(doctype)} - {state}"


def _pasang_notifikasi(doctype, state):
	nama = nama_notifikasi(doctype, state)
	penerima, subjek, pesan = NOTIFIKASI[state]
	pihak = _field_pihak(doctype)
	if penerima == "penyetuju":
		recipients = [{"receiver_by_role": ALUR[doctype][0]}]
	else:
		recipients = [{"receiver_by_document_field": "owner"}]
	data = {
		"enabled": 1,
		"channel": "System Notification",
		"notification_type": TIPE_NOTIFIKASI,
		"document_type": doctype,
		"event": "Value Change",
		"value_changed": "workflow_state",
		"condition_type": "Python",
		"condition": f"doc.workflow_state == {state!r}",
		"subject": subjek.replace("%s", pihak),
		"message_type": "HTML",
		"message": pesan.replace("%s", pihak),
		"recipients": recipients,
	}
	if frappe.db.exists("Notification", nama):
		doc = frappe.get_doc("Notification", nama)
		doc.set("recipients", [])
		doc.update(data)
		doc.save(ignore_permissions=True)
	else:
		doc = frappe.get_doc({"doctype": "Notification", **data})
		doc.insert(ignore_permissions=True, set_name=nama)


def _hapus_state_lama():
	for doctype in ALUR:
		frappe.db.sql(
			f"update `tab{doctype}` set workflow_state=%s where workflow_state in %s", (MENUNGGU, STATE_LAMA)
		)
	for state in STATE_LAMA:
		if frappe.db.exists("Workflow State", state) and not frappe.db.exists(
			"Workflow Document State", {"state": state}
		):
			frappe.delete_doc("Workflow State", state, ignore_permissions=True)
	for aksi in AKSI_LAMA:
		if frappe.db.exists("Workflow Action Master", aksi) and not frappe.db.exists(
			"Workflow Transition", {"action": aksi}
		):
			frappe.delete_doc("Workflow Action Master", aksi, ignore_permissions=True)
