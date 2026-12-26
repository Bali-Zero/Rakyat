import type { VoaLocale } from "./voa-locale";

/**
 * GARUDA VOA — the eligibility wizard's copy, in both languages it can speak.
 *
 * EN is canonical: its object literal defines the key set, and `id` is typed
 * `Record<VoaCopyKey, string>`, so a missing or extra Indonesian key is a
 * TypeScript error at build time — the same shape Visa Oracle v2 uses
 * (`(visa-oracle)/visa-oracle/_lib/i18n.ts`), reused rather than reinvented.
 * `voa-i18n.parity.guard.test.tsx` re-checks it at runtime, and additionally
 * checks the thing types cannot see: an Indonesian value left equal to its
 * English original.
 *
 * REGISTER (inherited from the Visa Oracle ID dictionary, same customer, same
 * subject): warm-formal, "Anda" never "kamu", Imigrasi's own terminology, and
 * "Visa on Arrival" kept verbatim because that is the name printed on the
 * permit — never a lowercase paraphrase (`voa-copy.guard.test.ts` convicts
 * one the day it is typed).
 *
 * This file is scanned by `voa-copy.guard.test.ts` exactly like the screens
 * themselves: moving copy OUT of `page.tsx` and into a dictionary must not
 * move it out of the banned-claims guard's sight. That is the cicatrix
 * family #3 trap (a guard that changes what it reads loses an assertion in
 * silence), and the guard's SCREEN_FILES list names this file for that reason.
 */

const en = {
  "frame.title": "Visa on Arrival",
  "frame.subtitle":
    "Check your eligibility for Indonesia and see your all-inclusive price before you apply.",
  "hero.wa.line": "Need help?",
  "payment.assisted":
    "Online payment is currently unavailable. Our team can help you finish on WhatsApp.",
  "payment.online": "Review your details and price before you pay.",
  "prep.title": "Documents to prepare",
  "prep.passport":
    "New visa · National passport valid for at least six months from arrival.",
  "prep.portrait":
    "New visa · A separate colour portrait taken in the last year.",
  "prep.stay":
    "Extension · Have your passport, current stay permit and local address with postcode ready.",
  "prep.ticket": "A colour copy of your return or onward ticket.",
  "prep.upload":
    "The next upload is for your passport page only. Keep the other files ready for review.",
  "prep.visit":
    "Extensions require an in-person photo and interview at the immigration office for your local address.",
  "quote.total": "Total for your application",
  "quote.title": "Your Visa on Arrival quote",
  "quote.about":
    "Bali Zero service and applicable government fees are included.",
  "quote.loading": "Checking your quote…",
  "quote.missing":
    "We couldn’t load your quote. Open your original browser or check again.",
  "quote.restart": "Check again",
  "quote.help": "Ask about your application",
  "quote.contact":
    "We can help you find the next step. Keep your passport details private.",
  "quote.noCharge": "No payment was taken here.",
  "quote.inclusive": "All-inclusive.",
  "quote.ref": "Reference",
  "quote.assist": "Finish with our team",
  "quote.message":
    "Hi Bali Zero, please help me with my Visa on Arrival check.",
  "validate.travellers": "Enter a whole number of travellers, starting at 1.",
  "dates.entryPast": "When did you enter Indonesia?",
  "hero.wa.cta": "Talk to us on WhatsApp",
  "hero.wa.message": "Hi Bali Zero, I'd like help with a Visa on Arrival.",

  "step.case.title": "Your case",
  "step.case.question": "What are you here for?",
  "case.issuance.label": "Get a new Visa on Arrival",
  "case.issuance.hint": "First time, or a fresh entry",
  "case.extension.label": "Extend a Visa on Arrival I already have",
  "case.extension.hint": "You're already in Indonesia",

  "step.purpose.title": "Purpose",
  "step.purpose.question": "Why are you travelling?",
  "purpose.tourism": "Tourism",
  "purpose.family": "Visiting family",
  "purpose.transit": "Transit",
  "purpose.business-meeting": "A business meeting",

  "step.trip.title": "About you",
  "trip.nationality.question": "What's your nationality?",
  "trip.nationality.aria": "Nationality",
  "trip.nationality.placeholder": "Select one…",
  "nationality.USA": "United States",
  "nationality.GBR": "United Kingdom",
  "nationality.ITA": "Italy",
  "nationality.DEU": "Germany",
  "nationality.FRA": "France",
  "nationality.AUS": "Australia",
  "nationality.CAN": "Canada",
  "nationality.NLD": "Netherlands",
  "nationality.SGP": "Singapore",
  "trip.travellers.question": "How many travellers on this application?",
  "trip.travellers.aria": "Number of travellers",
  "trip.selfPay": "I am paying for this application myself",
  "trip.single": "{nationality} · 1 traveller",
  "trip.summary": "{nationality} · {travellers} travellers",

  "step.dates.title": "Dates",
  "step.dates.summary": "Confirmed",
  "dates.entry.question": "When will you arrive in Indonesia?",
  "dates.entry.aria": "Entry date",
  "dates.passport.question": "Passport expiry date",
  "dates.passport.aria": "Passport expiry date",
  "dates.voaExpiry.question": "When does your current Visa on Arrival expire?",
  "dates.voaExpiry.aria": "Current Visa on Arrival expiry date",
  "dates.extensionUsed": "I have already extended this Visa on Arrival once",
  "dates.retention":
    "I understand how my answers are stored and that I can delete this check any time.",
  "dates.retention.aria": "Storage and deletion notice acknowledgement",

  "validate.pickOne": "Pick one.",
  "validate.pickNationality": "Pick a nationality.",
  "validate.bothDates": "Both dates are needed.",
  "validate.voaExpiry": "Your current Visa on Arrival's expiry date is needed.",
  "validate.retention": "Please confirm you've read the storage notice.",

  "status.checking": "Checking…",
  "error.eligibility.lead":
    "We couldn't check eligibility right now. Please try again, or ",
  "error.eligibility.link": "message us on WhatsApp",

  "wizard.stepOf": "Step {current} of {total}",
  "wizard.back": "Back",
  "wizard.next": "Next",
  "wizard.finish": "See result",

  // --- verdict leg (ACCEPT path, Safe Clock, what happens next) -------------
  "verdict.office.confirm":
    "I’m filing my extension at Ngurah Rai Immigration.",
  "verdict.office.help":
    "Filing elsewhere or unsure? Ask our visa team to confirm your deadline.",
  "verdict.decline.stamp": "This check did not start a visa application.",
  "next.application.file":
    "We review the details and submit your application to Immigration.",
  "next.application.timing":
    "We cannot promise a processing time. Check your travel dates with our team before paying.",
  "next.application.check":
    "Make sure the details match your passport. Tell us about any corrections before we submit.",
  "verdict.title": "Visa on Arrival",
  "verdict.notFound":
    "We couldn't find this check. It may have expired, or the link is wrong.",
  "verdict.networkError": "Network error. Please try again.",
  "verdict.deleted.subtitle": "This check has been deleted.",
  "verdict.startAgain": "Start again →",
  "verdict.or": "or",
  "verdict.loading.subtitle": "Checking your case…",
  "verdict.loading.body": "One moment.",
  "verdict.accept.title": "Visa on Arrival — you're eligible",
  "verdict.accept.subtitle":
    "What we found, what it costs, and what happens next.",
  "verdict.accept.subtitleNoDeadline":
    "We'll confirm your exact filing deadline before you pay.",
  "verdict.accept.priceFooter":
    "One all-inclusive price. Government fees, where they apply, are never billed separately from this figure.",
  "verdict.stamp.aria": "Eligible to apply — {price}",
  "verdict.share.title": "Bali Zero — Visa on Arrival",
  "share.group": "Share the Visa on Arrival check",
  "share.note": "The link opens a new check without your answers or result.",
  "share.copy": "Copy link",
  "share.copied": "Copied ✓",
  "share.manual": "Select the link below and copy it manually.",
  "verdict.human.headline": "Have a question before you apply?",
  "verdict.human.description":
    "Talk through your dates and documents with our visa team.",
  "verdict.human.cta": "Continue on WhatsApp →",
  "verdict.wa.priceLabel": "Price",
  "verdict.wa.deadlineMsg":
    "Hi Bali Zero, I'd like to check my Visa on Arrival filing deadline.",
  "verdict.wa.beforePayMsg":
    "Hi Bali Zero, I have a question about my Visa on Arrival before I pay.",

  "verdict.decline.subtitle":
    "We can help you choose a different way to apply.",
  "verdict.decline.oracle": "Try Visa Match →",
  "verdict.decline.wa": "Continue on WhatsApp →",
  "verdict.decline.wa.message":
    "Hi Bali Zero, I checked the Visa on Arrival online and would like help with my case.",
  "verdict.decline.share.title": "Bali Zero — Visa on Arrival check",
  "verdict.error.wa": "message us on WhatsApp",

  "entry.edit": "Check or change email",
  "entry.inbox": "Check your inbox",
  "entry.help":
    "No email yet? Check your spam folder or check the address you entered.",
  "auth.invalid.help":
    "Return to your result to request a fresh link. If you no longer have that page, start a new check.",
  "entry.heading": "Start your application",
  "entry.sent":
    "Open the link in your email within 15 minutes. We’ll ask you to confirm which application to open before you upload your passport.",
  "entry.body":
    "Use an email address only you can open. Your one-time link is valid for 15 minutes. You can review your passport details before continuing.",
  "entry.emailLabel": "Your email",
  "entry.emailPlaceholder": "you@example.com",
  "entry.sending": "Sending…",
  "entry.submit": "Email me the link →",
  "entry.error": "Something went wrong. Please try again.",

  "delete.cta": "Delete this check",
  "delete.error": "Couldn't delete this check. Please try again.",
  "delete.retry": "Try again",
  "delete.confirm": "Delete this check? This can't be undone.",
  "delete.deleting": "Deleting…",
  "delete.yes": "Yes, delete",
  "delete.cancel": "Cancel",

  "clock.aria": "Filing deadline",
  "clock.passed.word":
    "The published filing day at Ngurah Rai for this check has passed.",
  "clock.passed.date": "It was {day}.",
  "clock.passed.note":
    "A consultant can tell you what your options are from here — it depends on details this form never asked for.",
  "clock.passed.cta": "Message the visa desk",
  "clock.unit.ample": "days to file",
  "clock.unit.soon": "days left to file",
  "clock.unit.one": "day left to file",
  "clock.today": "Today",
  "clock.date.today": "is the last published filing day at Ngurah Rai — {day}.",
  "clock.date.normal":
    "{day} at Ngurah Rai — the counter's published deadline.",
  "clock.note":
    "This is the one date we publish, and it is the one Ngurah Rai publishes. Filing at another office runs on that office's own deadline.",
  "clock.handoff": "Filing somewhere else?",

  "next.heading": "What happens next",
  "next.limits.heading": "What we cannot promise",
  "next.step1":
    "Upload the page of your passport with your photo. Check that all four corners are visible.",
  "next.assisted.payment":
    "Confirm the total with our team before paying. Your quote includes our service and the applicable government fee.",
  "next.step2":
    "Check the total before you pay. It includes our service and the applicable government fee.",
  "next.step3":
    "We prepare your application for Ngurah Rai Immigration using the date above as the filing deadline.",
  "next.step3.noDeadline":
    "We confirm the filing office and deadline with you, then submit your application.",
  "next.step4":
    "Track your application online. We’ll email you when its status changes.",
  "next.limit1":
    "The decision is Immigration's, not ours. We check your documents and submit your application.",
  "next.limit2":
    "The published filing deadline is the last day to apply. It does not predict when you’ll receive a decision.",
  "next.limit2.noDeadline":
    "We confirm the published filing deadline before you pay. Immigration decides how long processing takes.",
  "next.limit3":
    "The deadline applies to Ngurah Rai only. If you’re filing elsewhere, ask us to check your local office’s deadline.",
  "next.limit3.noDeadline":
    "Filing deadlines vary by office. Tell us where you’re staying so we can check the right one.",
  "next.ask": "Ask us anything before you pay",

  // --- the magic-link door (a SERVER component, reached from an email) -----
  "auth.continue.heading": "Continue your application",
  "auth.continue.lead":
    "Check the address below. Next, you can take a photo of your passport or choose one from your device.",
  "auth.continue.whose":
    "This link opens the application for {email}. If this address is not yours, close this page.",
  "auth.continue.cta": "Continue",
  "auth.invalid.heading": "This link has been used or has expired.",
  "auth.invalid.cta": "Start a new check",

  // --- DECLINE education (owner decision 5 / constraint 5b) -----------------
  // One key per (reason code x sentence). The three sentences are a fixed
  // shape — mirror what the customer declared, name what the permit does not
  // allow, then the way forward — and they are kept per-code rather than
  // shared so two codes can diverge without a caller noticing.
  "decline.purpose.tourism": "tourism",
  "decline.purpose.family": "visiting family",
  "decline.purpose.transit": "transit",
  "decline.purpose.business-meeting": "a business meeting",
  "decline.case.issuance": "get a new Visa on Arrival",
  "decline.case.extension": "extend a Visa on Arrival you already hold",

  "decline.NATIONALITY_NOT_ELIGIBLE.mirror":
    "You told us you hold a passport from {nationality}.",
  "decline.NATIONALITY_NOT_ELIGIBLE.forbids":
    "The Visa on Arrival is not issued to your nationality — no online form changes that.",
  "decline.NATIONALITY_NOT_ELIGIBLE.alternative":
    "Our Visa Match tool checks your case against every Bali Zero visa route in under a minute and tells you which one fits.",
  "decline.PURPOSE_NOT_ELIGIBLE.mirror":
    "You told us you're coming for {purpose}.",
  "decline.PURPOSE_NOT_ELIGIBLE.forbids":
    "This online form only takes simple tourism trips, so it can't file yours.",
  "decline.PURPOSE_NOT_ELIGIBLE.alternative":
    "Our Visa Match tool matches your real purpose to the right visa and its cost.",
  "decline.GROUP_CASE.mirror":
    "You told us you're travelling with {travellers} people on this application.",
  "decline.GROUP_CASE.forbids":
    "This online form only files one passport at a time — it can't submit a group together.",
  "decline.GROUP_CASE.alternative":
    "A consultant can open and track every passport in your group side by side.",
  "decline.PASSPORT_TYPE.mirror":
    "You told us about the passport you're travelling on.",
  "decline.PASSPORT_TYPE.forbids":
    "That passport type needs a manual check before we can confirm the Visa on Arrival applies.",
  "decline.PASSPORT_TYPE.alternative":
    "A consultant can verify it with you directly.",
  "decline.PASSPORT_VALIDITY.mirror":
    "You told us your passport's expiry date.",
  "decline.PASSPORT_VALIDITY.forbids":
    "The Visa on Arrival needs more validity left on the passport than yours currently has.",
  "decline.PASSPORT_VALIDITY.alternative":
    "Renew the passport and run this check again — or a consultant can confirm the exact margin you need.",
  "decline.NOT_SELF_PAY.mirror":
    "You told us someone else is paying for this application.",
  "decline.NOT_SELF_PAY.forbids":
    "The online checkout is only for travellers who pay for their own application.",
  "decline.NOT_SELF_PAY.alternative":
    "A consultant can take a third-party payment for you.",
  "decline.EXTENSION_ALREADY_USED.mirror": "You told us you want to {case}.",
  "decline.EXTENSION_ALREADY_USED.forbids":
    "A Visa on Arrival can only be extended once, and yours already has been.",
  "decline.EXTENSION_ALREADY_USED.alternative":
    "Our Visa Match tool can find the visa that fits a longer stay from here.",
  "decline.EXTENSION_EXCEEDS_MAX_STAY.mirror":
    "You told us you want to {case}.",
  "decline.EXTENSION_EXCEEDS_MAX_STAY.forbids":
    "That extension would take your stay past the maximum the Visa on Arrival allows.",
  "decline.EXTENSION_EXCEEDS_MAX_STAY.alternative":
    "Our Visa Match tool can find the right visa for the length of stay you actually need.",
  "decline.EXTENSION_DATES_INCONSISTENT.mirror":
    "You told us you want to {case}.",
  "decline.EXTENSION_DATES_INCONSISTENT.forbids":
    "The dates you gave do not fit together: an extension needs an entry date that is not in the future and a printed expiry date on or after it.",
  "decline.EXTENSION_DATES_INCONSISTENT.alternative":
    "Check your entry date and the expiry date printed on your Visa on Arrival, then try again.",
  "decline.FEEDBACK_REQUIRED.mirror":
    "Something in your answers needs a closer look.",
  "decline.FEEDBACK_REQUIRED.forbids":
    "We can't confirm eligibility automatically for this case.",
  "decline.FEEDBACK_REQUIRED.alternative":
    "A consultant can review it with you directly.",
  "decline.URGENT_CASE.mirror": "You told us this case is time-sensitive.",
  "decline.URGENT_CASE.forbids":
    "The standard online timeline can't be safely compressed further.",
  "decline.URGENT_CASE.alternative":
    "A consultant can work an urgent case by hand.",
  "decline.SPECIAL_PASSPORT.mirror":
    "You told us about the passport you're travelling on.",
  "decline.SPECIAL_PASSPORT.forbids":
    "Diplomatic and service passports are handled outside the standard Visa on Arrival flow.",
  "decline.SPECIAL_PASSPORT.alternative":
    "A consultant can route it correctly.",
  "decline.PRIOR_ISSUE.mirror":
    "You told us about your prior visit to Indonesia.",
  "decline.PRIOR_ISSUE.forbids":
    "That history needs a case review before the Visa on Arrival can be confirmed.",
  "decline.PRIOR_ISSUE.alternative":
    "A consultant can review it with you directly.",
  "decline.FASTLANE_REQUEST.mirror":
    "You asked about the airport fast-lane service.",
  "decline.FASTLANE_REQUEST.forbids":
    "That's a separate service from the Visa on Arrival itself.",
  "decline.FASTLANE_REQUEST.alternative":
    "A consultant can set up both for you together.",
  "decline.EXPIRY_UNKNOWN.mirror":
    "We didn't get the expiry date of your Visa on Arrival.",
  "decline.EXPIRY_UNKNOWN.forbids":
    "We can't confirm the extension without that date.",
  "decline.EXPIRY_UNKNOWN.alternative":
    "Check the expiry date printed on your Visa on Arrival and try again, or send it to a consultant.",
  "decline.EXPIRES_TOO_SOON.mirror":
    "You told us when your Visa on Arrival expires.",
  "decline.EXPIRES_TOO_SOON.forbids":
    "There isn't enough time left on it to file the extension through this online form.",
  "decline.EXPIRES_TOO_SOON.alternative":
    "Don't wait: contact a consultant now, and they can look at your case by hand.",
  "decline.ARRIVAL_TOO_SOON.mirror": "You told us your arrival date.",
  "decline.ARRIVAL_TOO_SOON.forbids":
    "The last day we could take that arrival date online has passed.",
  "decline.ARRIVAL_TOO_SOON.alternative":
    "A consultant can look at the same case by hand.",
  "decline.ARRIVAL_TOO_FAR.mirror": "You told us your arrival date.",
  "decline.ARRIVAL_TOO_FAR.forbids":
    "It's too far ahead: an online Visa on Arrival issued today would no longer be valid when you land.",
  "decline.ARRIVAL_TOO_FAR.alternative":
    "Come back closer to your travel date, or ask a consultant to watch it for you.",
  "decline.ARRIVAL_DATE_UNCONFIRMED.mirror": "You told us your arrival date.",
  "decline.ARRIVAL_DATE_UNCONFIRMED.forbids":
    "It falls outside the period we've currently confirmed with the authorities.",
  "decline.ARRIVAL_DATE_UNCONFIRMED.alternative":
    "A consultant can tell you as soon as that period is confirmed.",
  "decline.ELIGIBILITY_UNCONFIRMED.mirror":
    "We tried to confirm your eligibility just now.",
  "decline.ELIGIBILITY_UNCONFIRMED.forbids":
    "Our records for this check aren't fresh enough for us to promise a price or a date.",
  "decline.ELIGIBILITY_UNCONFIRMED.alternative":
    "A consultant can confirm your case by hand right away.",
  "decline.generic.mirror": "We looked at the answers you just gave us.",
  "decline.generic.forbids":
    "We can't confirm a Visa on Arrival for this check right now.",
  "decline.generic.alternative":
    "A consultant can look at your case by hand right away.",
  /**
   * Lead context, not customer copy: these two travel to the CRM with a
   * WhatsApp lead (`WhatsAppLeadButton`), where a Bahasa label would split
   * one funnel's leads into two spellings. English on purpose, in both
   * columns — the parity guard's `SAME_BY_DESIGN` list names them.
   */
  "lead.context.pageLabel": "Page",
  "lead.context.pageValue": "Visa on Arrival — eligibility wizard",
  /**
   * The failed/expired order panel on the tracker. `safetyBody` carries the
   * safety instruction (money may already have left: talk to us BEFORE paying
   * again) and must keep that meaning in both columns.
   */
  "order.closed.failed.heading": "This checkout couldn't be completed.",
  "order.closed.expired.heading": "This checkout session expired.",
  "order.closed.assisted":
    "Online payment is currently unavailable. If your bank shows a debit, contact us first. A consultant can verify your payment status before you try again.",
  "order.closed.safetyBody":
    "If money has already left your account, contact us first: a consultant can verify your payment status before you try again. Otherwise you can start a new checkout from the same check.",
  "order.closed.payAgain": "Pay again",
} as const;

export type VoaCopyKey = keyof typeof en;

const id: Record<VoaCopyKey, string> = {
  "frame.title": "Visa on Arrival",
  "frame.subtitle":
    "Cek kelayakan Anda untuk masuk ke Indonesia dan lihat harga lengkap sebelum mengajukan permohonan.",
  "hero.wa.line": "Perlu bantuan?",
  "payment.assisted":
    "Pembayaran online belum tersedia. Tim kami dapat membantu Anda menyelesaikan permohonan melalui WhatsApp.",
  "payment.online": "Periksa data dan harga Anda sebelum membayar.",
  "prep.title": "Dokumen yang perlu disiapkan",
  "prep.passport":
    "Visa baru · Paspor kebangsaan yang masih berlaku minimal enam bulan sejak kedatangan.",
  "prep.portrait":
    "Visa baru · Pasfoto berwarna terpisah yang diambil dalam setahun terakhir.",
  "prep.stay":
    "Perpanjangan · Siapkan paspor, izin tinggal saat ini, serta alamat tempat menginap dan kode pos.",
  "prep.ticket":
    "Salinan berwarna tiket pulang atau tiket terusan ke negara lain.",
  "prep.upload":
    "Pada tahap unggah, cukup kirim halaman identitas paspor. Siapkan berkas lainnya untuk pemeriksaan.",
  "prep.visit":
    "Untuk perpanjangan, Anda wajib datang untuk foto dan wawancara di kantor imigrasi sesuai alamat tempat menginap.",
  "quote.total": "Total biaya permohonan Anda",
  "quote.title": "Rincian biaya Visa on Arrival Anda",
  "quote.about":
    "Sudah termasuk layanan Bali Zero dan biaya pemerintah yang berlaku.",
  "quote.loading": "Memeriksa rincian biaya Anda…",
  "quote.missing":
    "Rincian biaya tidak dapat dimuat. Buka peramban semula atau periksa kembali.",
  "quote.restart": "Periksa kembali",
  "quote.help": "Tanyakan tentang permohonan Anda",
  "quote.contact":
    "Kami dapat membantu menentukan langkah berikutnya. Jaga kerahasiaan data paspor Anda.",
  "quote.noCharge": "Belum ada pembayaran di halaman ini.",
  "quote.inclusive": "Semua biaya sudah termasuk.",
  "quote.ref": "Referensi",
  "quote.assist": "Lanjutkan bersama tim kami",
  "quote.message":
    "Halo Bali Zero, mohon bantu saya dengan pengecekan Visa on Arrival.",
  "validate.travellers":
    "Masukkan jumlah pelancong dalam bilangan bulat, minimal 1.",
  "dates.entryPast": "Kapan Anda masuk ke Indonesia?",
  "hero.wa.cta": "Hubungi kami di WhatsApp",
  "hero.wa.message":
    "Halo Bali Zero, saya ingin dibantu untuk Visa on Arrival.",

  "step.case.title": "Keperluan Anda",
  "step.case.question": "Apa yang Anda perlukan?",
  "case.issuance.label": "Mengurus Visa on Arrival baru",
  "case.issuance.hint": "Pertama kali, atau kedatangan baru",
  "case.extension.label":
    "Memperpanjang Visa on Arrival yang sudah saya miliki",
  "case.extension.hint": "Anda sudah berada di Indonesia",

  "step.purpose.title": "Tujuan",
  "step.purpose.question": "Apa tujuan perjalanan Anda?",
  "purpose.tourism": "Wisata",
  "purpose.family": "Mengunjungi keluarga",
  "purpose.transit": "Transit",
  "purpose.business-meeting": "Rapat bisnis",

  "step.trip.title": "Tentang Anda",
  "trip.nationality.question": "Apa kewarganegaraan Anda?",
  "trip.nationality.aria": "Kewarganegaraan",
  "trip.nationality.placeholder": "Pilih salah satu…",
  "nationality.USA": "Amerika Serikat",
  "nationality.GBR": "Inggris",
  "nationality.ITA": "Italia",
  "nationality.DEU": "Jerman",
  "nationality.FRA": "Prancis",
  "nationality.AUS": "Australia",
  "nationality.CAN": "Kanada",
  "nationality.NLD": "Belanda",
  "nationality.SGP": "Singapura",
  "trip.travellers.question": "Berapa orang dalam permohonan ini?",
  "trip.travellers.aria": "Jumlah pemohon",
  "trip.selfPay": "Saya membayar permohonan ini sendiri",
  "trip.single": "{nationality} · 1 orang",
  "trip.summary": "{nationality} · {travellers} orang",

  "step.dates.title": "Tanggal",
  "step.dates.summary": "Terkonfirmasi",
  "dates.entry.question": "Kapan Anda akan tiba di Indonesia?",
  "dates.entry.aria": "Tanggal kedatangan",
  "dates.passport.question": "Masa berlaku paspor",
  "dates.passport.aria": "Masa berlaku paspor",
  "dates.voaExpiry.question":
    "Kapan masa berlaku Visa on Arrival Anda saat ini habis?",
  "dates.voaExpiry.aria": "Masa berlaku Visa on Arrival saat ini",
  "dates.extensionUsed":
    "Saya sudah pernah memperpanjang Visa on Arrival ini satu kali",
  "dates.retention":
    "Saya memahami cara jawaban saya disimpan dan bahwa saya dapat menghapus data pengecekan ini kapan saja.",
  "dates.retention.aria":
    "Persetujuan pemberitahuan penyimpanan dan penghapusan",

  "validate.pickOne": "Pilih salah satu.",
  "validate.pickNationality": "Pilih kewarganegaraan.",
  "validate.bothDates": "Kedua tanggal harus diisi.",
  "validate.voaExpiry":
    "Masa berlaku Visa on Arrival Anda saat ini harus diisi.",
  "validate.retention":
    "Mohon konfirmasi bahwa Anda sudah membaca pemberitahuan penyimpanan.",

  "status.checking": "Memeriksa…",
  "error.eligibility.lead":
    "Kami belum dapat memeriksa kelayakan saat ini. Silakan coba lagi, atau ",
  "error.eligibility.link": "hubungi kami di WhatsApp",

  "wizard.stepOf": "Langkah {current} dari {total}",
  "wizard.back": "Kembali",
  "wizard.next": "Lanjut",
  "wizard.finish": "Lihat hasil",

  // --- verdict leg ----------------------------------------------------------
  "verdict.office.confirm":
    "Saya mengajukan perpanjangan di Kantor Imigrasi Ngurah Rai.",
  "verdict.office.help":
    "Mengajukan di tempat lain atau belum yakin? Tanyakan batas waktu Anda kepada tim visa kami.",
  "verdict.decline.stamp": "Pengecekan ini belum memulai permohonan visa.",
  "next.application.file":
    "Kami memeriksa data Anda dan mengajukan permohonan ke Imigrasi.",
  "next.application.timing":
    "Kami tidak dapat menjanjikan waktu pemrosesan. Konfirmasikan tanggal perjalanan Anda dengan tim kami sebelum membayar.",
  "next.application.check":
    "Pastikan data sesuai dengan paspor Anda. Beri tahu kami jika ada koreksi sebelum permohonan diajukan.",
  "verdict.title": "Visa on Arrival",
  "verdict.notFound":
    "Kami tidak dapat menemukan pengecekan ini. Mungkin sudah kedaluwarsa, atau tautannya keliru.",
  "verdict.networkError": "Gangguan jaringan. Silakan coba lagi.",
  "verdict.deleted.subtitle": "Pengecekan ini sudah dihapus.",
  "verdict.startAgain": "Mulai lagi →",
  "verdict.or": "atau",
  "verdict.loading.subtitle": "Memeriksa kasus Anda…",
  "verdict.loading.body": "Sebentar ya.",
  "verdict.accept.title": "Visa on Arrival — Anda memenuhi syarat",
  "verdict.accept.subtitle":
    "Apa yang kami temukan, berapa biayanya, dan apa yang terjadi selanjutnya.",
  "verdict.accept.subtitleNoDeadline":
    "Kami akan memastikan batas akhir pengajuan Anda sebelum Anda membayar.",
  "verdict.accept.priceFooter":
    "Satu harga yang sudah termasuk semua. Biaya pemerintah, jika berlaku, tidak pernah ditagih terpisah dari angka ini.",
  // "Approved" here is the ELIGIBILITY verdict, not an immigration decision.
  // "Disetujui" would read as the second in Bahasa, on a screen whose whole
  // job is to say Immigration decides — so the stamp says "memenuhi syarat".
  "verdict.stamp.aria": "Memenuhi syarat — {price}",
  "verdict.share.title": "Bali Zero — Visa on Arrival",
  "share.group": "Bagikan pengecekan Visa on Arrival",
  "share.note":
    "Tautan ini membuka pengecekan baru tanpa jawaban Anda atau hasil sebelumnya.",
  "share.copy": "Salin tautan",
  "share.copied": "Tersalin ✓",
  "share.manual": "Pilih tautan di bawah ini lalu salin secara manual.",
  "verdict.human.headline": "Ada pertanyaan sebelum mengajukan permohonan?",
  "verdict.human.description":
    "Diskusikan tanggal perjalanan dan dokumen Anda dengan tim visa kami.",
  "verdict.human.cta": "Lanjut di WhatsApp →",
  "verdict.wa.priceLabel": "Price",
  "verdict.wa.deadlineMsg":
    "Halo Bali Zero, saya ingin memastikan batas akhir pengajuan Visa on Arrival saya.",
  "verdict.wa.beforePayMsg":
    "Halo Bali Zero, saya ada pertanyaan tentang Visa on Arrival saya sebelum membayar.",

  "verdict.decline.subtitle":
    "Kami dapat membantu Anda memilih cara lain untuk mengajukan permohonan.",
  "verdict.decline.oracle": "Coba Visa Match →",
  "verdict.decline.wa": "Lanjut di WhatsApp →",
  "verdict.decline.wa.message":
    "Halo Bali Zero, saya sudah mengecek Visa on Arrival secara online dan ingin dibantu untuk kasus saya.",
  "verdict.decline.share.title": "Bali Zero — pengecekan Visa on Arrival",
  "verdict.error.wa": "hubungi kami di WhatsApp",

  "entry.edit": "Periksa atau ubah email",
  "entry.inbox": "Periksa kotak masuk Anda",
  "entry.help":
    "Email belum diterima? Periksa folder spam atau alamat email yang Anda masukkan.",
  "auth.invalid.help":
    "Kembali ke hasil pengecekan untuk meminta tautan baru. Jika halaman itu sudah tertutup, mulai pengecekan baru.",
  "entry.heading": "Mulai permohonan Anda",
  "entry.sent":
    "Cek email Anda untuk tautan lanjutan — berlaku 15 menit. Saat dibuka, Anda diminta memastikan permohonan mana yang dibuka, lalu dibawa ke halaman unggah paspor.",
  "entry.body":
    "Kami mengirim tautan sekali pakai lewat email — tanpa kata sandi. Tautan itu membuka halaman unggah Anda dan kedaluwarsa dalam 15 menit, jadi kirim ke kotak masuk yang hanya Anda baca.",
  "entry.emailLabel": "Email Anda",
  "entry.emailPlaceholder": "you@example.com",
  "entry.sending": "Mengirim…",
  "entry.submit": "Kirimkan tautannya →",
  "entry.error": "Terjadi kesalahan. Silakan coba lagi.",

  "delete.cta": "Hapus pengecekan ini",
  "delete.error": "Tidak bisa menghapus pengecekan ini. Silakan coba lagi.",
  "delete.retry": "Coba lagi",
  "delete.confirm": "Hapus pengecekan ini? Tindakan ini tidak bisa dibatalkan.",
  "delete.deleting": "Menghapus…",
  "delete.yes": "Ya, hapus",
  "delete.cancel": "Batal",

  "clock.aria": "Batas akhir pengajuan",
  "clock.passed.word":
    "Hari pengajuan yang dipublikasikan di Ngurah Rai untuk pengecekan ini sudah lewat.",
  "clock.passed.date": "Yaitu {day}.",
  "clock.passed.note":
    "Konsultan dapat menjelaskan pilihan Anda dari titik ini — itu bergantung pada detail yang tidak pernah ditanyakan formulir ini.",
  "clock.passed.cta": "Hubungi tim visa",
  "clock.unit.ample": "hari untuk mengajukan",
  "clock.unit.soon": "hari tersisa untuk mengajukan",
  "clock.unit.one": "hari tersisa untuk mengajukan",
  "clock.today": "Hari ini",
  "clock.date.today":
    "adalah hari pengajuan terakhir yang dipublikasikan di Ngurah Rai — {day}.",
  "clock.date.normal":
    "{day} di Ngurah Rai — batas akhir yang dipublikasikan loket.",
  "clock.note":
    "Ini satu-satunya tanggal yang kami publikasikan, dan itu tanggal yang dipublikasikan Ngurah Rai. Pengajuan di kantor lain mengikuti batas akhir kantor tersebut.",
  "clock.handoff": "Mengajukan di tempat lain?",

  "next.heading": "Yang terjadi selanjutnya",
  "next.limits.heading": "Yang tidak bisa kami janjikan",
  "next.step1":
    "Unggah halaman paspor yang memuat foto Anda. Pastikan keempat sudutnya terlihat.",
  "next.assisted.payment":
    "Konfirmasikan jumlahnya dengan tim kami sebelum membayar. Harga ini sudah mencakup jasa kami dan biaya resmi pemerintah yang berlaku.",
  "next.step2":
    "Periksa jumlahnya sebelum membayar. Harga ini sudah mencakup jasa kami dan biaya resmi pemerintah yang berlaku.",
  "next.step3":
    "Kami menyiapkan permohonan Anda untuk Imigrasi Ngurah Rai sesuai batas waktu pengajuan di atas.",
  "next.step3.noDeadline":
    "Kami mengonfirmasi kantor imigrasi dan batas waktu pengajuan dengan Anda sebelum mengajukan permohonan.",
  "next.step4":
    "Pantau permohonan Anda secara online. Kami akan mengirimkan email saat statusnya berubah.",
  "next.limit1":
    "Imigrasi yang memutuskan permohonan Anda. Kami memeriksa dokumen dan mengajukan permohonan.",
  "next.limit2":
    "Batas waktu pengajuan adalah hari terakhir untuk mengajukan permohonan. Tanggal keputusan Imigrasi belum dapat dipastikan.",
  "next.limit2.noDeadline":
    "Kami mengonfirmasi batas waktu resmi pengajuan sebelum Anda membayar. Lama proses ditentukan oleh Imigrasi.",
  "next.limit3":
    "Batas waktu ini hanya berlaku di Ngurah Rai. Jika Anda mengajukan di kantor lain, kami dapat memeriksa batas waktunya.",
  "next.limit3.noDeadline":
    "Batas waktu pengajuan berbeda di setiap kantor. Beri tahu kami tempat tinggal Anda agar kami dapat memeriksanya.",
  "next.ask": "Tanyakan apa saja sebelum Anda membayar",

  // --- the magic-link door ---------------------------------------------------
  "auth.continue.heading": "Lanjutkan permohonan Anda",
  "auth.continue.lead":
    "Periksa alamat email di bawah ini. Selanjutnya, Anda dapat memotret paspor atau memilih foto dari perangkat Anda.",
  "auth.continue.whose":
    "Tautan ini membuka permohonan milik {email}. Jika alamat ini bukan milik Anda, tutup halaman ini.",
  "auth.continue.cta": "Lanjutkan",
  "auth.invalid.heading": "Tautan ini sudah dipakai atau sudah kedaluwarsa.",
  "auth.invalid.cta": "Mulai pengecekan baru",

  // --- DECLINE education ----------------------------------------------------
  "decline.purpose.tourism": "pariwisata",
  "decline.purpose.family": "mengunjungi keluarga",
  "decline.purpose.transit": "transit",
  "decline.purpose.business-meeting": "rapat bisnis",
  "decline.case.issuance": "mengurus Visa on Arrival baru",
  "decline.case.extension":
    "memperpanjang Visa on Arrival yang sudah Anda miliki",

  "decline.NATIONALITY_NOT_ELIGIBLE.mirror":
    "Anda memberi tahu kami bahwa Anda memegang paspor dari {nationality}.",
  "decline.NATIONALITY_NOT_ELIGIBLE.forbids":
    "Visa on Arrival tidak diterbitkan untuk kewarganegaraan Anda — tidak ada formulir online yang bisa mengubah hal itu.",
  "decline.NATIONALITY_NOT_ELIGIBLE.alternative":
    "Alat Visa Match kami memeriksa kasus Anda terhadap seluruh jalur visa Bali Zero dalam waktu kurang dari satu menit dan menunjukkan mana yang cocok.",
  "decline.PURPOSE_NOT_ELIGIBLE.mirror":
    "Anda memberi tahu kami bahwa Anda datang untuk {purpose}.",
  "decline.PURPOSE_NOT_ELIGIBLE.forbids":
    "Formulir online ini hanya menerima perjalanan wisata, jadi permohonan Anda tidak dapat diajukan di sini.",
  "decline.PURPOSE_NOT_ELIGIBLE.alternative":
    "Alat Visa Match kami mencocokkan tujuan Anda yang sebenarnya dengan visa yang tepat beserta biayanya.",
  "decline.GROUP_CASE.mirror":
    "Anda memberi tahu kami bahwa Anda bepergian dengan {travellers} orang dalam permohonan ini.",
  "decline.GROUP_CASE.forbids":
    "Formulir online ini hanya mengajukan satu paspor dalam satu waktu — tidak bisa mengirim satu rombongan sekaligus.",
  "decline.GROUP_CASE.alternative":
    "Konsultan dapat membuka dan memantau setiap paspor dalam rombongan Anda secara berdampingan.",
  "decline.PASSPORT_TYPE.mirror":
    "Anda memberi tahu kami tentang paspor yang Anda gunakan.",
  "decline.PASSPORT_TYPE.forbids":
    "Jenis paspor itu perlu diperiksa secara manual sebelum kami dapat memastikan Visa on Arrival berlaku.",
  "decline.PASSPORT_TYPE.alternative":
    "Konsultan dapat memverifikasinya langsung bersama Anda.",
  "decline.PASSPORT_VALIDITY.mirror":
    "Anda memberi tahu kami masa berlaku paspor Anda.",
  "decline.PASSPORT_VALIDITY.forbids":
    "Visa on Arrival memerlukan sisa masa berlaku paspor yang lebih panjang daripada yang Anda miliki saat ini.",
  "decline.PASSPORT_VALIDITY.alternative":
    "Perpanjang paspornya lalu ulangi pengecekan ini — atau konsultan dapat memastikan berapa sisa masa berlaku yang Anda perlukan.",
  "decline.NOT_SELF_PAY.mirror":
    "Anda memberi tahu kami bahwa orang lain yang membayar permohonan ini.",
  "decline.NOT_SELF_PAY.forbids":
    "Pembayaran online hanya untuk pelancong yang membayar sendiri permohonannya.",
  "decline.NOT_SELF_PAY.alternative":
    "Konsultan dapat memproses pembayaran dari pihak ketiga untuk Anda.",
  "decline.EXTENSION_ALREADY_USED.mirror":
    "Anda memberi tahu kami bahwa Anda ingin {case}.",
  "decline.EXTENSION_ALREADY_USED.forbids":
    "Visa on Arrival hanya dapat diperpanjang satu kali, dan milik Anda sudah diperpanjang.",
  "decline.EXTENSION_ALREADY_USED.alternative":
    "Alat Visa Match kami dapat menemukan visa yang sesuai untuk masa tinggal lebih panjang dari titik ini.",
  "decline.EXTENSION_EXCEEDS_MAX_STAY.mirror":
    "Anda memberi tahu kami bahwa Anda ingin {case}.",
  "decline.EXTENSION_EXCEEDS_MAX_STAY.forbids":
    "Perpanjangan itu akan membuat masa tinggal Anda melewati batas maksimum yang diizinkan Visa on Arrival.",
  "decline.EXTENSION_EXCEEDS_MAX_STAY.alternative":
    "Alat Visa Match kami dapat menemukan visa yang tepat untuk lama tinggal yang benar-benar Anda perlukan.",
  "decline.EXTENSION_DATES_INCONSISTENT.mirror":
    "Anda memberi tahu kami bahwa Anda ingin {case}.",
  "decline.EXTENSION_DATES_INCONSISTENT.forbids":
    "Tanggal yang Anda berikan tidak konsisten: perpanjangan memerlukan tanggal masuk yang tidak di masa depan dan tanggal kedaluwarsa tercetak yang sama dengan atau setelah tanggal masuk.",
  "decline.EXTENSION_DATES_INCONSISTENT.alternative":
    "Periksa tanggal masuk Anda dan tanggal kedaluwarsa yang tercetak pada Visa on Arrival Anda, lalu coba lagi.",
  "decline.FEEDBACK_REQUIRED.mirror":
    "Ada bagian dari jawaban Anda yang perlu ditinjau lebih dekat.",
  "decline.FEEDBACK_REQUIRED.forbids":
    "Kami tidak dapat memastikan kelayakan secara otomatis untuk kasus ini.",
  "decline.FEEDBACK_REQUIRED.alternative":
    "Konsultan dapat meninjaunya langsung bersama Anda.",
  "decline.URGENT_CASE.mirror":
    "Anda memberi tahu kami bahwa kasus ini mendesak.",
  "decline.URGENT_CASE.forbids":
    "Alur waktu online standar tidak dapat dipersingkat lebih jauh dengan aman.",
  "decline.URGENT_CASE.alternative":
    "Konsultan dapat menangani kasus mendesak secara manual.",
  "decline.SPECIAL_PASSPORT.mirror":
    "Anda memberi tahu kami tentang paspor yang Anda gunakan.",
  "decline.SPECIAL_PASSPORT.forbids":
    "Paspor diplomatik dan paspor dinas ditangani di luar alur Visa on Arrival standar.",
  "decline.SPECIAL_PASSPORT.alternative":
    "Konsultan dapat mengarahkannya dengan benar.",
  "decline.PRIOR_ISSUE.mirror":
    "Anda memberi tahu kami tentang kunjungan Anda sebelumnya ke Indonesia.",
  "decline.PRIOR_ISSUE.forbids":
    "Riwayat itu perlu ditinjau sebagai kasus sebelum Visa on Arrival dapat dipastikan.",
  "decline.PRIOR_ISSUE.alternative":
    "Konsultan dapat meninjaunya langsung bersama Anda.",
  "decline.FASTLANE_REQUEST.mirror":
    "Anda menanyakan layanan jalur cepat di bandara.",
  "decline.FASTLANE_REQUEST.forbids":
    "Itu layanan terpisah dari Visa on Arrival itu sendiri.",
  "decline.FASTLANE_REQUEST.alternative":
    "Konsultan dapat mengurus keduanya sekaligus untuk Anda.",
  "decline.EXPIRY_UNKNOWN.mirror":
    "Kami tidak mendapatkan masa berlaku Visa on Arrival Anda dari jawaban Anda.",
  "decline.EXPIRY_UNKNOWN.forbids":
    "Kami tidak dapat memastikan perpanjangannya tanpa tanggal itu.",
  "decline.EXPIRY_UNKNOWN.alternative":
    "Periksa masa berlaku yang tercetak pada Visa on Arrival Anda lalu coba lagi, atau kirimkan ke konsultan.",
  "decline.EXPIRES_TOO_SOON.mirror":
    "Anda memberi tahu kami kapan Visa on Arrival Anda berakhir.",
  "decline.EXPIRES_TOO_SOON.forbids":
    "Sisa waktunya tidak cukup untuk mengajukan perpanjangan melalui formulir online ini.",
  "decline.EXPIRES_TOO_SOON.alternative":
    "Jangan menunggu: hubungi konsultan sekarang, dan kasus Anda dapat ditinjau secara manual.",
  "decline.ARRIVAL_TOO_SOON.mirror":
    "Anda memberi tahu kami tanggal kedatangan Anda.",
  "decline.ARRIVAL_TOO_SOON.forbids":
    "Hari terakhir kami dapat menerima tanggal kedatangan itu secara online sudah lewat.",
  "decline.ARRIVAL_TOO_SOON.alternative":
    "Konsultan dapat meninjau kasus yang sama secara manual.",
  "decline.ARRIVAL_TOO_FAR.mirror":
    "Anda memberi tahu kami tanggal kedatangan Anda.",
  "decline.ARRIVAL_TOO_FAR.forbids":
    "Tanggalnya terlalu jauh: Visa on Arrival online yang diterbitkan hari ini sudah tidak berlaku saat Anda tiba.",
  "decline.ARRIVAL_TOO_FAR.alternative":
    "Kembalilah mendekati tanggal perjalanan Anda, atau minta konsultan memantaunya untuk Anda.",
  "decline.ARRIVAL_DATE_UNCONFIRMED.mirror":
    "Anda memberi tahu kami tanggal kedatangan Anda.",
  "decline.ARRIVAL_DATE_UNCONFIRMED.forbids":
    "Tanggalnya berada di luar periode yang saat ini sudah kami pastikan dengan pihak berwenang.",
  "decline.ARRIVAL_DATE_UNCONFIRMED.alternative":
    "Konsultan dapat mengabari Anda begitu periode itu dipastikan.",
  "decline.ELIGIBILITY_UNCONFIRMED.mirror":
    "Kami baru saja mencoba memastikan kelayakan Anda.",
  "decline.ELIGIBILITY_UNCONFIRMED.forbids":
    "Catatan kami untuk pengecekan ini belum cukup mutakhir untuk menjanjikan harga atau tanggal.",
  "decline.ELIGIBILITY_UNCONFIRMED.alternative":
    "Konsultan dapat memastikan kasus Anda secara manual segera.",
  "decline.generic.mirror":
    "Kami telah melihat jawaban yang baru Anda berikan.",
  "decline.generic.forbids":
    "Saat ini kami belum dapat memastikan Visa on Arrival untuk pengecekan ini.",
  "decline.generic.alternative":
    "Konsultan dapat memeriksa kasus Anda secara manual segera.",
  "lead.context.pageLabel": "Page",
  "lead.context.pageValue": "Visa on Arrival — eligibility wizard",
  "order.closed.failed.heading": "Pembayaran ini tidak dapat diselesaikan.",
  "order.closed.expired.heading": "Sesi pembayaran ini telah kedaluwarsa.",
  "order.closed.assisted":
    "Pembayaran online belum tersedia. Jika saldo Anda sudah terpotong, hubungi tim kami untuk mengecek pembayaran sebelum mencoba lagi.",
  "order.closed.safetyBody":
    "Jika uang sudah keluar dari rekening Anda, hubungi kami terlebih dahulu: konsultan dapat memeriksa status pembayaran Anda sebelum Anda mencoba lagi. Jika belum, Anda dapat memulai pembayaran baru dari pengecekan yang sama.",
  "order.closed.payAgain": "Bayar lagi",
};

export const VOA_COPY: Record<VoaLocale, Record<VoaCopyKey, string>> = {
  en,
  id,
};

/**
 * `{name}` placeholders only — no nesting, no pluralisation rules. An unknown
 * placeholder is left standing rather than blanked, so a missing parameter is
 * visible in a screenshot instead of silently rendering a hole.
 */
export function fill(
  template: string,
  params?: Record<string, string | number>,
): string {
  if (!params) return template;
  return template.replace(/\{(\w+)\}/g, (whole, key: string) =>
    key in params ? String(params[key]) : whole,
  );
}

export type VoaCopyFn = (
  key: VoaCopyKey,
  params?: Record<string, string | number>,
) => string;

export function voaCopy(locale: VoaLocale): VoaCopyFn {
  const table = VOA_COPY[locale] ?? VOA_COPY.en;
  return (key, params) => fill(table[key] ?? en[key], params);
}

export const SUBMITTED_CHECK_PREFIX = "bz.garuda_voa.check.";

/**
 * Full ISO 3166-1 alpha-3 -> alpha-2 bijection (249 countries/territories,
 * matching `_lib/countries.ts` and covering all 97 decree-listed nationalities
 * in `nationality_eligibility.py` plus non-eligible countries so every visitor
 * sends a valid `^[A-Z]{3}$` code and receives a deterministic 201 verdict).
 */
export const VOA_ISO3_TO_ISO2: Readonly<Record<string, string>> = {
  ABW: "AW",
  AFG: "AF",
  AGO: "AO",
  AIA: "AI",
  ALA: "AX",
  ALB: "AL",
  AND: "AD",
  ARE: "AE",
  ARG: "AR",
  ARM: "AM",
  ASM: "AS",
  ATA: "AQ",
  ATF: "TF",
  ATG: "AG",
  AUS: "AU",
  AUT: "AT",
  AZE: "AZ",
  BDI: "BI",
  BEL: "BE",
  BEN: "BJ",
  BES: "BQ",
  BFA: "BF",
  BGD: "BD",
  BGR: "BG",
  BHR: "BH",
  BHS: "BS",
  BIH: "BA",
  BLM: "BL",
  BLR: "BY",
  BLZ: "BZ",
  BMU: "BM",
  BOL: "BO",
  BRA: "BR",
  BRB: "BB",
  BRN: "BN",
  BTN: "BT",
  BVT: "BV",
  BWA: "BW",
  CAF: "CF",
  CAN: "CA",
  CCK: "CC",
  CHE: "CH",
  CHL: "CL",
  CHN: "CN",
  CIV: "CI",
  CMR: "CM",
  COD: "CD",
  COG: "CG",
  COK: "CK",
  COL: "CO",
  COM: "KM",
  CPV: "CV",
  CRI: "CR",
  CUB: "CU",
  CUW: "CW",
  CXR: "CX",
  CYM: "KY",
  CYP: "CY",
  CZE: "CZ",
  DEU: "DE",
  DJI: "DJ",
  DMA: "DM",
  DNK: "DK",
  DOM: "DO",
  DZA: "DZ",
  ECU: "EC",
  EGY: "EG",
  ERI: "ER",
  ESH: "EH",
  ESP: "ES",
  EST: "EE",
  ETH: "ET",
  FIN: "FI",
  FJI: "FJ",
  FLK: "FK",
  FRA: "FR",
  FRO: "FO",
  FSM: "FM",
  GAB: "GA",
  GBR: "GB",
  GEO: "GE",
  GGY: "GG",
  GHA: "GH",
  GIB: "GI",
  GIN: "GN",
  GLP: "GP",
  GMB: "GM",
  GNB: "GW",
  GNQ: "GQ",
  GRC: "GR",
  GRD: "GD",
  GRL: "GL",
  GTM: "GT",
  GUF: "GF",
  GUM: "GU",
  GUY: "GY",
  HKG: "HK",
  HMD: "HM",
  HND: "HN",
  HRV: "HR",
  HTI: "HT",
  HUN: "HU",
  IDN: "ID",
  IMN: "IM",
  IND: "IN",
  IOT: "IO",
  IRL: "IE",
  IRN: "IR",
  IRQ: "IQ",
  ISL: "IS",
  ISR: "IL",
  ITA: "IT",
  JAM: "JM",
  JEY: "JE",
  JOR: "JO",
  JPN: "JP",
  KAZ: "KZ",
  KEN: "KE",
  KGZ: "KG",
  KHM: "KH",
  KIR: "KI",
  KNA: "KN",
  KOR: "KR",
  KWT: "KW",
  LAO: "LA",
  LBN: "LB",
  LBR: "LR",
  LBY: "LY",
  LCA: "LC",
  LIE: "LI",
  LKA: "LK",
  LSO: "LS",
  LTU: "LT",
  LUX: "LU",
  LVA: "LV",
  MAC: "MO",
  MAF: "MF",
  MAR: "MA",
  MCO: "MC",
  MDA: "MD",
  MDG: "MG",
  MDV: "MV",
  MEX: "MX",
  MHL: "MH",
  MKD: "MK",
  MLI: "ML",
  MLT: "MT",
  MMR: "MM",
  MNE: "ME",
  MNG: "MN",
  MNP: "MP",
  MOZ: "MZ",
  MRT: "MR",
  MSR: "MS",
  MTQ: "MQ",
  MUS: "MU",
  MWI: "MW",
  MYS: "MY",
  MYT: "YT",
  NAM: "NA",
  NCL: "NC",
  NER: "NE",
  NFK: "NF",
  NGA: "NG",
  NIC: "NI",
  NIU: "NU",
  NLD: "NL",
  NOR: "NO",
  NPL: "NP",
  NRU: "NR",
  NZL: "NZ",
  OMN: "OM",
  PAK: "PK",
  PAN: "PA",
  PCN: "PN",
  PER: "PE",
  PHL: "PH",
  PLW: "PW",
  PNG: "PG",
  POL: "PL",
  PRI: "PR",
  PRK: "KP",
  PRT: "PT",
  PRY: "PY",
  PSE: "PS",
  PYF: "PF",
  QAT: "QA",
  REU: "RE",
  ROU: "RO",
  RUS: "RU",
  RWA: "RW",
  SAU: "SA",
  SDN: "SD",
  SEN: "SN",
  SGP: "SG",
  SGS: "GS",
  SHN: "SH",
  SJM: "SJ",
  SLB: "SB",
  SLE: "SL",
  SLV: "SV",
  SMR: "SM",
  SOM: "SO",
  SPM: "PM",
  SRB: "RS",
  SSD: "SS",
  STP: "ST",
  SUR: "SR",
  SVK: "SK",
  SVN: "SI",
  SWE: "SE",
  SWZ: "SZ",
  SXM: "SX",
  SYC: "SC",
  SYR: "SY",
  TCA: "TC",
  TCD: "TD",
  TGO: "TG",
  THA: "TH",
  TJK: "TJ",
  TKL: "TK",
  TKM: "TM",
  TLS: "TL",
  TON: "TO",
  TTO: "TT",
  TUN: "TN",
  TUR: "TR",
  TUV: "TV",
  TWN: "TW",
  TZA: "TZ",
  UGA: "UG",
  UKR: "UA",
  UMI: "UM",
  URY: "UY",
  USA: "US",
  UZB: "UZ",
  VAT: "VA",
  VCT: "VC",
  VEN: "VE",
  VGB: "VG",
  VIR: "VI",
  VNM: "VN",
  VUT: "VU",
  WLF: "WF",
  WSM: "WS",
  YEM: "YE",
  ZAF: "ZA",
  ZMB: "ZM",
  ZWE: "ZW",
};

const REGION_DISPLAY_NAMES: Record<VoaLocale, Intl.DisplayNames | null> = {
  en: (() => {
    try {
      return new Intl.DisplayNames(["en-GB"], { type: "region" });
    } catch {
      return null;
    }
  })(),
  id: (() => {
    try {
      return new Intl.DisplayNames(["id-ID"], { type: "region" });
    } catch {
      return null;
    }
  })(),
};

export function formatVoaNationality(
  iso3: string,
  locale: VoaLocale,
  overrideLabel?: string,
): string {
  if (overrideLabel) return overrideLabel;
  const code = iso3.trim().toUpperCase();
  if (!code) return "";
  const iso2 = VOA_ISO3_TO_ISO2[code];
  if (!iso2) return code;
  const names = REGION_DISPLAY_NAMES[locale] ?? REGION_DISPLAY_NAMES.en;
  return names?.of(iso2) ?? code;
}

export function getVoaNationalityOptions(
  locale: VoaLocale,
  overrides: Partial<Record<string, string>> = {},
): ReadonlyArray<{ iso: string; label: string }> {
  const sortLocale = locale === "id" ? "id-ID" : "en-GB";
  return Object.keys(VOA_ISO3_TO_ISO2)
    .map((iso) => ({
      iso,
      label: formatVoaNationality(iso, locale, overrides[iso]),
    }))
    .sort((left, right) =>
      left.label.localeCompare(right.label, sortLocale, {
        sensitivity: "base",
      }),
    );
}
