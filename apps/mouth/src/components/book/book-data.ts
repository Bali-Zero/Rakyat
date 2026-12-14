// apps/mouth/src/components/book/book-data.ts
// Single source of truth for all book content.
// EVERY fact here is sourced from verified codebase data or founder confirmation.
// DO NOT add invented content.
//
// NOTE: TEAM_MEMBERS is now DERIVED from the team roster SSOT
// (apps/mouth/src/data/team-roster.ts). Do NOT hardcode team photos/roles here —
// edit the roster instead.

import { getPricingSnapshotEntry } from "@/lib/pricing-snapshot";

export interface Chapter {
  id: string;
  index: number;
  title: string;
  subtitle: string;
  heroImage: string;
  heroImageAlt: string;
  showZantaraCTA?: boolean;
}

export interface TeamMember {
  name: string;
  role: string;
  department:
    | "leadership"
    | "setup"
    | "tax"
    | "accounting"
    | "support"
    | "immigration"
    | "operations"
    | "security";
  photo?: string;
  whatsapp?: string;
}

export interface Milestone {
  year: string;
  label: string;
  description: string;
}

export interface CompetitorStat {
  name: string;
  founded: number;
  yoyTrend: string;
}

export const CHAPTERS: Chapter[] = [
  {
    id: "cover",
    index: 0,
    title: "Bali Zero",
    subtitle: "",
    heroImage: "/static/image_art/zantara_gold_black_gradient_transparent.png",
    heroImageAlt: "Bali Zero",
  },
  {
    id: "manifesto",
    index: 1,
    title: "5,000 clients. 6 years. A legacy since 2006.",
    subtitle:
      "From CV Bayu Santero to Bali Zero — twenty years of history at your service.",
    heroImage:
      "/static/image_art/Bali_zero_hq_Luxury_gold_to_black_gradient,_smooth_color_transition,_premium_c_4ad0a879-3d92-41e8-beab-ff42dc499fb8.png",
    heroImageAlt: "Bali Zero Manifesto",
  },
  {
    id: "origin",
    index: 2,
    title: "The meeting that changed everything.",
    subtitle:
      "2020. An expat with a vision. A Balinese entrepreneur with 14 years of experience. Together.",
    heroImage:
      "/static/image_art/Bali_zero_hq_Dark_luxury_gradient_background,_subtle_gold_foil_texture,_deep_n_4ccbbd81-3a9a-4ab6-b22a-948bb50a73c5.png",
    heroImageAlt: "The Bali Zero story",
  },
  {
    id: "team",
    index: 3,
    title: "22 people. One goal.",
    subtitle:
      "Local and international specialists. All dedicated to your success in Indonesia.",
    heroImage:
      "/static/image_art/Bali_zero_hq_Subtle_geometric_pattern,_golden_lines_on_dark_background,_minima_3d95f5d2-0f4e-477c-bc1f-a6f750466cce.png",
    heroImageAlt: "The Bali Zero team",
  },
  {
    id: "services",
    index: 4,
    title: "Real prices. No surprises.",
    subtitle:
      "Visas, companies, tax, property. Everything transparent, everything verifiable.",
    heroImage:
      "/static/image_art/Bali_zero_hq_Modern_checkmark_icon,_golden_gradient,_minimalist_success_symbol_b57bcd74-0803-4cd1-9af7-9caffae712be.png",
    heroImageAlt: "Bali Zero Services",
    showZantaraCTA: true,
  },
  {
    id: "impact",
    index: 5,
    title: "The only AI-first agency in Indonesia.",
    subtitle: "Competitors shrink. We grow.",
    heroImage:
      "/static/image_art/Bali_zero_hq_Abstract_AI_brain,_neural_network_visualization,_golden_glowing_c_bf1f9cb1-c9df-481c-9bc7-05928ddf38de.png",
    heroImageAlt: "Bali Zero Impact",
    showZantaraCTA: true,
  },
  {
    id: "technology",
    index: 6,
    title: "Zantara: your advisor, 24/7.",
    subtitle:
      "The only AI assistant in Indonesia's legal and immigration services sector.",
    heroImage:
      "/static/image_art/Bali_zero_hq_Elegant_data_flow_visualization,_golden_particles_moving,_dark_te_15e4c14b-15d5-4cae-bb42-622662505408.png",
    heroImageAlt: "Zantara Technology",
    showZantaraCTA: true,
  },
  {
    id: "contact",
    index: 7,
    title: "The first step is simple.",
    subtitle:
      "One message. One call. Your future in Indonesia starts here.",
    heroImage:
      "/static/image_art/Bali_zero_hq_Dark_luxury_gradient_background,_subtle_gold_foil_texture,_deep_n_6c06b85d-1ad6-4a48-a729-23b80947e173.png",
    heroImageAlt: "Contact Bali Zero",
  },
];

// The book's team grid is NOT here any more: it is derived on the SERVER in
// `book-team.ts` (`bookTeamMembers()`) and reaches the client components as
// props. This module is imported by seven "use client" components, so a
// roster-derived constant at its module scope shipped every staff record — the
// two people the owner excluded included — into the public chunk /book and
// /book/team load. Keep this file roster-free.

// Source: competitor intelligence report — verified March 2026
export const COMPETITORS: CompetitorStat[] = [
  { name: "Emerhub", founded: 2011, yoyTrend: "-8.5%" },
  { name: "InCorp", founded: 2012, yoyTrend: "-19%" },
  { name: "LetsMoveIndonesia", founded: 2015, yoyTrend: "-23.5%" },
  { name: "Seven Stones", founded: 2016, yoyTrend: "+1.8%" },
];

// Source: founder confirmed / codebase
export const STATS = {
  clients: "5.000+",
  yearsOfHistory: "20+", // 2006 CV Bayu Santero → 2026
  teamSize: 22,
  aiTools: 96, // MCP tools in production
  legalDocs: "66K+", // indexed legal documents
  kbliCodes: "1,559", // 5-digit operational KBLI 2025 codes (9,612 full multi-level hierarchy & historical mappings)
  channels: 4, // WhatsApp, Web Chat, Instagram, Email
  kbliNavigatorUrl: "https://kita.balizero.com/kbli",
};

// Source: verified from codebase / WhatsApp
export const CONTACTS = {
  whatsapp: "+62 821 3454 721",
  whatsappUrl: "https://wa.me/628213454721",
  email: "info@balizero.com",
  web: "balizero.com",
};

// Source: founder confirmed
export const MILESTONES: Milestone[] = [
  {
    year: "2006",
    label: "CV Bayu Santero",
    description: "Pak Zainal Abidin founds CV Bayu Santero in Bali. The roots.",
  },
  {
    year: "2020",
    label: "Bali Zero is born",
    description:
      "The meeting between Zero and Pak Zainal creates something new: an international vision backed by twenty years of local expertise.",
  },
  {
    year: "2021",
    label: "Client Portal",
    description: "First client case-tracking platform.",
  },
  {
    year: "2023",
    label: "Zantara AI",
    description:
      "Launch of Zantara — Indonesia's first AI assistant in the legal and immigration sector, 24/7 on WhatsApp and Web.",
  },
  {
    year: "2024",
    label: "KBLI Navigator",
    description:
      "1,559 5-digit operational KBLI 2025 codes indexed and searchable (within a 9,612-node full hierarchy & historical mapping). Unique in Indonesia.",
  },
  {
    year: "2025",
    label: "5,000 clients",
    description:
      "Crossed the 5,000-client milestone. Competitors shrink; we grow.",
  },
  {
    year: "2026",
    label: "The future",
    description:
      "56K-node knowledge graph. 66K+ legal documents. Indonesia's only AI-first advisory firm.",
  },
];

// ─── i18n ────────────────────────────────────────────────────────────────────

export type Locale = "en" | "it" | "id" | "ru" | "zh";

export const LOCALE_LABELS: Record<Locale, string> = {
  en: "English",
  it: "Italiano",
  id: "Bahasa Indonesia",
  ru: "Русский",
  zh: "中文",
};

export interface ChapterCopy {
  title: string;
  subtitle: string;
  heroImageAlt: string;
}

export interface BookTranslations {
  chapters: string[];
  chapterCopy: Record<string, ChapterCopy>;
  viewAllServices: string;
  askZantara: string;
  contactViaWhatsApp: string;
  contactMemberPrompt: string;
  coverTagline: string;
  coverSubtitle: string;
  scrollDown: string;
  manifestoP1: string;
  manifestoP2: string;
  originP1: string;
  originP2: string;
  impactBody: string;
  headcountYoY: string;
  techBody: string;
  techStats: { n: string; l: string }[];
  contactBody: string;
  contactCta: string;
  copyright: string;
  askOnWhatsApp: string;
  mostPopular: string;
  forCompanies: string;
  forBusinessOwners: string;
  servicesCategories: {
    visa: string;
    company: string;
    tax: string;
    property: string;
  };
  teamDepts: Record<string, string>;
}

const CORPORATE_COPYRIGHT =
  "© 2026 Bali Zero · PT BAYU BALI NOL (trading as Bali Zero) · CV BAYU SANTERO heritage / PT BALI NOL IMPRESARIAT / PT BALI NOL KONSULTAN";

export const TRANSLATIONS: Record<Locale, BookTranslations> = {
  en: {
    chapters: [
      "Cover",
      "Manifesto",
      "Origin",
      "Team",
      "Services",
      "Impact",
      "Technology",
      "Contact",
    ],
    chapterCopy: {
      manifesto: {
        title: "5,000 clients. 6 years. A legacy since 2006.",
        subtitle:
          "From CV Bayu Santero to Bali Zero — twenty years of history at your service.",
        heroImageAlt: "Bali Zero Manifesto",
      },
      origin: {
        title: "The meeting that changed everything.",
        subtitle:
          "2020. An expat with a vision. A Balinese entrepreneur with 14 years of experience. Together.",
        heroImageAlt: "The Bali Zero story",
      },
      team: {
        title: "22 people. One goal.",
        subtitle:
          "Local and international specialists. All dedicated to your success in Indonesia.",
        heroImageAlt: "The Bali Zero team",
      },
      services: {
        title: "Real prices. No surprises.",
        subtitle:
          "Visas, companies, tax, property. Everything transparent, everything verifiable.",
        heroImageAlt: "Bali Zero Services",
      },
      impact: {
        title: "The only AI-first agency in Indonesia.",
        subtitle: "Competitors shrink. We grow.",
        heroImageAlt: "Bali Zero Impact",
      },
      technology: {
        title: "Zantara: your advisor, 24/7.",
        subtitle:
          "The only AI assistant in Indonesia's legal and immigration services sector.",
        heroImageAlt: "Zantara Technology",
      },
      contact: {
        title: "The first step is simple.",
        subtitle:
          "One message. One call. Your future in Indonesia starts here.",
        heroImageAlt: "Contact Bali Zero",
      },
    },
    viewAllServices: "View all services on balizero.com/services",
    askZantara: "Ask Zantara",
    contactViaWhatsApp: "Contact via WhatsApp",
    contactMemberPrompt: "Hi, I would like to speak with {name} from the Bali Zero team",
    coverTagline: "Bali Zero — The AI-first Indonesia experts",
    coverSubtitle:
      "Your guide to doing business in Bali, built on 20 years of expertise.",
    scrollDown: "Scroll to explore",
    manifestoP1:
      "It started in 2006 when Pak Zainal Abidin founded CV Bayu Santero in Bali. Fourteen years of experience in the Indonesian market. Clients helped. Regulations navigated. Success stories built brick by brick.",
    manifestoP2:
      "In 2020, a meeting changed everything. A new vision joined deep roots. From that meeting, Bali Zero was born — not a startup, but the evolution of twenty years of history.",
    originP1:
      "Pak Zainal Abidin had seen it all. Foreign clients lost in the Indonesian bureaucratic labyrinth. Wrong visas. Companies set up with wrong KBLI codes. Money wasted through lack of precise information.",
    originP2:
      "The solution was not just more staff — it was intelligence. A system that learns, adapts, and guides every client with precision.",
    impactBody:
      "While competitors lose personnel (−8% to −23% annually), Bali Zero grows. The difference? We are the only ones with an AI stack in production.",
    headcountYoY: "Headcount YoY",
    techBody:
      "Zantara — our AI assistant — runs across 4 channels simultaneously, grounded in a knowledge graph of 56,000 nodes, 1,559 5-digit operational KBLI 2025 codes (9,612 across the full multi-level hierarchy & historical mappings), and 10 live vector collections. No hallucinations. Just citations.",
    techStats: [
      { n: "56K", l: "Knowledge graph nodes" },
      { n: "93K", l: "Indexed documents" },
      { n: "4", l: "Live AI channels" },
      { n: "1,559", l: "KBLI 2025 5-digit codes" },
      { n: "<2s", l: "Avg. response time" },
      { n: "8/10", l: "RAG quality score" },
    ],
    contactBody:
      "Ready to set up your business in Bali? Our team is available on WhatsApp every day.",
    contactCta:
      "Hi, I found you through the Brand Book and would like to learn more.",
    copyright: CORPORATE_COPYRIGHT,
    askOnWhatsApp: "Ask on WhatsApp",
    mostPopular: "Most popular",
    forCompanies: "For companies",
    forBusinessOwners: "For business owners",
    servicesCategories: {
      visa: "Visa",
      company: "Company Setup",
      tax: "Tax",
      property: "Property",
    },
    teamDepts: {
      leadership: "Leadership",
      setup: "Business Setup",
      tax: "Tax",
      accounting: "Accounting",
      support: "Support",
      immigration: "Immigration",
      operations: "Operations",
      security: "Security",
    },
  },
  it: {
    chapters: [
      "Copertina",
      "Manifesto",
      "Origine",
      "Team",
      "Servizi",
      "Impatto",
      "Tecnologia",
      "Contatti",
    ],
    chapterCopy: {
      manifesto: {
        title: "5.000 clienti. 6 anni. Un'eredità dal 2006.",
        subtitle:
          "Da CV Bayu Santero a Bali Zero — vent'anni di storia al tuo servizio.",
        heroImageAlt: "Manifesto Bali Zero",
      },
      origin: {
        title: "L'incontro che ha cambiato tutto.",
        subtitle:
          "2020. Una visione internazionale. Un imprenditore balinese con 14 anni di esperienza. Insieme.",
        heroImageAlt: "La storia di Bali Zero",
      },
      team: {
        title: "22 persone. Un obiettivo.",
        subtitle:
          "Esperti locali e internazionali. Tutti dedicati al tuo successo in Indonesia.",
        heroImageAlt: "Il team Bali Zero",
      },
      services: {
        title: "Prezzi reali. Nessuna sorpresa.",
        subtitle:
          "Visti, aziende, tasse, proprietà. Tutto trasparente, tutto verificabile.",
        heroImageAlt: "Servizi Bali Zero",
      },
      impact: {
        title: "L'unica agenzia AI in Indonesia.",
        subtitle: "I competitor si riducono. Noi cresciamo.",
        heroImageAlt: "Impatto Bali Zero",
      },
      technology: {
        title: "Zantara: il tuo consulente, 24/7.",
        subtitle:
          "L'unico assistente AI nel settore dei servizi legali e di immigrazione in Indonesia.",
        heroImageAlt: "Tecnologia Zantara",
      },
      contact: {
        title: "Il primo passo è semplice.",
        subtitle:
          "Un messaggio. Una chiamata. Il tuo futuro in Indonesia inizia qui.",
        heroImageAlt: "Contatti Bali Zero",
      },
    },
    viewAllServices: "Vedi tutti i servizi su balizero.com/services",
    askZantara: "Chiedi a Zantara",
    contactViaWhatsApp: "Contatta via WhatsApp",
    contactMemberPrompt: "Ciao, vorrei parlare con {name} del team Bali Zero",
    coverTagline: "Bali Zero — Esperti AI-first in Indonesia",
    coverSubtitle:
      "La tua guida per fare business a Bali, costruita su 20 anni di esperienza.",
    scrollDown: "Scorri per esplorare",
    manifestoP1:
      "Tutto è iniziato nel 2006, quando Pak Zainal Abidin ha fondato CV Bayu Santero a Bali. Quattordici anni di esperienza nel mercato indonesiano.",
    manifestoP2:
      "Nel 2020, un incontro ha cambiato tutto. Da quell'incontro è nato Bali Zero — non una startup, ma l'evoluzione di vent'anni di storia.",
    originP1:
      "Pak Zainal Abidin aveva già visto tutto. Clienti stranieri persi nel labirinto burocratico indonesiano. Visti sbagliati. Aziende aperte con codici KBLI errati.",
    originP2:
      "La soluzione non era solo più personale — era intelligenza. Un sistema che impara, si adatta e guida ogni cliente con precisione.",
    impactBody:
      "Mentre i competitor perdono personale (−8% a −23% annuo), Bali Zero cresce. La differenza? Siamo gli unici con un AI stack in produzione.",
    headcountYoY: "Variazione organico YoY",
    techBody:
      "Zantara — il nostro assistente AI — opera su 4 canali simultaneamente, radicato in un knowledge graph di 56.000 nodi e 1.559 codici operativi KBLI 2025 a 5 cifre (9.612 considerando l'intera gerarchia multi-livello e le mappature storiche). Nessuna allucinazione. Solo citazioni.",
    techStats: [
      { n: "56K", l: "Nodi knowledge graph" },
      { n: "93K", l: "Documenti indicizzati" },
      { n: "4", l: "Canali AI attivi" },
      { n: "1.559", l: "Codici KBLI 2025 (5 cifre)" },
      { n: "<2s", l: "Tempo di risposta medio" },
      { n: "8/10", l: "Score qualità RAG" },
    ],
    contactBody:
      "Pronto ad aprire la tua azienda a Bali? Il nostro team è disponibile su WhatsApp ogni giorno.",
    contactCta:
      "Ciao, vi ho trovati attraverso il Brand Book e vorrei saperne di più.",
    copyright: CORPORATE_COPYRIGHT,
    askOnWhatsApp: "Chiedi su WhatsApp",
    mostPopular: "Più richiesto",
    forCompanies: "Per aziende",
    forBusinessOwners: "Per imprenditori",
    servicesCategories: {
      visa: "Visto",
      company: "Apertura Azienda",
      tax: "Fiscale",
      property: "Immobiliare",
    },
    teamDepts: {
      leadership: "Leadership",
      setup: "Business Setup",
      tax: "Fiscale",
      accounting: "Contabilità",
      support: "Supporto",
      immigration: "Immigrazione",
      operations: "Operazioni",
      security: "Sicurezza",
    },
  },
  id: {
    chapters: [
      "Sampul",
      "Manifesto",
      "Asal-usul",
      "Tim",
      "Layanan",
      "Dampak",
      "Teknologi",
      "Kontak",
    ],
    chapterCopy: {
      manifesto: {
        title: "5.000 klien. 6 tahun. Warisan sejak 2006.",
        subtitle:
          "Dari CV Bayu Santero ke Bali Zero — dua puluh tahun sejarah melayani Anda.",
        heroImageAlt: "Manifesto Bali Zero",
      },
      origin: {
        title: "Pertemuan yang mengubah segalanya.",
        subtitle:
          "2020. Visi global bertemu pengusaha Bali berpengalaman 14 tahun. Bersama.",
        heroImageAlt: "Kisah Bali Zero",
      },
      team: {
        title: "22 spesialis. Satu tujuan.",
        subtitle:
          "Tim lokal dan internasional yang berdedikasi untuk kesuksesan Anda di Indonesia.",
        heroImageAlt: "Tim Bali Zero",
      },
      services: {
        title: "Harga transparan. Tanpa kejutan.",
        subtitle:
          "Visa, perusahaan, pajak, properti. Semua jelas dan dapat diverifikasi.",
        heroImageAlt: "Layanan Bali Zero",
      },
      impact: {
        title: "Satu-satunya agensi AI-first di Indonesia.",
        subtitle: "Pesaing menyusut. Kami bertumbuh.",
        heroImageAlt: "Dampak Bali Zero",
      },
      technology: {
        title: "Zantara: penasihat Anda, 24/7.",
        subtitle:
          "Satu-satunya asisten AI di sektor layanan hukum dan imigrasi Indonesia.",
        heroImageAlt: "Teknologi Zantara",
      },
      contact: {
        title: "Langkah pertama itu sederhana.",
        subtitle:
          "Satu pesan. Satu panggilan. Masa depan Anda di Indonesia dimulai di sini.",
        heroImageAlt: "Kontak Bali Zero",
      },
    },
    viewAllServices: "Lihat semua layanan di balizero.com/services",
    askZantara: "Tanya Zantara",
    contactViaWhatsApp: "Hubungi via WhatsApp",
    contactMemberPrompt: "Halo, saya ingin berbicara dengan {name} dari tim Bali Zero",
    coverTagline: "Bali Zero — Ahli Indonesia AI-first",
    coverSubtitle:
      "Panduan Anda berbisnis di Bali, dibangun dari 20 tahun pengalaman.",
    scrollDown: "Gulir untuk menjelajahi",
    manifestoP1:
      "Semuanya dimulai pada 2006 ketika Pak Zainal Abidin mendirikan CV Bayu Santero di Bali. Empat belas tahun pengalaman di pasar Indonesia.",
    manifestoP2:
      "Pada 2020, sebuah pertemuan mengubah segalanya. Dari pertemuan itu lahirlah Bali Zero — bukan startup, melainkan evolusi dari dua puluh tahun sejarah.",
    originP1:
      "Pak Zainal Abidin sudah melihat semuanya. Klien asing tersesat dalam labirin birokrasi Indonesia. Visa yang salah. Perusahaan dibuka dengan kode KBLI yang keliru.",
    originP2:
      "Solusinya bukan hanya lebih banyak staf — melainkan kecerdasan. Sistem yang belajar, beradaptasi, dan membimbing setiap klien dengan presisi.",
    impactBody:
      "Sementara pesaing kehilangan personel (−8% hingga −23% per tahun), Bali Zero tumbuh. Perbedaannya? Kami satu-satunya dengan AI stack dalam produksi.",
    headcountYoY: "Perubahan headcount YoY",
    techBody:
      "Zantara — asisten AI kami — beroperasi di 4 saluran secara bersamaan, didukung knowledge graph dengan 56.000 node dan 1.559 kode operasional KBLI 2025 5-digit (9.612 termasuk seluruh hierarki multi-level & pemetaan historis).",
    techStats: [
      { n: "56K", l: "Node knowledge graph" },
      { n: "93K", l: "Dokumen terindeks" },
      { n: "4", l: "Saluran AI aktif" },
      { n: "1.559", l: "Kode KBLI 2025 (5 digit)" },
      { n: "<2d", l: "Waktu respons rata-rata" },
      { n: "8/10", l: "Skor kualitas RAG" },
    ],
    contactBody:
      "Siap mendirikan bisnis Anda di Bali? Tim kami tersedia di WhatsApp setiap hari.",
    contactCta:
      "Halo, saya menemukan Anda melalui Brand Book dan ingin tahu lebih lanjut.",
    copyright: CORPORATE_COPYRIGHT,
    askOnWhatsApp: "Tanya di WhatsApp",
    mostPopular: "Paling populer",
    forCompanies: "Untuk perusahaan",
    forBusinessOwners: "Untuk pemilik usaha",
    servicesCategories: {
      visa: "Visa",
      company: "Pendirian Perusahaan",
      tax: "Pajak",
      property: "Properti",
    },
    teamDepts: {
      leadership: "Kepemimpinan",
      setup: "Business Setup",
      tax: "Pajak",
      accounting: "Akuntansi",
      support: "Dukungan",
      immigration: "Imigrasi",
      operations: "Operasional",
      security: "Keamanan",
    },
  },
  ru: {
    chapters: [
      "Обложка",
      "Манифест",
      "История",
      "Команда",
      "Услуги",
      "Влияние",
      "Технологии",
      "Контакты",
    ],
    chapterCopy: {
      manifesto: {
        title: "5 000 клиентов. 6 лет. Наследие с 2006 года.",
        subtitle:
          "От CV Bayu Santero до Bali Zero — двадцать лет истории на вашей стороне.",
        heroImageAlt: "Манифест Bali Zero",
      },
      origin: {
        title: "Встреча, изменившая всё.",
        subtitle:
          "2020. Новое видение и 14-летний локальный опыт. Вместе.",
        heroImageAlt: "История Bali Zero",
      },
      team: {
        title: "22 специалиста. Одна цель.",
        subtitle:
          "Местные и международные эксперты, работающие на ваш успех в Индонезии.",
        heroImageAlt: "Команда Bali Zero",
      },
      services: {
        title: "Честные цены. Без сюрпризов.",
        subtitle:
          "Визы, компании, налоги, недвижимость. Прозрачно и проверяемо.",
        heroImageAlt: "Услуги Bali Zero",
      },
      impact: {
        title: "Единственное AI-first агентство в Индонезии.",
        subtitle: "Конкуренты сокращаются. Мы растём.",
        heroImageAlt: "Влияние Bali Zero",
      },
      technology: {
        title: "Zantara: ваш советник 24/7.",
        subtitle:
          "Единственный AI-ассистент в сфере юридических и иммиграционных услуг Индонезии.",
        heroImageAlt: "Технологии Zantara",
      },
      contact: {
        title: "Первый шаг прост.",
        subtitle:
          "Одно сообщение. Один звонок. Ваше будущее в Индонезии начинается здесь.",
        heroImageAlt: "Контакты Bali Zero",
      },
    },
    viewAllServices: "Все услуги на balizero.com/services",
    askZantara: "Спросить Zantara",
    contactViaWhatsApp: "Связаться в WhatsApp",
    contactMemberPrompt: "Привет, я хотел(а) бы поговорить с {name} из команды Bali Zero",
    coverTagline: "Bali Zero — AI-first эксперты в Индонезии",
    coverSubtitle:
      "Ваш путеводитель по бизнесу на Бали, основанный на 20-летнем опыте.",
    scrollDown: "Прокрутите для изучения",
    manifestoP1:
      "Всё началось в 2006 году, когда Пак Заинал Абидин основал CV Bayu Santero на Бали. Четырнадцать лет опыта на индонезийском рынке.",
    manifestoP2:
      "В 2020 году одна встреча изменила всё. Из этой встречи родился Bali Zero — не стартап, а эволюция двадцати лет истории.",
    originP1:
      "Пак Заинал Абидин видел всё. Иностранные клиенты, потерявшиеся в индонезийском бюрократическом лабиринте. Неправильные визы. Компании с ошибочными кодами KBLI.",
    originP2:
      "Решение — не просто больше сотрудников, а интеллект. Система, которая учится, адаптируется и направляет каждого клиента с точностью.",
    impactBody:
      "Пока конкуренты теряют персонал (−8% до −23% в год), Bali Zero растёт. Разница? Мы единственные с AI-стеком в продакшне.",
    headcountYoY: "Изменение штата г/г",
    techBody:
      "Zantara — наш AI-ассистент — работает на 4 каналах одновременно, основан на графе знаний из 56 000 узлов и 1 559 операционных кодов KBLI 2025 (9 612 с учётом всей многоуровневой иерархии и исторических сопоставлений).",
    techStats: [
      { n: "56К", l: "Узлов в графе знаний" },
      { n: "93К", l: "Индексированных документов" },
      { n: "4", l: "Активных AI-каналов" },
      { n: "1 559", l: "Кодов KBLI 2025 (5 цифр)" },
      { n: "<2с", l: "Среднее время ответа" },
      { n: "8/10", l: "Оценка качества RAG" },
    ],
    contactBody:
      "Готовы открыть бизнес на Бали? Наша команда доступна в WhatsApp каждый день.",
    contactCta:
      "Привет, я нашёл вас через Brand Book и хотел бы узнать больше.",
    copyright: CORPORATE_COPYRIGHT,
    askOnWhatsApp: "Написать в WhatsApp",
    mostPopular: "Самый популярный",
    forCompanies: "Для компаний",
    forBusinessOwners: "Для владельцев бизнеса",
    servicesCategories: {
      visa: "Виза",
      company: "Открытие компании",
      tax: "Налоги",
      property: "Недвижимость",
    },
    teamDepts: {
      leadership: "Руководство",
      setup: "Регистрация бизнеса",
      tax: "Налоги",
      accounting: "Бухгалтерия",
      support: "Поддержка",
      immigration: "Иммиграция",
      operations: "Операции",
      security: "Безопасность",
    },
  },
  zh: {
    chapters: ["封面", "宣言", "起源", "团队", "服务", "影响", "技术", "联系"],
    chapterCopy: {
      manifesto: {
        title: "5,000位客户。6年历程。始于2006年的传承。",
        subtitle: "从 CV Bayu Santero 到 Bali Zero —— 二十年历史为您服务。",
        heroImageAlt: "Bali Zero 宣言",
      },
      origin: {
        title: "改变一切的相遇。",
        subtitle: "2020年。国际视野与14年巴厘岛本地经验的结合。",
        heroImageAlt: "Bali Zero 起源",
      },
      team: {
        title: "22位专家。一个目标。",
        subtitle: "本地与国际专业团队，致力于您在印度尼西亚的成功。",
        heroImageAlt: "Bali Zero 团队",
      },
      services: {
        title: "透明定价。绝无隐藏费用。",
        subtitle: "签证、公司、税务、房产。一切公开透明，有据可查。",
        heroImageAlt: "Bali Zero 服务",
      },
      impact: {
        title: "印度尼西亚唯一AI先行机构。",
        subtitle: "竞争对手收缩，我们持续增长。",
        heroImageAlt: "Bali Zero 影响力",
      },
      technology: {
        title: "Zantara：您的24/7全天候顾问。",
        subtitle: "印度尼西亚法律与移民服务领域唯一的AI助手。",
        heroImageAlt: "Zantara 技术",
      },
      contact: {
        title: "迈出第一步很简单。",
        subtitle: "一条消息，一通电话，开启您在印度尼西亚的未来。",
        heroImageAlt: "联系 Bali Zero",
      },
    },
    viewAllServices: "在 balizero.com/services 查看全部服务",
    askZantara: "咨询 Zantara",
    contactViaWhatsApp: "通过 WhatsApp 联系",
    contactMemberPrompt: "您好，我想与 Bali Zero 团队的 {name} 沟通",
    coverTagline: "Bali Zero — 印度尼西亚AI先行专家",
    coverSubtitle: "您的巴厘岛商业指南，建立在20年专业经验之上。",
    scrollDown: "滚动探索",
    manifestoP1:
      "一切始于2006年，Pak Zainal Abidin在巴厘岛创立了CV Bayu Santero。十四年的印度尼西亚市场经验。",
    manifestoP2:
      "2020年，一次相遇改变了一切。从那次相遇中，Bali Zero诞生了——不是初创企业，而是二十年历史的演变。",
    originP1:
      "Pak Zainal Abidin见过一切。外国客户在印度尼西亚繁杂的官僚迷宫中迷失。错误的签证。用错误的KBLI代码成立的公司。",
    originP2:
      "解决方案不只是更多员工——而是智慧。一个学习、适应并精准指导每位客户的系统。",
    impactBody:
      "当竞争对手失去员工（每年-8%至-23%）时，Bali Zero在增长。原因是什么？我们是唯一在生产中拥有AI技术栈的公司。",
    headcountYoY: "年度人员变化",
    techBody:
      "Zantara——我们的AI助手——同时在4个频道上运行，基于拥有56,000个节点的知识图谱与1,559个5位KBLI 2025运营代码（含完整多级架构与历史映射共9,612条）。没有幻觉，只有引用。",
    techStats: [
      { n: "5.6万", l: "知识图谱节点" },
      { n: "9.3万", l: "已索引文档" },
      { n: "4", l: "活跃AI频道" },
      { n: "1,559", l: "KBLI 2025 5位代码" },
      { n: "<2秒", l: "平均响应时间" },
      { n: "8/10", l: "RAG质量评分" },
    ],
    contactBody:
      "准备好在巴厘岛建立您的业务了吗？我们的团队每天在WhatsApp上为您服务。",
    contactCta: "您好，我通过品牌手册找到了您，想了解更多信息。",
    copyright: CORPORATE_COPYRIGHT,
    askOnWhatsApp: "在WhatsApp上咨询",
    mostPopular: "最受欢迎",
    forCompanies: "面向公司",
    forBusinessOwners: "面向企业主",
    servicesCategories: {
      visa: "签证",
      company: "公司注册",
      tax: "税务",
      property: "房产",
    },
    teamDepts: {
      leadership: "领导层",
      setup: "企业设立",
      tax: "税务",
      accounting: "会计",
      support: "支持",
      immigration: "移民",
      operations: "运营",
      security: "安保",
    },
  },
};

// ─── Services ─────────────────────────────────────────────────────────────────

export interface Service {
  serviceKey: string;
  pricingCategory?: string;
  pricingItemKey?: string;
  title: string;
  tagline: string;
  category: "visa" | "company" | "tax" | "property";
  features: string[];
  waMessage: string;
  badge?: string;
  /** Sentence shown as features[0] and omitted from the displayed tagline. */
  highlight?: string;
}

/**
 * Indonesian rendering of highlight sentences, keyed by the exact English
 * sentence. The catalogue has no description_id, so only the highlight is
 * localized; the rest of the card stays as it is.
 */
export const HIGHLIGHT_ID: Record<string, string> = {
  "A sponsor (penjamin) is required; Bali Zero can act as one.":
    "Diperlukan penjamin; Bali Zero dapat menjadi penjamin Anda.",
};

export function localizeServiceHighlight<T extends Service>(
  service: T,
  locale: Locale,
): T {
  const localized =
    locale === "id" && service.highlight
      ? HIGHLIGHT_ID[service.highlight]
      : undefined;
  if (!localized || service.features[0] !== service.highlight) return service;
  return {
    ...service,
    highlight: localized,
    features: [localized, ...service.features.slice(1)],
  };
}

export function pricingBackedVisaService(
  pricingCategory: string,
  pricingItemKey: string,
  badge?: string,
  highlight?: string,
): Service {
  const entry = getPricingSnapshotEntry(pricingCategory, pricingItemKey);
  if (!entry) {
    throw new Error(
      `Missing generated PricingTool row: ${pricingCategory}:${pricingItemKey}`,
    );
  }
  if (
    highlight !== undefined &&
    (!highlight.trim() ||
      !entry.description_en ||
      !entry.description_en.includes(highlight))
  ) {
    throw new Error(
      `PricingTool row ${pricingCategory}:${pricingItemKey} description_en does not contain highlight: ${highlight}`,
    );
  }
  const features = [
    highlight,
    entry.duration,
    entry.validity,
    entry.notes,
  ].filter((value): value is string => Boolean(value?.trim()));
  return {
    serviceKey: `${pricingCategory}:${pricingItemKey}`,
    pricingCategory,
    pricingItemKey,
    title: entry.name,
    tagline:
      (highlight
        ? entry.description_en
            ?.replace(highlight, "")
            .replace(/\s+/g, " ")
            .trim()
        : entry.description_en) || entry.name,
    category: "visa",
    features,
    waMessage: `Hi, I am interested in ${entry.name}. Can you give me more info?`,
    badge,
    ...(highlight ? { highlight } : {}),
  };
}

export const SERVICES: Service[] = [
  pricingBackedVisaService("single_entry_visas", "C1 Tourism", "Most popular"),
  pricingBackedVisaService("single_entry_visas", "C2 Business"),
  pricingBackedVisaService("multiple_entry_visas", "D1 Tourism (1 Year)"),
  pricingBackedVisaService("kitas_permits", "E33G Remote Worker (Offshore)"),
  pricingBackedVisaService(
    "kitas_permits",
    "E33F Second Home Senior (1 Year, Offshore)",
    undefined,
    "A sponsor (penjamin) is required; Bali Zero can act as one.",
  ),
  {
    serviceKey: "pt-pma",
    pricingCategory: "company_services",
    pricingItemKey: "New Company (PT PMA)",
    title: "PT PMA",
    tagline: "Foreign investment company",
    category: "company",
    features: [
      "100% foreign ownership possible",
      "Full legal entity",
      "KBLI code selection",
      "NIB & licenses",
    ],
    waMessage:
      "Hi, I am interested in setting up a PT PMA. Can you give me more info?",
    badge: "Most popular",
  },
  {
    serviceKey: "cv-setup",
    title: "CV Setup",
    tagline: "Local partnership company",
    category: "company",
    features: [
      "Indonesian partnership",
      "Lower cost",
      "Fast setup",
      "NIB included",
    ],
    waMessage:
      "Hi, I am interested in setting up a CV. Can you give me more info?",
  },
  {
    serviceKey: "tax-compliance",
    title: "Annual Tax Compliance",
    tagline: "SPT & reporting done right",
    category: "tax",
    features: [
      "SPT Tahunan filing",
      "VAT reporting",
      "Withholding tax",
      "Deadline management",
    ],
    waMessage:
      "Hi, I am interested in annual tax compliance services. Can you give me more info?",
    badge: "For companies",
  },
  {
    serviceKey: "tax-id",
    title: "NPWP Registration",
    tagline: "Indonesian tax ID for foreigners",
    category: "tax",
    features: [
      "Individual NPWP",
      "Company NPWP",
      "Fast registration",
      "Online process",
    ],
    waMessage:
      "Hi, I am interested in NPWP registration. Can you give me more info?",
  },
  {
    serviceKey: "property-advisory",
    title: "Property Advisory",
    tagline: "Safe property acquisition in Bali",
    category: "property",
    features: [
      "Due diligence",
      "Title verification",
      "PT PMA HGB & leasehold structuring",
      "Legal protection",
    ],
    waMessage:
      "Hi, I am interested in property advisory services. Can you give me more info?",
    badge: "For business owners",
  },
  {
    serviceKey: "property-lease",
    title: "Lease Agreement",
    tagline: "Secure long-term leases",
    category: "property",
    features: [
      "Notarized contract",
      "Up to 25+25 years",
      "English translation",
      "Full legal review",
    ],
    waMessage:
      "Hi, I am interested in lease agreement services. Can you give me more info?",
  },
];
