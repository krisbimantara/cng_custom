"""Isi Item.cng_jenis_plastik dan pindahkan jenis plastik ke depan Item Name (15 Des 2026).

Hanya item group Bahan Baku dan Barang Jadi. Contoh: "Recycle pellet Abs Black" -> "ABS Recycle pellet Black".
Jenis dikenali dari kata di nama item; sinonim umum (Hd, Ld, Nylon/Nilon, PPE, PE - HD) diganti kode jenisnya,
nama merek (Grilon, Makrolon, Norly, Ixef, Aklalic, Epe, Polyester) tetap ada dan kode jenis ditambahkan di depan.
Item campuran beberapa jenis -> CAMPURAN tanpa ubah nama. Item yang jenisnya tidak jelas dibiarkan kosong.
Description yang diawali item name lama ikut disesuaikan. Idempotent: item yang namanya sudah diawali kode jenis
tidak diubah lagi.

	bench --site cng.localhost execute cng_custom.setup.jenis_plastik.run                     # dry-run
	bench --site cng.localhost execute cng_custom.setup.jenis_plastik.run --kwargs "{'apply': 1}"
"""

import re

import frappe

FIELD = "cng_jenis_plastik"
ITEM_GROUPS = ("Bahan Baku", "Barang Jadi")
CAMPURAN = "CAMPURAN"

# Nama yang berisi lebih dari satu jenis plastik.
CAMPURAN_RX = re.compile(
	r"mix plastic \(|campur2|campur-campur|dinamika|mix tray|pc \+ pet|pc pbt|pp tali - pet|mbs campur as|mix hd pom",
	re.I,
)

# (jenis, pola token di nama). Urutan penting: yang lebih spesifik dulu. Grup "tok" = teks yang dipindah ke depan;
# pola tanpa grup "tok" berarti kata merek/sinonim yang dibiarkan di nama.
B = r"(?<![A-Za-z0-9])"  # batas kiri kata
E = r"(?![A-Za-z0-9])"  # batas kanan kata
RULES = [
	("PC/ABS", rf"{B}(?P<tok>pc ?[/ ]? ?abs){E}"),
	("PET-G", rf"{B}(?P<tok>pet[ .-]?g){E}"),
	("PET", rf"{B}(?P<tok>pet){E}|polyester"),
	("PARA", rf"{B}(?P<tok>para){E}"),
	("PBT", rf"{B}(?P<tok>pbt){E}"),
	("PA66", rf"{B}(?P<tok>pa ?66){E}"),
	("PA6", rf"{B}(?P<tok>pa ?6){E}|grilon"),
	("PPA", rf"{B}(?P<tok>ppa){E}"),
	("PPO", rf"{B}(?P<tok>ppo|ppe){E}|norly"),
	("PA", rf"{B}(?P<tok>pa|nylon|nilon){E}"),
	("PP", rf"{B}(?P<tok>pp){E}"),
	("HIPS", rf"{B}(?P<tok>hips){E}"),
	("GPPS", rf"{B}(?P<tok>gpps){E}"),
	("SMMA", rf"{B}(?P<tok>smma){E}"),
	("PS", rf"{B}(?P<tok>ps){E}"),
	("ABS", rf"{B}(?P<tok>abs){E}"),
	("PC", rf"{B}(?P<tok>pc){E}"),
	("PMMA", rf"{B}(?P<tok>pmma){E}|aklalic"),
	("AS", rf"{B}(?P<tok>as){E}"),
	("MBS", rf"{B}(?P<tok>mbs){E}"),
	("MS", rf"{B}(?P<tok>ms){E}"),
	("POM", rf"{B}(?P<tok>pom){E}"),
	("PEX", rf"{B}(?P<tok>pex){E}"),
	("HDPE", rf"{B}(?P<tok>pe - hd|hdpe|hd){E}"),
	("LDPE", rf"{B}(?P<tok>ldpe|ld){E}"),
	("PE", rf"{B}(?P<tok>pe){E}|epe foam"),
	("PVC", rf"{B}(?P<tok>pvc){E}"),
	("EVA", rf"{B}(?P<tok>eva){E}"),
	("LCP", rf"{B}(?P<tok>lcp){E}"),
	("PEI", rf"{B}(?P<tok>pei){E}"),
]
RULES = [(jenis, re.compile(rx, re.I)) for jenis, rx in RULES]

OPTIONS = sorted({jenis for jenis, _ in RULES}) + [CAMPURAN]

# Grade yang ikut menempel pada token, mis. "PP.I", "PP.II" (pellet) dibiarkan sebagai satu kode di depan.
GRADE_RX = re.compile(r"^(\.[IV]+)" + E)


def classify(name):
	"""Kembalikan (jenis, nama_baru, token_asli). jenis None = bukan/tidak jelas jenis plastiknya."""
	if CAMPURAN_RX.search(name):
		return CAMPURAN, name, None
	for jenis, rx in RULES:
		m = rx.search(name)
		if not m:
			continue
		if name.upper().startswith(jenis + " ") or name.upper() == jenis:
			return jenis, name, None  # sudah benar (atau sudah pernah diproses)
		prefix = jenis
		if m.group("tok") is None:  # hanya merek/sinonim: kode jenis ditambahkan, nama tetap utuh
			return jenis, f"{prefix} {name}", None
		start, end = m.span("tok")
		grade = GRADE_RX.match(name[end:])
		if grade:
			prefix += grade.group(1)
			end += len(grade.group(1))
		rest = name[:start] + " " + name[end:].removeprefix("-").removeprefix(".")
		rest = re.sub(r"\s+", " ", rest).strip()
		return jenis, f"{prefix} {rest}".strip(), m.group("tok")
	return None, name, None


def run(apply=0):
	apply = int(apply)
	if apply and not frappe.db.exists("Custom Field", f"Item-{FIELD}"):
		frappe.throw(f"Custom Field Item-{FIELD} belum ada: jalankan bench migrate dulu")

	items = frappe.get_all(
		"Item",
		filters={"item_group": ["in", ITEM_GROUPS]},
		fields=["name", "item_group", "item_name", "description"],
		order_by="item_group, item_name",
	)
	hasil = {it.name: classify(it.item_name) for it in items}
	# Sinonim yang dinormalkan (HD, PE - HD, PPE) bisa membuat nama kembar: tulis sinonim aslinya di belakang.
	jumlah = {}
	for _, new_name, _ in hasil.values():
		jumlah[new_name.lower()] = jumlah.get(new_name.lower(), 0) + 1
	for code, (jenis, new_name, tok) in hasil.items():
		if tok and jumlah[new_name.lower()] > 1 and re.sub(r"\s", "", tok.upper()) != jenis:
			hasil[code] = (jenis, f"{new_name} ({tok.upper()})", tok)

	changed = 0
	for it in items:
		jenis, new_name, _ = hasil[it.name]
		print(f"{it.name}\t{it.item_group}\t{jenis or '-'}\t{it.item_name}\t=> {new_name}")
		if not apply:
			continue
		values = {}
		if (frappe.db.get_value("Item", it.name, FIELD) or None) != jenis:
			values[FIELD] = jenis
		if new_name != it.item_name:
			values["item_name"] = new_name
			desc = it.description or ""
			if desc.startswith(it.item_name):
				values["description"] = new_name + desc[len(it.item_name) :]
		if values:
			doc = frappe.get_doc("Item", it.name)
			doc.update(values)
			doc.save()  # on_update ikut memperbarui item_name di Item Price
			changed += 1
	if apply:
		frappe.db.commit()
	print(f"{len(items)} item diperiksa, {changed} diubah{'' if apply else ' (dry-run, belum disimpan)'}")
