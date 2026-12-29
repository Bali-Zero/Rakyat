import type { Language } from "./flow";

// Describe the interview, never maintain a second eligibility or pricing table.
export const GUIDE = {
  en: {
    title: "Visa Oracle · Indonesian visa options | Bali Zero",
    description:
      "Compare Indonesian visa options by purpose and length of stay. Check what to prepare and which questions need an adviser.",
    locale: "en_US",
    heading: "How Visa Oracle works",
    prepare:
      "Start with what you plan to do in Indonesia and how long you want to stay. Have your passport and any current stay permit handy. You can answer without entering your name or passport number.",
    limits:
      "The interview suggests options based on your answers. It does not check your documents or file an application. Indonesian Immigration makes the decision.",
    faq: "Frequently asked questions",
    questions: [
      [
        "What if I’m unsure?",
        "Choose “Not sure?” when available. If a missing detail affects your options, check it before you apply or discuss it with an adviser.",
      ],
      [
        "Will the first permit cover my whole trip?",
        "Compare your planned stay with the initial stay shown for each option. Check whether you need an extension and ask about its cost separately. An extension needs approval.",
      ],
      [
        "Can I work or join my family?",
        "Choose the activity you actually plan to do. For work, check where your employer is based and who pays you. For family, the relationship and your relative’s status in Indonesia matter.",
      ],
    ],
    tax: "What about tax residency?",
    referral: "Ask a tax adviser to review your circumstances.",
    link: "Bali Zero tax services",
    noScript:
      "Enable JavaScript to use the interview. You can still read this guide.",
  },
  id: {
    title: "Visa Oracle · Pilihan visa Indonesia | Bali Zero",
    description:
      "Bandingkan pilihan visa Indonesia sesuai tujuan dan lama tinggal. Periksa apa yang perlu disiapkan dan kapan Anda perlu berkonsultasi.",
    locale: "id_ID",
    heading: "Cara kerja Visa Oracle",
    prepare:
      "Mulailah dengan kegiatan yang Anda rencanakan di Indonesia dan berapa lama Anda ingin tinggal. Siapkan paspor dan izin tinggal yang masih berlaku, jika ada. Anda dapat menjawab tanpa memasukkan nama atau nomor paspor.",
    limits:
      "Pilihan yang ditampilkan mengikuti jawaban Anda. Visa Oracle tidak memeriksa dokumen atau mengajukan permohonan. Keputusan ada di tangan Imigrasi Indonesia.",
    faq: "Pertanyaan umum",
    questions: [
      [
        "Bagaimana jika saya belum yakin?",
        "Pilih “Tidak yakin?” jika tersedia. Jika informasi yang belum lengkap memengaruhi pilihan Anda, periksa kembali sebelum mengajukan permohonan atau diskusikan dengan konsultan.",
      ],
      [
        "Apakah izin tinggal awal mencakup seluruh perjalanan saya?",
        "Bandingkan rencana lama tinggal dengan masa tinggal awal setiap pilihan. Periksa apakah Anda perlu memperpanjang izin tinggal dan tanyakan biayanya secara terpisah. Perpanjangan memerlukan persetujuan.",
      ],
      [
        "Bisakah saya bekerja atau bergabung dengan keluarga?",
        "Pilih kegiatan yang benar-benar Anda rencanakan. Untuk bekerja, periksa lokasi perusahaan dan pihak yang membayar Anda. Untuk bergabung dengan keluarga, hubungan keluarga dan status kerabat Anda di Indonesia turut menentukan pilihan.",
      ],
    ],
    tax: "Bagaimana dengan status subjek pajak?",
    referral: "Mintalah konsultan pajak meninjau situasi Anda.",
    link: "Layanan pajak Bali Zero",
    noScript:
      "Aktifkan JavaScript untuk mengikuti wawancara. Anda tetap dapat membaca panduan ini.",
  },
} as const satisfies Record<Language, unknown>;
