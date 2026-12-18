# CNG Custom

Custom app ERPNext v16 untuk PT Cakra Niaga Gunatama (daur ulang plastik). Diturunkan dari app `cng_poc`, tanpa
workflow approval PO/SO, data demo, dan master data contoh.

Alur produksi: scrap pembelian → **Stock Entry Repack tipe "Crushing"** → satu produk (flakes) + residu (scrap
bernilai nol). Nomor lot (Batch) tidak dipakai (keputusan 7 Des 2026).

| Komponen | Isi |
| --- | --- |
| Fixtures (`cng_custom/fixtures/`) | Custom Field `cng_*` (Item, Customer, Supplier, Stock Entry, Sales/Purchase Invoice, tab **Kontainer** di Delivery Note/Sales Invoice), Property Setter (precision rate, field Buying/Selling/Item/Putaway disembunyikan, default print format Sales Order, Delivery Note, Sales/Purchase Invoice, Payment Entry, Journal Entry), Stock Entry Type **Crushing** (Repack), Custom Sidebar layer site (`cng-custom-<module>`) |
| Hook pembelian (`overrides/pembelian.py`) | Di Material Request, Supplier Quotation, PO, PR dan PI, gudang baris barang non-stok (bukan aset) dikosongkan saat disimpan; ERPNext mengisinya dari Default Warehouse Company walau tidak berpengaruh ke stok maupun jurnal |
| Hook Stock Entry (`overrides/stock_entry.py`) | Residu (item ber-Item Group **Limbah**) otomatis menjadi baris Scrap bernilai nol; produk = Item Group **Barang Jadi**; Qty/% Susut |
| Form script (`public/js/`) | Dropdown Entry Type (Journal Entry) dan Stock Entry Type disaring, kecuali untuk Administrator |
| Override Payment Entry / Journal Entry (`overrides/payment_entry.py`, `overrides/journal_entry.py`) | Cheque/Reference No dan Date (Payment Entry) serta Reference Number/Date (Journal Entry, termasuk Bank Entry) tidak wajib; nomor tanpa tanggal memakai Posting Date |
| Print Format **Sales Invoice dengan Jurnal** / **Purchase Invoice dengan Jurnal** | Layout Classic + halaman 2 "Journal Voucher" (GL Entry voucher, total dari GL, kolom tanda tangan), default print format kedua doctype. Template jurnal bersama: `templates/print_formats/jurnal_voucher.html` |
| Print Format **Payment Entry dengan Jurnal** / **Journal Entry Voucher** | Payment/Receipt Voucher (pihak, rekening, referensi transfer, dokumen yang dilunasi, terbilang) dan Journal Voucher, keduanya dengan tabel jurnal dan tanda tangan dari template yang sama; default print format |
| Letter Head **CNG** (`setup/kop.py`) | Kop seragam semua print format: isi letter head meng-include `templates/print_formats/kop_cng.svg`. Dipasang patch `pasang_letter_head_cng` (site lama), `after_install`, dan step `step_kop` initial_config (setelah setup wizard): jadi default Letter Head + default company, letter head generik "Company Letterhead" / "- Grey" dinonaktifkan, dokumen yang memakainya dipindah ke CNG |
| Child DocType **CNG Container Detail** (`overrides/kontainer.py`) | Tab Kontainer di Delivery Note dan Sales Invoice: no. kontainer, no. segel, barang, HS Code (dari Customs Tariff Number item), kemasan, NW/GW/VGM; bisa diubah setelah submit. Barang terisi otomatis bila dokumen hanya satu barang; Sales Invoice baru dari Delivery Note menyalin kontainer DN saat pertama disimpan; peringatan (tidak memblokir) bila total NW ≠ qty Kg atau urutan NW ≤ GW ≤ VGM dilanggar |
| Print Format **Sales Order Confirmation** / **Packing List** / **Invoice** | Meniru format PDF lama CNG untuk Sales Order / Delivery Note / Sales Invoice: kop dari Letter Head yang dipilih (default CNG), kolom dan info sesuai format lama. SO dan Invoice: Bank Detail (Bank Account perusahaan yang mata uang akunnya sama dengan dokumen, lalu Is Default) dan total berlabel Incoterm (CFR dicetak "Total CNF"). Keterangan: Terms di SO, Detail Kontainer di Invoice dan Packing List. Angka format 1,234.5 untuk dokumen valas. Default print format ketiga doctype (Packing List juga dipakai sebagai surat jalan). Template bersama: `templates/print_formats/dokumen_ekspor.html` |
| Job **kurs harian** (`kurs_harian.py`) | Kurs USD, EUR, JPY, SGD, CNY → IDR = kurs tengah Kurs Transaksi Bank Indonesia, disimpan sebagai Currency Exchange, 08:15 dan 13:15 WIB; satu-satunya sumber kurs (Currency Exchange Settings nonaktif); hanya menambah, record yang sudah ada/dikoreksi manual tidak ditimpa. Patch `kurs_bi_ganti_frankfurter` mengganti record otomatis lama dari Frankfurter/ECB |
| Patch `remove_tiket_timbang_and_proses_lot`, `hapus_fitur_lot` | Membersihkan data fitur lama (Tiket Timbang, Proses Lot, lot otomatis, Yield per Lot, Delivery Note dengan Lot); tidak berbuat apa-apa di site baru |
| Script `setup/initial_config.py` | Settings, fiscal year, mata uang, akun, pajak, gudang, item group, UOM, asset category (idempoten). **Tidak** membuat Item, Supplier, Customer, Territory, kurs manual, pengaturan Quality Inspection, atau akun Bank BCA 662; default bank company dikosongkan bila masih menunjuk akun uang muka |

Tidak termasuk (tetap di `cng_poc`): workflow Approval Purchase Order / Sales Order beserta role Owner, Workflow
State, dan Workflow Action Master; `setup/data_historis.py`; test.

## Install

```bash
cd /home/krist/frappe/erpnext
bench --site cng.localhost install-app cng_custom
bench --site cng.localhost migrate
```

`migrate` setelah install memastikan Property Setter ikut terimpor (Price List Selling yang wajib ikut
disembunyikan hanya lolos validasi saat migrate).

## Konfigurasi awal

Prasyarat: setup wizard selesai dengan abbr company **CNG**, mata uang IDR, chart "Indonesia - Chart of Accounts".

1. Bersihkan sisa wizard sebelum import COA. Chart of Accounts Importer menghapus semua akun company, tetapi
   Item Tax Template bawaan wizard (Sales Tax/Purchase Tax) tidak ikut dihapus dan memblokirnya ("Cannot delete
   or cancel because Account PPN Masukan - CNG is linked with Item Tax Template Purchase Tax - CNG"):

   ```bash
   bench --site SITE execute cng_custom.setup.initial_config.siapkan_import_coa                           # dry-run
   bench --site SITE execute cng_custom.setup.initial_config.siapkan_import_coa --kwargs "{'dry_run': False}"
   ```

2. Desk → **Chart of Accounts Importer** → pilih company → upload `COA ERPNext - Import.xlsx` (COA Accurate,
   dibuat dari export Accurate) → Import.
3. Konfigurasi awal:

   ```bash
   bench --site SITE execute cng_custom.setup.initial_config.apply --kwargs "{'dry_run': True}"
   bench --site SITE execute cng_custom.setup.initial_config.apply --kwargs "{'dry_run': False}"
   bench --site SITE execute cng_custom.setup.initial_config.check
   ```

4. Master data Accurate: `setup/import_pelanggan.py`, `import_pemasok.py`, `import_barang.py` (perintah di docstring
   masing-masing; workbook diupload sebagai File private lalu dipakai lewat URL `/private/files/...`).

## Kurs harian

Sumber kurs satu-satunya adalah **Kurs Transaksi Bank Indonesia** (web service
`https://www.bi.go.id/biwebservice/wskursbi.asmx/getSubKursLokal3`). Yang disimpan adalah kurs tengah
= (kurs beli + kurs jual) / 2, dibagi satuan BI (JPY dikutip per 100), untuk beli dan jual sekaligus. Pengambilan
kurs bawaan ERPNext (Currency Exchange Settings) dinonaktifkan `initial_config`.

Scheduler menjalankan `cng_custom.kurs_harian.ambil_harian` pukul 08:15 dan 13:15 WIB (BI terbit 08:00 WIB, hari
kerja). Setiap jalan mengisi kurs 10 hari terakhir yang belum ada, jadi hari yang terlewat (server mati, internet
putus) tersusul otomatis. Akhir pekan dan libur nasional tidak punya record; ERPNext memakai kurs hari kerja
sebelumnya (Accounts Settings *Allow Stale Exchange Rates* harus tetap aktif). Kegagalan tercatat di Error Log
"Kurs harian BI". Server BI memutus koneksi dengan User-Agent bawaan curl/requests, jadi job memakai User-Agent
browser.

```bash
# isi kurs lampau (mis. sebelum go-live / opening balance)
bench --site cng.localhost execute cng_custom.kurs_harian.isi_mundur --kwargs "{'dari': '2026-01-01'}"
# jalankan job sekarang
bench --site cng.localhost execute cng_custom.kurs_harian.ambil_harian
# ganti record otomatis lama (mis. Frankfurter/ECB) dengan kurs BI; record manual tidak disentuh
bench --site cng.localhost execute cng_custom.kurs_harian.ganti_otomatis --kwargs "{'dari': '2026-01-01'}"
```

Untuk mengoreksi kurs suatu hari, edit record Currency Exchange-nya; job tidak menimpanya. Mata uang yang nonaktif
dilewati (`initial_config` mengaktifkan kelimanya). Ini kurs ECB, bukan kurs tengah BI atau Kurs Pajak (KMK).

> **Catatan fixtures:** custom field, property setter, Stock Entry Type, dan Custom Sidebar milik app ditimpa ulang
> setiap `migrate`. Ubah lewat kode app, bukan lewat Customize Form, agar tidak hilang. Jangan pasang `cng_custom` dan
> `cng_poc` di site yang sama: fixtures-nya bentrok (custom field sama, dan hanya boleh satu Custom Sidebar per module).

Detail kustomisasi: lihat `docs/kustomisasi.md` di app `cng_poc` (bagian 1–5, kecuali workflow dan data demo).
