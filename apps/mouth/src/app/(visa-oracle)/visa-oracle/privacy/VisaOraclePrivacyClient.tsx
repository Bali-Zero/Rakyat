"use client";

import { useState } from "react";
import type { Language } from "../_lib/flow";
import { LanguageToggle } from "../_components/LanguageToggle";
import { ThemeToggle, type OracleTheme } from "../_components/ThemeToggle";
import { useOracleVisitLocale } from "../_components/useOracleVisitLocale";
import { oracleInternalHref } from "../_lib/oracle-locale";

const COPY = {
  en: {
    back: "Back to Visa Oracle",
    eyebrow: "Visa Oracle privacy notice · Version 2026-12-06 · Effective 6 December 2026",
    title: "Your Visa Oracle data",
    intro:
      "Visa Oracle is a private decision-support tool. You can obtain a result without creating an account or giving us your name, phone, email, or passport number.",
    processingTitle: "Necessary evaluation",
    processing:
      "We process the structured answers you choose to provide to return the evaluation you requested. The legal basis is taking steps at your request before a possible service contract; it is not marketing consent.",
    retentionTitle: "Retention",
    retention:
      "A durable decision is retained for 30 days from evaluation. A safe-retry/idempotency record is retained for 24 hours. PII-free operational telemetry is retained for 90 days. The retention limit for product analytics without personal data is 365 days. An active, documented legal hold may suspend deletion for the affected record only.",
    telemetryTitle: "What telemetry excludes",
    telemetry:
      "When referral counts are enabled, Bali Zero counts how often visitors see an advisor referral, correct the filing channel, reach a supported result or open the WhatsApp link. Nuzantara stores daily totals by broad reason for up to 365 days. Opening the link does not tell us whether you sent a message. Telemetry may contain an event name, terminal state, time, and a hash of a random opaque reference. It must never contain raw answers, nationality, passport or family data, free text, or request/response payloads.",
    consentTitle: "WhatsApp and CRM are separate choices",
    consent:
      "You choose whether to open WhatsApp. For an assessment, the link and QR code open a draft with the result state and, when available, an assessment reference. To share interview answers, select each detail you want to share. The selection starts empty. You can copy the preview, paste it into the chat and review it before you send it. Creating a CRM record or contacting you through the CRM requires separate consent.",
    minorsTitle: "Protection for minors",
    minors:
      "A case involving a minor requires confirmed parent or guardian involvement. Without that confirmation, Visa Oracle sends the case to human review and does not automate a supported recommendation or handoff.",
    rightsTitle: "Your rights",
    rights:
      "You may request access, correction, restriction, withdrawal, or deletion. We acknowledge and action a valid request within 3 × 24 hours, subject only to a documented legal obligation or legal hold. We verify identity proportionately and do not place identity evidence in engineering logs.",
    contact: "Send a request to privacy@balizero.com",
    law: "Official UU No. 27 of 2022 source",
    enforce:
      "Visa Oracle cannot enter ENFORCE mode until its Data Protection Impact Assessment (DPIA) and independent production gates are approved.",
  },
  id: {
    back: "Kembali ke Visa Oracle",
    eyebrow: "Pemberitahuan privasi Visa Oracle · Versi 2026-12-06 · Berlaku 6 Desember 2026",
    title: "Data Visa Oracle Anda",
    intro:
      "Visa Oracle adalah alat bantu keputusan privat. Anda dapat memperoleh hasil tanpa membuat akun atau memberikan nama, nomor telepon, email, maupun nomor paspor.",
    processingTitle: "Evaluasi yang diperlukan",
    processing:
      "Kami memproses jawaban terstruktur yang Anda pilih untuk memberikan evaluasi yang Anda minta. Dasar pemrosesannya adalah langkah atas permintaan Anda sebelum kemungkinan kontrak layanan; ini bukan persetujuan pemasaran.",
    retentionTitle: "Retensi",
    retention:
      "Keputusan disimpan selama 30 hari sejak evaluasi. Catatan idempotensi untuk percobaan ulang yang aman disimpan selama 24 jam. Telemetri operasional tanpa PII dipertahankan selama 90 hari. Batas penyimpanan data analitik produk tanpa data pribadi adalah 365 hari. Legal hold yang aktif dan terdokumentasi hanya dapat menunda penghapusan catatan terkait.",
    telemetryTitle: "Data yang dilarang dalam telemetri",
    telemetry:
      "Saat penghitungan rujukan aktif, Bali Zero menghitung seberapa sering pengunjung melihat rujukan ke konsultan, memperbaiki jalur pengajuan, memperoleh hasil yang didukung, atau membuka tautan WhatsApp. Nuzantara menyimpan total harian berdasarkan alasan umum hingga 365 hari. Membuka tautan tidak memberi tahu kami apakah Anda mengirim pesan. Telemetri hanya dapat memuat nama peristiwa, status akhir, waktu, dan hash dari referensi acak yang tidak bermakna. Telemetri tidak boleh memuat jawaban mentah, kewarganegaraan, data paspor atau keluarga, teks bebas, maupun payload permintaan/hasil.",
    consentTitle: "WhatsApp dan CRM adalah pilihan terpisah",
    consent:
      "Anda memilih sendiri apakah ingin membuka WhatsApp. Untuk hasil asesmen, tautan dan kode QR membuka draf berisi status hasil dan, jika tersedia, referensi asesmen. Jika ingin membagikan jawaban wawancara, pilih sendiri setiap rincian. Awalnya semua pilihan kosong. Anda dapat menyalin pratinjau, menempelkannya ke percakapan, lalu memeriksanya sebelum mengirim. Pembuatan catatan CRM atau kontak melalui CRM memerlukan persetujuan terpisah.",
    minorsTitle: "Perlindungan anak",
    minors:
      "Kasus yang melibatkan anak memerlukan keterlibatan orang tua atau wali yang terkonfirmasi. Tanpa konfirmasi tersebut, Visa Oracle mengirim kasus ke peninjauan manusia dan tidak mengotomatiskan rekomendasi yang didukung maupun pengalihan.",
    rightsTitle: "Hak Anda",
    rights:
      "Anda dapat meminta akses, koreksi, pembatasan, penarikan persetujuan, atau penghapusan. Permintaan yang valid ditanggapi dan ditindaklanjuti dalam 3 × 24 jam, kecuali terdapat kewajiban hukum atau legal hold yang terdokumentasi. Identitas diverifikasi secara proporsional dan buktinya tidak dimasukkan ke log teknis.",
    contact: "Kirim permintaan ke privacy@balizero.com",
    law: "Sumber resmi UU Nomor 27 Tahun 2022",
    enforce:
      "Visa Oracle tidak dapat masuk ke mode ENFORCE sebelum Data Protection Impact Assessment (DPIA) dan gate produksi independen disetujui.",
  },
} as const;

export interface VisaOraclePrivacyClientProps {
  initialLanguage: Language;
}

export function VisaOraclePrivacyClient({
  initialLanguage,
}: VisaOraclePrivacyClientProps) {
  const [language, setLanguage] = useState<Language>(initialLanguage);
  useOracleVisitLocale(language, setLanguage);
  const [theme, setTheme] = useState<OracleTheme>("light");
  const copy = COPY[language];

  return (
    <div className="oracle-root" data-oracle-theme={theme} data-funnel="visa">
      <div className="oracle-shell">
        <header className="oracle-topbar oracle-policy__topbar">
          <a
            className="oracle-question__back"
            href={oracleInternalHref("/visa-oracle", language)}
          >
            {copy.back}
          </a>
          <div className="oracle-topbar__actions">
            <LanguageToggle language={language} onChange={setLanguage} />
            <ThemeToggle
              language={language}
              theme={theme}
              onChange={setTheme}
            />
          </div>
        </header>

        <main className="oracle-policy">
          <p className="oracle-eyebrow">{copy.eyebrow}</p>
          <h1>{copy.title}</h1>
          <p className="oracle-policy__intro">{copy.intro}</p>

          <section>
            <h2>{copy.processingTitle}</h2>
            <p>{copy.processing}</p>
          </section>
          <section>
            <h2>{copy.retentionTitle}</h2>
            <p>{copy.retention}</p>
          </section>
          <section>
            <h2>{copy.telemetryTitle}</h2>
            <p>{copy.telemetry}</p>
          </section>
          <section>
            <h2>{copy.consentTitle}</h2>
            <p>{copy.consent}</p>
          </section>
          <section>
            <h2>{copy.minorsTitle}</h2>
            <p>{copy.minors}</p>
          </section>
          <section>
            <h2>{copy.rightsTitle}</h2>
            <p>{copy.rights}</p>
            <p className="oracle-policy__actions">
              <a href="mailto:privacy@balizero.com">{copy.contact}</a>
              <a
                href="https://www.peraturan.go.id/id/uu-no-27-tahun-2022"
                target="_blank"
                rel="noopener noreferrer"
              >
                {copy.law}
              </a>
            </p>
          </section>

          <aside className="oracle-unverified" role="note">
            {copy.enforce}
          </aside>
        </main>
      </div>
    </div>
  );
}
