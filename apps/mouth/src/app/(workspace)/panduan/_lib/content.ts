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
 * - The team says "proses", never "praktik" (which means a medical practice
 *   or an internship); "invoice", never "faktur" (which reads as Faktur
 *   Pajak); "tim IT", never "tim teknologi".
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
    detail: "Satu akun untuk semua halaman kerja. Lupa password? Hubungi tim IT.",
  },
  {
    text: "Mulai dari Dashboard.",
    href: "/dashboard",
    detail: "Bagian “Today” menunjukkan kabar tim dan berita terbaru.",
  },
  {
    text: "Menu di sebelah kiri adalah navigasi utama Kita.",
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
  {
    text: "“Data requests” di menu kiri: permintaan klien tentang data pribadinya.",
    href: "/privacy-requests",
    detail: "Klien bisa minta melihat, memperbaiki, atau menghapus datanya. Tindak lanjuti dari halaman itu.",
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
        text: "Cek Messages — ada draf pesan untuk klien yang menunggu kamu kirim?",
        href: "/messages",
      },
      {
        text: "Buka Process — cek proses yang tertahan di “Waiting Documents” atau “Sending Invoice”.",
        href: "/process",
        detail: "Itu proses yang perlu kamu lanjutkan hari ini.",
      },
    ],
    tasks: [
      {
        id: "new-client",
        title: "Buat klien baru",
        steps: [
          "Di menu kiri klik “Clients”, klik “New client”, lalu pilih “Scan Passport” (otomatis) atau “Manual Entry”.",
          "Isi “Full Name”, “Email”, “Phone” (format kode negara +62), dan “WhatsApp” (boleh sama dengan Phone).",
          "Klik “Next: Personal Details”, lalu “Next: CRM Settings”.",
          "Klik “Create Client”. Kalau nomor sudah terdaftar, muncul peringatan: cek dulu data klien yang sudah ada. “Create anyway” hanya kalau memang orang yang berbeda.",
        ],
        image: {
          src: "/static/panduan/clients-new.svg",
          alt: "Contoh form New Client dengan data fiktif Budi Contoh, kolom Full Name dan Phone, lalu tombol Create Client.",
        },
      },
      {
        id: "run-process",
        title: "Buat proses baru dan jalankan sampai selesai",
        steps: [
          "Di “Process” klik “New Process”, pilih “Client” dan “Service”, lalu isi “Quoted Price” kalau sudah ada. Inquiry terbuka wajib punya “Service” sebelum pindah tahap.",
          "Klik “Create Process”. Proses mulai di “Inquiry”. Pindahkan lewat stepper: “Inquiry” → “Documents” → “Invoice” — statusnya “Waiting Documents” lalu “Sending Invoice”.",
          "Dokumen kurang? Biarkan di “Documents” dan minta kekurangannya ke klien. Pembayaran dikonfirmasi tim Keuangan di Accounting — bukan di sini.",
          "Setelah pembayaran penuh, Accounting yang memulai “Processing” (“On Process”). Kamu menutup proses dari kartu “Final delivery” setelah dokumen final diunggah — “Done” (“Completed”) tidak bisa dari stepper.",
        ],
        image: {
          src: "/static/panduan/process-stages.svg",
          alt: "Contoh tahap proses: Inquiry, Documents, Invoice sampai Sending Invoice; Processing dimulai Accounting dan Done dari Final delivery.",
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
        fix: "Jangan langsung “Create anyway”. Cek dulu data klien yang sudah ada — mungkin orang yang sama.",
      },
      {
        problem: "Tombol tahap tidak bisa diklik.",
        fix: "Ke “Invoice” (“Sending Invoice”): isi “Quoted Price” dulu, dan “Discount” harus lebih kecil dari harga; inquiry terbuka butuh “Service” yang nyata. “Processing” dan “Done” memang tidak bisa dari stepper: “Processing” dimulai Accounting setelah pembayaran penuh, “Done” hanya dari “Final delivery”. Membatalkan yang sudah “Completed” hanya untuk admin.",
      },
      {
        problem: "Layar macet atau error.",
        fix: "Refresh halaman dulu. Kalau masih bermasalah, tanya Zantara atau hubungi tim IT.",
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
        detail: "Daftar lengkapnya ada di “Compliance register”. Halaman ini butuh hak akses admin.",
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
        title: "Catat kewajiban selesai",
        steps: [
          "Buka “Obligations”, lalu klik “Compliance register” untuk membuka daftar kewajiban.",
          "Pada baris kewajiban yang aktif, isi kolom “Internal evidence reference” (nomor laporan atau tanda terima).",
          "Centang “I confirm this obligation is completed and the reference supports it.”",
          "Klik “Record completion”.",
        ],
        image: {
          src: "/static/panduan/obligations-record.svg",
          alt: "Contoh baris Compliance register dengan kolom Internal evidence reference, centang konfirmasi, dan tombol Record completion.",
        },
      },
      {
        id: "lkpm",
        title: "Siapkan dan kirim LKPM",
        steps: [
          "Di “LKPM”, pilih kuartal dan tahun. Draf laporan dibuat saat klien mengirim data dari portalnya, atau oleh admin CRM — kamu melihat statusnya di batch.",
          "Klik “Validate” pada baris draf. Kalau valid, laporan siap untuk persetujuan; kalau belum, alert menunjukkan alasannya dan data perlu diperbaiki oleh klien atau admin CRM.",
          "Klien menyetujui di portalnya (tombol “Approve Draft”); admin CRM juga bisa menyetujui. Setelah itu statusnya “Approved”.",
          "Kirim laporan di OSS memakai akun perusahaan. Lalu di Kita: “View” → “Mark Submitted” → “Confirm”, dan “Upload Receipt” → isi “OSS Receipt Number” → “Save”.",
        ],
        image: {
          src: "/static/panduan/lkpm-flow.svg",
          alt: "Contoh alur LKPM: data masuk dari klien atau admin CRM, Validate lalu persetujuan klien menjadi Approved, kirim di OSS, Mark Submitted dan Upload Receipt.",
        },
      },
    ],
    problems: [
      {
        problem: "“Record completion” tidak bisa diklik.",
        fix: "Kolom referensi bukti wajib diisi dan kotak konfirmasi wajib dicentang. Tanpa keduanya, tombol belum bisa diklik.",
      },
      {
        problem: "Angka realisasi LKPM belum ada.",
        fix: "Jangan kirim laporan kosong. Minta datanya dulu ke klien — kontaknya ada di halaman Clients.",
      },
      {
        problem: "“Mark Submitted” tidak muncul.",
        fix: "Laporan harus berstatus “Approved” dulu: klik “Validate”, lalu klien menyetujui di portalnya (“Approve Draft”) atau admin CRM yang menyetujui. Ingat: “Mark Submitted” hanya SETELAH laporan benar-benar dikirim di OSS.",
      },
      {
        problem: "Tanggal jatuh tempo berbeda dengan catatanmu.",
        fix: "Ikuti tanggal resmi di sistem. Kalau ragu, hubungi atasan — jangan hitung sendiri di luar sistem.",
      },
    ],
  },
  {
    slug: "hr",
    title: "Cuti & Gaji (My HR)",
    who: "Untuk semua anggota: cuti, slip gaji, data diri. Untuk atasan: persetujuan cuti. Baca ±2 menit.",
    morning: [
      {
        text: "Buka “My HR” — kartu “Time” menunjukkan sisa cutimu.",
        href: "/hr",
      },
      {
        text: "Atasan: ada email “Leave Request — [nama]”? Klik link “Review in HR Dashboard” di email itu — bagian “Pending Approval” menunggu keputusanmu.",
        href: "/hr/leave",
      },
    ],
    tasks: [
      {
        id: "request-leave",
        title: "Ajukan cuti",
        steps: [
          "Di “My HR”, buka “Time”, lalu di bagian “Your time off” klik “Request leave”.",
          "Pilih “Leave Type”, isi “Start Date” dan “End Date”. “Reason (optional)” boleh dikosongkan.",
          "Klik “Submit Request”. Atasanmu mendapat email, dan statusnya terlihat di halaman cuti.",
        ],
        image: {
          src: "/static/panduan/leave-request.svg",
          alt: "Contoh form Request Leave dengan data fiktif: Cuti Tahunan, Start Date dan End Date, tombol Submit Request.",
        },
      },
      {
        id: "approve-leave",
        title: "Setujui cuti tim (untuk atasan)",
        steps: [
          "Buka email notifikasi cuti dan klik link “Review in HR Dashboard” (atau langsung ke /hr/leave). Bagian “Pending Approval” berisi pengajuan yang menunggu keputusanmu. Admin HR juga melihat tab “Leave” dan kartu “Leave to approve” di My HR.",
          "Periksa tanggal, durasi, dan alasan pengajuan. Saldo cuti anggota tim hanya terlihat oleh admin HR: untuk saldo, tanya HR & Accounting — layar non-admin hanya menunjukkan saldomu sendiri.",
          "Klik ikon centang (“Approve”) untuk menyetujui, atau ikon silang (“Reject”), isi “Rejection reason...”, lalu klik “Confirm”.",
        ],
        image: {
          src: "/static/panduan/leave-approve.svg",
          alt: "Contoh pengajuan cuti fiktif Budi Contoh di bagian Pending Approval, dengan ikon centang Approve dan silang Reject.",
        },
      },
      {
        id: "payslip",
        title: "Lihat slip gaji",
        steps: [
          "Di “My HR”, buka “Pay”.",
          "Di “Your payslips”, pilih bulan yang kamu cari.",
          "Angka belum ada? Berarti penggajian bulan itu belum diproses — hubungi tim HR & Accounting.",
        ],
      },
    ],
    problems: [
      {
        problem: "Sisa cuti terlihat salah.",
        fix: "Hubungi tim HR & Accounting. Jangan hitung sendiri di luar sistem.",
      },
      {
        problem: "Tidak bisa “Approve”.",
        fix: "Hanya atasan yang ditunjuk yang bisa menyetujui, dan bukan untuk permintaanmu sendiri. Kalau bagian “Pending Approval” tidak ada, berarti tidak ada pengajuan yang menunggu keputusanmu.",
      },
      {
        problem: "Slip gaji bulan ini belum muncul.",
        fix: "Penggajian bulan ini belum diproses. Hubungi tim HR & Accounting; jangan hitung sendiri.",
      },
    ],
  },
  {
    slug: "operasional",
    title: "Operasional & Pesan",
    who: "Untuk resepsionis dan tim operasional (front office): pesan klien dan dokumen masuk. Baca ±2 menit.",
    morning: [
      {
        text: "Buka Messages — periksa draf pesan yang menunggu dikirim.",
        href: "/messages",
      },
      {
        text: "Buka Review — periksa dokumen yang baru masuk.",
        href: "/review",
        detail: "Kalau layar pengunci muncul, artinya ada dokumen yang harus diselesaikan dulu.",
      },
    ],
    tasks: [
      {
        id: "reply-message",
        title: "Kirim pesan ke klien",
        steps: [
          "Di “Messages”, buka draf yang menunggu kamu. Sistem sudah menuliskannya — “Already written for you. Read, correct if needed, send.”",
          "Perbaiki subjek dan isi kalau perlu. Yang bisa mengirim: lead kasus, supervisornya, atau admin CRM.",
          "Klik “Send” — email dikirim dari akun email kerjamu. Kalau belum terhubung, klik “Connect my mailbox” dulu.",
        ],
        image: {
          src: "/static/panduan/message-send.svg",
          alt: "Contoh pesan ke klien fiktif dengan Subject, Message, dan tombol Send.",
        },
      },
      {
        id: "review-document",
        title: "Periksa dokumen masuk",
        steps: [
          "Di “Review”, buka dokumen dari antreanmu. Begitu dibuka, dokumen terkunci untukmu selama 15 menit agar tidak dikerjakan dua orang bersamaan.",
          "Kalau kartu cepat muncul (“Whose document is it?”), pilih nama klien lalu klik “Yes, file it”; klik “Someone else” untuk membuka layar lengkap.",
          "Di layar lengkap: lihat dokumen aslinya, perbaiki jenis dan datanya, lalu pilih klien dan proses yang tepat — cek ringkasan “This document will be filed to:”.",
          "Klik “Approve” kalau tujuan sudah benar. Tidak jelas milik siapa? Tutup dengan “← Back” (dokumen kembali ke antrean) atau “Skip for now”, lalu tanya pengirimnya. “Reject” hanya untuk yang bukan dokumen klien — itu final, tidak bisa dikembalikan.",
        ],
        image: {
          src: "/static/panduan/review-decide.svg",
          alt: "Contoh dokumen fiktif dengan ringkasan This document will be filed to: Budi Contoh, lalu tombol Approve dan Reject.",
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
        problem: "Kita menampilkan layar pengunci, bukan menu utama.",
        fix: "Ada dokumen yang harus segera diselesaikan. Klik tombol “Review documents →” (atau buka “Review”) dan selesaikan antreannya.",
      },
      {
        problem: "Dokumen tidak jelas milik siapa.",
        fix: "Tutup dengan “← Back” (dokumen kembali ke antrean) atau “Skip for now”, lalu tanya pengirimnya. Jangan “Reject”: itu final dan dokumen tidak bisa dikembalikan ke antrean.",
      },
    ],
  },
  {
    slug: "keuangan",
    title: "Tim Keuangan",
    who: "Untuk tim keuangan (halaman ini butuh hak akses accounting / admin CRM): rekening koran, uang masuk, dan kas. Baca ±2 menit.",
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
          "Di “Accounting”, klik “Upload statement” (di HP: ikon unggah). Pilih file asli dari bank — satu file untuk satu rekening.",
          "Periksa pratinjau: perusahaan penerima, nomor rekening, dan periode harus sesuai dengan data rekening bank.",
          "Klik “Import … transactions”. Untuk file CSV BNI tanpa nomor rekening, centang kotak konfirmasi rekening BNI dulu.",
          "Muncul “Already in Kita”? File itu sudah tersimpan — jangan unggah dua kali.",
        ],
        image: {
          src: "/static/panduan/accounting-upload.svg",
          alt: "Contoh pratinjau rekening koran fiktif PT Contoh Jaya dengan tombol Import 12 transactions.",
        },
      },
      {
        id: "confirm-transfer",
        title: "Cocokkan transfer dengan invoice",
        steps: [
          "Buka tab “To do”, lalu buka satu transfer. Sistem menampilkan usulan invoice.",
          "Periksa nama pembayar, jumlah, dan tanggal. Sistem hanya mengusulkan — kamu yang memutuskan.",
          "Klik “Confirm payment” (atau “Confirm payment for [nama klien]”). Pembayaran tercatat pada tanggal transfer, bukan tanggal klik.",
          "Salah? Buka tab “Done today”, cari catatan itu, klik “Undo” lalu konfirmasi dengan “Undo confirmation”.",
        ],
        image: {
          src: "/static/panduan/accounting-confirm.svg",
          alt: "Contoh transfer fiktif Rp 1.000.000 dengan usulan invoice dan tombol Confirm payment for Budi Contoh.",
        },
      },
    ],
    problems: [
      {
        problem: "File ditolak atau saldonya tidak cocok.",
        fix: "Minta ekspor asli yang benar dari bank. Jangan membuat file pengganti sendiri.",
      },
      {
        problem: "Jumlah transfer lebih besar dari nilai invoice.",
        fix: "Sistem akan menanyakan perlakuan untuk selisihnya. Pilih opsi yang sesuai dengan teliti — jangan asal klik.",
      },
      {
        problem: "Salah “Confirm payment”.",
        fix: "Buka “Done today”, cari catatan itu, klik “Undo” lalu “Undo confirmation”. Kalau ditolak, baca alasannya di layar.",
      },
      {
        problem: "Pengeluaran tidak muncul di “Cash book” atau daftar uang masuk.",
        fix: "Memang terpisah: pengeluaran bank diperiksa dan dicatat di menu “Money out”, bukan di tab “To do” (uang masuk).",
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
          "Klik ikon edit, rapikan judul dan isi, lalu klik “Save Changes”. Sampul diganti lewat ikon sampul yang terpisah.",
          "Publikasi (tombol “Publish” / “Publish Article” / “Publish all”) HANYA atas perintah Zero — jangan klik sendiri.",
        ],
        image: {
          src: "/static/panduan/newsroom-draft.svg",
          alt: "Contoh kartu berita yang belum dikirim, dengan catatan bahwa publikasi menunggu perintah Zero dan Queued berarti sudah menuju online.",
        },
      },
      {
        id: "compose-article",
        title: "Tulis artikel dengan Article Composer",
        steps: [
          "Buka “Article Composer” dari Intelligence Center.",
          "Tempel bahan mentah, klik “Compose Executive Brief” agar AI membantu menyusun draf, lalu cek fakta dan angkanya satu per satu.",
          "Klik “Edit” → “Save” bila perlu. Di bagian “Publish to Site”, jangan klik “Publish Article” tanpa perintah Zero.",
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
        problem: "Berita sudah kedaluwarsa.",
        fix: "Periksa tanggal kejadian, bukan tanggal draf. Jangan angkat berita lama seolah-olah kejadian baru.",
      },
      {
        problem: "Status artikel “Queued”.",
        fix: "“Queued” berarti artikel sudah dikirim dan sedang menuju online — bukan menunggu. Kalau terjadi tanpa perintah Zero, laporkan ke Zero segera.",
      },
    ],
  },
];

export function getDepartment(slug: string): GuideDepartment | undefined {
  return DEPARTMENTS.find((dept) => dept.slug === slug);
}
