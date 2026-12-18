"""Tolak Submit / Cancel yang melewati workflow approval (lihat setup/approval.py).

Frappe hanya menyembunyikan tombol Submit bila doctype punya workflow: pengguna yang punya hak submit masih bisa
men-Submit lewat API atau list view, dan Frappe lalu memasang state Approved tanpa memeriksa transisi. Hook ini
mengizinkan Submit/Cancel hanya bila ada transisi dari state sebelumnya ke state ber-docstatus tujuan yang boleh
dijalankan pengguna ini (role, kondisi, aturan self-approval) — persis yang dilakukan tombol aksi workflow.
Administrator, migrate, patch, install, dan test dikecualikan.
"""

import frappe
from frappe import _
from frappe.model.workflow import get_workflow_name, has_approval_access, is_transition_condition_satisfied


def before_submit(doc, method=None):
	_cek(doc, "1", _("disetujui"))


def before_cancel(doc, method=None):
	_cek(doc, "2", _("dibatalkan"))


def _cek(doc, docstatus, kata):
	user = frappe.session.user
	if user == "Administrator" or frappe.flags.in_migrate or frappe.flags.in_patch or frappe.flags.in_install:
		return
	if frappe.flags.in_test:
		return
	nama = get_workflow_name(doc.doctype)
	if not nama:
		return
	wf = frappe.get_cached_doc("Workflow", nama)
	sebelum = doc.get_doc_before_save()
	lama = (sebelum.get(wf.workflow_state_field) if sebelum else None) or wf.states[0].state
	tujuan = {s.state for s in wf.states if s.doc_status == docstatus}
	roles = set(frappe.get_roles(user))
	for t in wf.transitions:
		if (
			t.state == lama
			and t.next_state in tujuan
			and t.allowed in roles
			and has_approval_access(user, doc, t)
			and is_transition_condition_satisfied(t, doc)
		):
			return
	frappe.throw(
		_("{0} {1} berstatus {2}: dokumen ini hanya bisa {3} lewat tombol Actions oleh penyetujunya.").format(
			_(doc.doctype), doc.name, frappe.bold(lama), kata
		),
		frappe.PermissionError,
		title=_("Perlu Persetujuan"),
	)


def notifikasi_popup(doc, method=None):
	"""Notification Log bertipe Approval: kirim event realtime ke penerimanya untuk pop-up (public/js/approval_popup.js).

	Penerima: penyetuju (Pending Approval) atau pembuat dokumen (Approved / Rejected); state dokumen ikut dikirim
	untuk judul dan warna pop-up.

	Event bawaan "notification" tidak membawa isi, jadi pop-up memakai event sendiri.
	"""
	from cng_custom.setup.approval import TIPE_NOTIFIKASI

	if doc.type != TIPE_NOTIFIKASI:
		return
	state = None
	if doc.document_type and doc.document_name and frappe.get_meta(doc.document_type).has_field("workflow_state"):
		state = frappe.db.get_value(doc.document_type, doc.document_name, "workflow_state")
	frappe.publish_realtime(
		"cng_approval_popup",
		{
			"judul": doc.subject,
			"state": state,
			"document_type": doc.document_type,
			"document_name": doc.document_name,
		},
		user=doc.for_user,
		after_commit=True,
	)
