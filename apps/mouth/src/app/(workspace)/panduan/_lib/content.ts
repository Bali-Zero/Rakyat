/**
 * The Kita guide's content, in simple Bahasa Indonesia. One department per
 * page: what to do every morning, the two or three most common tasks in
 * numbered steps with a picture, and what to do when something goes wrong.
 *
 * Rules for this file:
 * - Every quoted UI label ("Create Client", "Send", ...) is the label the
 *   screen actually shows today, verified against the page's source. When a
 *   screen changes, update its guide in the same PR.
 * - Pictures are static SVG mockups under public/static/panduan/ and carry
 *   INVENTED data only (Budi Contoh, PT Contoh Jaya, ...). Never a real
 *   client, staff member, amount or document number.
 * - No publishing on anyone's own initiative: the marketing page says
 *   publication waits for Zero's explicit order (Legge 5).
 */

export interface GuideImage {
  src: string;
  alt: string;
}

export interface GuideTask {
  id: string;
  title: string;
  steps: string[];
  image?: GuideImage;
}

export interface GuideMorningItem {
  text: string;
  href?: string;
  detail?: string;
}

export interface GuideProblem {
  problem: string;
  fix: string;
}

export interface GuideDepartment {
  slug: string;
  title: string;
  who: string;
  morning: GuideMorningItem[];
  tasks: GuideTask[];
  problems: GuideProblem[];
}

/** The morning basics every member shares, shown on the guide's front page. */
export const BASICS: GuideMorningItem[] = [
  {
    text: "Masuk ke kita.balizero.com dengan akun kerjamu.",
    detail: "Satu akun untuk semua halaman kerja. Lupa kata sandi? Tanya tim teknologi.",
  },
  {
    text: "Mulai dari Dashboard.",
    href: "/dashboard",
    detail: "Bagian “Today” menunjukkan kabar tim dan berita terbaru.",
  },
  {
    text: "Menu kiri adalah peta Kita.",
    detail: "Di HP, buka menu lewat tombol garis tiga di kiri atas.",
  },
  {
    text: "Bingung? Tanya Zantara.",
    detail: "Klik “Zantara” di menu kiri, atau tekan ⌘J / Ctrl+J. Tulis pertanyaan dengan bahasamu sendiri.",
  },
  {
    text: "Lonceng di kanan atas adalah notifikasi.",
    detail: "Angka di lonceng = yang belum dibaca. Klik untuk melihat semuanya.",
  },
];

export const DEPARTMENTS: GuideDepartment[] = [
  {
    slug: "konsultan",
    title: "Tim Konsultan",
    who: "Untuk tim setup: visa, KITAS, dan pendirian PT PMA. Baca ±2 menit.",
    morning: [
      {
        text: "Buka Dashboard — lihat “Today”.",
        href: "/dashboard",
        detail: "Kabar tim dan hal yang perlu perhatian hari ini.",
      },
      {
        text: "Cek Messages — ada pesan klien yang menunggu balasanmu?",
        href: "/messages",
      },
      {
        text: "Buka Process — lihat praktik yang berhenti di “Waiting Documents” atau “Sending Invoice”.",
        href: "/process",
        detail: "Itu praktik yang perlu kamu lanjutkan hari ini.",
      },
    ],
    tasks: [
      {
        id: "new-client",
        title: "Buat klien baru",
        steps: [
          "Di menu kiri klik “Clients”, lalu tombol “New client”.",
          "Isi nama, email, dan nomor WhatsApp (format +62 812 3456 7890).",
          "Klik “Create Client”.",
          "Kalau nomor sudah terdaftar, muncul peringatan: periksa dulu klien lama. Klik “Create anyway” hanya kalau klien baru memang perlu dibuat.",
        ],
        image: {
          src: "/static/panduan/clients-new.svg",
          alt: "Contoh form klien baru dengan data fiktif: Budi Contoh, lalu tombol Create Client.",
        },
      },
      {
        id: "run-process",
        title: "Buat praktik dan jalankan sampai selesai",
        steps: [
          "Di “Process” klik “New Process”, pilih klien, kategori, dan jenis layanan.",
          "Klik “Create Process”. Praktik mulai di tahap “Inquiry”.",
          "Gerakkan tahap sesuai kenyataan: “Waiting Documents” → “Sending Invoice” → “On Process” → “Completed”.",
          "Dokumen kurang? Tahan di “Waiting Documents” dan minta lewat “Messages”. Pembayaran dikonfirmasi tim Keuangan — bukan di sini.",
        ],
        image: {
          src: "/static/panduan/process-stages.svg",
          alt: "Contoh tahap praktik: Inquiry, Waiting Documents, Sending Invoice, On Process, Completed.",
        },
      },
    ],
    problems: [
      {
        problem: "“This client has no email address.”",
        fix: "Buka halaman klien, tambahkan emailnya, lalu kembali ke Messages.",
      },
      {
        problem: "Nomor WhatsApp sudah dipakai klien lain.",
        fix: "Jangan langsung “Create anyway”. Cari klien lama itu dulu — mungkin orang yang sama.",
      },
      {
        problem: "Tombol tahap tidak bisa diklik.",
        fix: "Beberapa perpindahan (misalnya membatalkan yang sudah “Completed”) hanya untuk admin. Tanya atasanmu.",
      },
      {
        problem: "Layar macet atau error.",
        fix: "Muat ulang halaman. Kalau tetap, tanya Zantara atau lapor tim teknologi.",
      },
    ],
  },
  {
    slug: "pajak",
    title: "Tim Pajak",
    who: "Untuk tim pajak: kewajiban pajak dan laporan LKPM. Baca ±2 menit.",
    morning: [
      {
        text: "Buka Obligations — lihat kewajiban yang segera jatuh tempo.",
        href: "/obligations",
        detail: "Halaman ini butuh hak akses admin; kalau tidak terlihat, minta ke atasan.",
      },
      {
        text: "Buka LKPM — cek status laporan kuartal ini.",
        href: "/lkpm",
      },
      {
        text: "Cek Clients — ada klien pajak yang dokumennya kurang?",
        href: "/clients",
      },
    ],
    tasks: [
      {
        id: "record-obligation",
        title: "Tandai kewajiban selesai",
        steps: [
          "Di “Obligations”, cari kewajiban yang sudah dikerjakan.",
          "Isi referensi bukti (nomor laporan atau tanda terima).",
          "Centang “I confirm this obligation is completed and the reference supports it.”",
          "Klik “Record completion”.",
        ],
        image: {
          src: "/static/panduan/obligations-record.svg",
          alt: "Contoh baris kewajiban dengan referensi bukti, centang konfirmasi, dan tombol Record completion.",
        },
      },
      {
        id: "lkpm",
        title: "Siapkan dan kirim LKPM",
        steps: [
          "Di “LKPM”, pilih kuartal dan tahun. Klik “Submit Data” pada perusahaan yang tepat.",
          "Isi angka realisasi investasi dan tenaga kerja, lalu klik “Kirim Data”. Ini membuat draf laporan.",
          "Buka drafnya, periksa angkanya, lalu “Print” kalau perlu. Kirim laporannya di OSS memakai akun perusahaan itu.",
          "Sudah kirim di OSS? Klik “Mark Submitted” → “Confirm”, lalu “Upload Receipt” dan isi “OSS Receipt Number” → “Save”.",
        ],
        image: {
          src: "/static/panduan/lkpm-flow.svg",
          alt: "Contoh alur LKPM: Kirim Data membuat draf, lalu Mark Submitted dan Upload Receipt setelah kirim di OSS.",
        },
      },
    ],
    problems: [
      {
        problem: "“Record completion” tidak bisa diklik.",
        fix: "Kolom referensi bukti wajib diisi dan kotak konfirmasi wajib dicentang. Tanpa keduanya tombol tetap mati.",
      },
      {
        problem: "Angka realisasi LKPM belum ada.",
        fix: "Jangan kirim laporan kosong. Kejar datanya dulu ke klien lewat Messages.",
      },
      {
        problem: "“Mark Submitted” tidak muncul.",
        fix: "Laporan harus berstatus “approved” dulu. Dan ingat: klik itu hanya SETELAH kamu benar-benar kirim di OSS.",
      },
      {
        problem: "Tanggal jatuh tempo berbeda dengan catatanmu.",
        fix: "Ikuti tanggal resmi di sistem. Kalau ragu, lapor atasan — jangan hitung sendiri di luar sistem.",
      },
    ],
  },
  {
    slug: "hr",
    title: "Cuti & Gaji (My HR)",
    who: "Untuk semua anggota: cuti, slip gaji, data diri. Untuk atasan: persetujuan cuti. Baca ±2 menit.",
    morning: [
      {
        text: "Buka My HR — panel “Time” menunjukkan sisa cutimu.",
        href: "/hr",
      },
      {
        text: "Atasan: buka HR / Leave — ada permintaan cuti yang menunggu persetujuanmu.",
        href: "/hr/leave",
      },
    ],
    tasks: [
      {
        id: "request-leave",
        title: "Ajukan cuti",
        steps: [
          "Di “My HR”, pada panel “Your time off”, klik “Request leave”.",
          "Pilih “Leave Type”, isi “Start Date” dan “End Date”. “Reason” boleh dikosongkan.",
          "Klik “Submit Request”. Atasanmu mendapat email, dan statusnya terlihat di halaman cuti.",
        ],
        image: {
          src: "/static/panduan/leave-request.svg",
          alt: "Contoh form cuti dengan data fiktif: Cuti Tahunan, tanggal mulai dan selesai, tombol Submit Request.",
        },
      },
      {
        id: "approve-leave",
        title: "Setujui cuti tim (untuk atasan)",
        steps: [
          "Buka “HR / Leave” — permintaan dari timmu ada di daftar.",
          "Periksa tanggal dan sisa cuti orang itu.",
          "Klik “Approve”, atau “Reject” dengan alasan.",
        ],
        image: {
          src: "/static/panduan/leave-approve.svg",
          alt: "Contoh permintaan cuti Budi Contoh dengan tombol Approve dan Reject.",
        },
      },
      {
        id: "payslip",
        title: "Lihat slip gaji",
        steps: [
          "Di “My HR”, buka panel “Pay”.",
          "Di “Your payslips”, pilih bulan yang kamu cari.",
          "Angka belum ada? Berarti penggajian bulan itu belum diproses — tanya HR & Accounting.",
        ],
      },
    ],
    problems: [
      {
        problem: "Sisa cuti terlihat salah.",
        fix: "Lapor HR & Accounting. Jangan hitung sendiri di luar sistem.",
      },
      {
        problem: "Tidak bisa “Approve”.",
        fix: "Hanya atasan yang ditunjuk yang bisa menyetujui, dan bukan untuk permintaanmu sendiri.",
      },
      {
        problem: "Slip gaji bulan ini belum muncul.",
        fix: "Penggajian belum diproses tim HR. Tanya HR & Accounting; jangan menghitung sendiri.",
      },
    ],
  },
  {
    slug: "operasional",
    title: "Operasional & Pesan",
    who: "Untuk resepsionis dan tim depan: pesan klien dan dokumen masuk. Baca ±2 menit.",
    morning: [
      {
        text: "Buka Messages — balas pesan yang menunggu.",
        href: "/messages",
      },
      {
        text: "Buka Review — periksa dokumen yang baru masuk.",
        href: "/review",
        detail: "Kalau layar pembatas muncul, itu berarti ada dokumen yang harus diselesaikan dulu.",
      },
    ],
    tasks: [
      {
        id: "reply-message",
        title: "Balas pesan klien",
        steps: [
          "Di “Messages”, buka pesan yang menunggu kamu.",
          "Baca draf yang sudah disiapkan sistem. Perbaiki subjek dan isi kalau perlu.",
          "Klik “Send” — email dikirim dari akun email kerjamu.",
        ],
        image: {
          src: "/static/panduan/message-send.svg",
          alt: "Contoh pesan ke klien fiktif dengan subjek, isi, dan tombol Send.",
        },
      },
      {
        id: "review-document",
        title: "Periksa dokumen masuk",
        steps: [
          "Di “Review”, buka dokumen dari antreanmu. Membukanya menahan dokumen itu untukmu selama 15 menit.",
          "Lihat dokumen aslinya. Periksa jenis dan datanya; perbaiki kalau salah.",
          "Pilih klien dan praktik yang tepat — pada ringkasan akan tertulis “→ Client · Practice”.",
          "Klik “Approve”. Tidak jelas milik siapa? “Reject” dengan alasan — jangan menebak.",
        ],
        image: {
          src: "/static/panduan/review-decide.svg",
          alt: "Contoh dokumen fiktif dengan tujuan klien dan praktik, lalu tombol Approve dan Reject.",
        },
      },
    ],
    problems: [
      {
        problem: "“This client has no email address.”",
        fix: "Tambahkan email di halaman klien dulu, lalu kembali ke Messages.",
      },
      {
        problem: "“Sending is closed for now.”",
        fix: "Pengiriman sedang ditutup sistem. Tunggu sebentar; kalau lama, tanya Zantara.",
      },
      {
        problem: "Sistem bertanya apakah pesan sudah pernah dikirim.",
        fix: "Kalau yakin sudah pernah kirim, klik “It was sent”. Kalau belum, klik “It is not there, send it”. Jangan kirim dua kali.",
      },
      {
        problem: "Kita menampilkan layar pembatas, bukan menu.",
        fix: "Ada dokumen yang menunggu diselesaikan. Buka “Review” dan selesaikan antreannya — halaman Review tetap bisa dibuka.",
      },
      {
        problem: "Dokumen tidak jelas milik siapa.",
        fix: "“Reject” dengan alasan, atau tanya dulu. Jangan “Approve” ke klien yang salah.",
      },
    ],
  },
  {
    slug: "keuangan",
    title: "Tim Keuangan",
    who: "Untuk tim keuangan: rekening koran, uang masuk, dan kas. Baca ±2 menit.",
    morning: [
      {
        text: "Buka Accounting → tab “To do” — transfer masuk yang menunggu keputusanmu.",
        href: "/accounting",
      },
      {
        text: "Cek “Done today” — apa yang sudah dicatat hari ini.",
      },
      {
        text: "Ada rekening koran baru dari bank? Unggah lewat “Upload statement”.",
      },
    ],
    tasks: [
      {
        id: "upload-statement",
        title: "Unggah rekening koran",
        steps: [
          "Di “Accounting”, klik “Upload statement”. Pilih file asli dari bank — satu file untuk satu rekening.",
          "Periksa pratinjau: perusahaan penerima, nomor rekening, dan periode harus sesuai dengan data rekening bank.",
          "Klik “Import … transfers”. Untuk file BNI tanpa nomor rekening, centang konfirmasi dulu.",
          "Muncul “Already in Kita”? File itu sudah tersimpan — jangan unggah dua kali.",
        ],
        image: {
          src: "/static/panduan/accounting-upload.svg",
          alt: "Contoh pratinjau rekening koran fiktif PT Contoh Jaya dengan tombol Import transfers.",
        },
      },
      {
        id: "confirm-transfer",
        title: "Cocokkan transfer dengan faktur",
        steps: [
          "Buka tab “To do”, lalu buka satu transfer. Sistem menampilkan usulan faktur.",
          "Periksa nama pembayar, jumlah, dan tanggal. Sistem hanya mengusulkan — kamu yang memutuskan.",
          "Klik “Confirm payment”. Pembayaran tercatat pada tanggal transfer, bukan tanggal klik.",
          "Salah? Pakai “Undo” di “Done today” selama belum ada perubahan lain sesudahnya.",
        ],
        image: {
          src: "/static/panduan/accounting-confirm.svg",
          alt: "Contoh transfer fiktif Rp 1.000.000 dengan usulan faktur dan tombol Confirm payment.",
        },
      },
    ],
    problems: [
      {
        problem: "File ditolak atau saldonya tidak cocok.",
        fix: "Minta ekspor asli yang benar dari bank. Jangan membuat file pengganti sendiri.",
      },
      {
        problem: "Jumlah transfer lebih besar dari nilai faktur.",
        fix: "Sistem bertanya mau diapakan selisihnya. Pilih tindakan yang sesuai dengan teliti — jangan asal klik.",
      },
      {
        problem: "Salah “Confirm payment”.",
        fix: "Buka “Done today”, cari catatan itu, klik “Undo”. Kalau ditolak, baca alasannya di layar.",
      },
      {
        problem: "Uang keluar tidak ada di cash-out log.",
        fix: "Memang begitu: pengeluaran dicatat di “Money out”, terpisah dari uang masuk.",
      },
    ],
  },
  {
    slug: "marketing",
    title: "Tim Marketing",
    who: "Untuk tim pemasaran: berita, artikel, dan informasi visa. Baca ±2 menit.",
    morning: [
      {
        text: "Buka Intelligence Center → News Room — lihat berita baru yang perlu dikurasi.",
        href: "/intelligence",
        detail: "Halaman ini butuh hak akses; kalau tidak terlihat, minta ke atasan.",
      },
    ],
    tasks: [
      {
        id: "curate-news",
        title: "Kurasi berita di News Room",
        steps: [
          "Di “Intelligence Center”, buka “News Room”.",
          "Baca draf berita. Perbaiki judul, isi, dan gambar sampul.",
          "Simpan sebagai draf. PUBLIKASI HANYA ATAS PERINTAH ZERO — jangan publikasikan sendiri.",
        ],
        image: {
          src: "/static/panduan/newsroom-draft.svg",
          alt: "Contoh draf berita dengan status Draft dan catatan bahwa publikasi menunggu perintah Zero.",
        },
      },
      {
        id: "compose-article",
        title: "Tulis artikel dengan Article Composer",
        steps: [
          "Buka “Article Composer” dari Intelligence Center.",
          "Tempel bahan mentah; biarkan AI memperkaya, lalu periksa fakta dan angkanya satu per satu.",
          "Simpan draf. Publikasi tetap menunggu perintah Zero.",
        ],
      },
    ],
    problems: [
      {
        problem: "Angka atau klaim di draf terlihat meragukan.",
        fix: "Cek sumber resmi dulu. Jangan publikasikan angka yang belum diverifikasi.",
      },
      {
        problem: "Tidak ada akses Intelligence Center.",
        fix: "Halaman ini butuh hak akses khusus. Minta ke atasanmu.",
      },
      {
        problem: "Berita sudah basi.",
        fix: "Periksa tanggal kejadian, bukan tanggal draf. Berita lama jangan diangkat sebagai baru.",
      },
    ],
  },
];

export function getDepartment(slug: string): GuideDepartment | undefined {
  return DEPARTMENTS.find((dept) => dept.slug === slug);
}
