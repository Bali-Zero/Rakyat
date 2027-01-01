import type { Metadata } from "next";
import Link from "next/link";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { BreadcrumbJsonLd } from "@/components/seo";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";
import { PROPERTY_SERVICE_ALTERNATES } from "@/lib/seo/hreflang-alternates";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

export type PropertyServiceLocale = "it" | "fr";

const ORIGIN = "https://balizero.com";

export { PROPERTY_SERVICE_ALTERNATES };

interface LocalizedPropertyCopy {
  locale: PropertyServiceLocale;
  ogLocale: string;
  metaTitle: string;
  metaDescription: string;
  eyebrow: string;
  h1: string;
  directAnswer: string;
  homeLabel: string;
  homeHref: string;
  crumbLabel: string;
  pricesHeading: string;
  pricesNote: string;
  pmaLabel: string;
  pmaSub: string;
  slsLabel: string;
  slsSub: string;
  ctaLabel: string;
  englishLinkLabel: string;
  stepsHeading: string;
  steps: ReadonlyArray<{ title: string; detail: string }>;
  tableHeading: string;
  tableCols: readonly [string, string, string, string];
  tableRows: ReadonlyArray<readonly [string, string, string, string]>;
  mistakesHeading: string;
  mistakes: readonly string[];
  leadsHeading: string;
  leadsNote: string;
  faqHeading: string;
  faqs: ReadonlyArray<{ q: string; a: string }>;
  guidesHeading: string;
  guides: ReadonlyArray<{ href: string; label: string }>;
}

const COPY: Record<PropertyServiceLocale, LocalizedPropertyCopy> = {
  it: {
    locale: "it",
    ogLocale: "it_IT",
    metaTitle: "Comprare Villa a Bali | Due Diligence & HGB | Bali Zero",
    metaDescription:
      "Due diligence immobiliare indipendente a Bali (non broker): certificati BPN, zonizzazione LP2B/Perda 4/2026, PBG/SLF, Leasehold e HGB via PT PMA.",
    eyebrow: "Bali Zero · Due Diligence Immobiliare Indipendente (Italiano)",
    h1: "Comprare Casa o Villa a Bali: Due Diligence Legale e Strutture per Stranieri",
    directAnswer:
      "Gli stranieri non possono detenere terreni in piena proprietà (Hak Milik) in Indonesia. Le tre vie legali a Bali sono il Leasehold (Hak Sewa), il Diritto d'Uso (Hak Pakai) o il Diritto di Costruzione (HGB) tramite PT PMA. Bali Zero agisce come consulenza indipendente di due diligence e compliance (non uno studio legale e mai come broker venditore), verificando certificati BPN, zonizzazione RTRW/LP2B, permessi PBG/SLF e contratti prima dell'atto davanti a un notaio PPAT indipendente.",
    homeLabel: "Home Italia",
    homeHref: "/it",
    crumbLabel: "Immobiliare e Due Diligence",
    pricesHeading: "Servizi Correlati a Listino (Tariffe Live Bali Zero)",
    pricesNote: "La due diligence legale, la redazione del contratto Hak Sewa e le pratiche PBG/SLF sono preventivate su misura in base al terreno e al numero di certificati; qui sotto i servizi correlati a listino fisso.",
    pmaLabel: "Costituzione PT PMA (Holding HGB)",
    pmaSub: "Società a capitale estero idonea a detenere certificati SHGB fino a 80 anni su terreno statale/HPL (PP 18/2021 art. 37)",
    slsLabel: "SLS — Villa & Boutique Accommodation",
    slsSub: "Certificazione igienico-sanitaria per ville/boutique idonee (nota: KBLI 55203 chiuso alle nuove PT PMA; test di laboratorio KAN a carico del cliente)",
    ctaLabel: "Richiedi Audit Immobiliare Indipendente su WhatsApp →",
    englishLinkLabel: "Versione inglese completa (/services/property)",
    stepsHeading: "Verifica Legale Indipendente in 4 Fasi",
    steps: [
      { title: "1. Verifica certificato fondiario BPN e gravami", detail: "Controlliamo l'originale SHM, SHGB o SHP direttamente nel registro BPN per accertare titolarità, confini catastali e assenza di ipoteche o contenziosi." },
      { title: "2. Audit zonizzazione urbanistica (RTRW / RDTR / LP2B)", detail: "Verifichiamo se il lotto ricade in zona Turistica (Pink), Residenziale (Yellow) o agricola protetta Green Zone / LP2B (dove edificare è vietato ex UU 41/2009 art. 44 & 72 e Perda Bali 4/2026)." },
      { title: "3. Controllo PBG, SLF, accesso stradale e tasse PBB", detail: "Audit dei permessi edilizi SIMBG (PBG e certificato di abitabilità SLF), servitù di passaggio notarile e ricevute PBB pregresse prima della firma." },
      { title: "4. Struttura legale e revisione contratto PPAT", detail: "Redazione e revisione di clausole di proroga, successione e subaffitto Hak Sewa, oppure trasferimento SHGB tramite PT PMA davanti a notaio PPAT indipendente." },
    ],
    tableHeading: "Confronto Strutture Legali Immobiliari per Stranieri a Bali",
    tableCols: ["Struttura", "Titolare Idoneo", "Durata Legale Massima", "Affitto Commerciale"],
    tableRows: [
      ["Hak Sewa (Leasehold)", "Persona fisica o società straniera", "Contrattuale (tipicamente 25–30 anni iniziali + clausole di proroga notarili)", "Soggetto a zonizzazione, PBG/SLF e licenza operativa"],
      ["Hak Pakai (Diritto d'Uso)", "Straniero residente con permesso idoneo (soglie minime di valore)", "Fino a 80 anni su terreno statale/HPL (30 + 20 + 30 anni ex PP 18/2021 art. 52(1); 30 anni su Hak Milik ex art. 52(3))", "Solo uso residenziale — vietato l'affitto alberghiero"],
      ["HGB tramite PT PMA", "Società indonesiana a capitale estero (PT PMA)", "Fino a 80 anni su terreno statale/HPL (30 + 20 + 30 anni con approvazione per fase ex PP 18/2021 art. 37; 30 anni su Hak Milik ex art. 37(2))", "Sì, con KBLI 2025 idoneo, Pink Zone, PBG e SLF"],
      ["Nominee Hak Milik", "ILLEGALE per cittadini stranieri", "Nullo di diritto (UUPA UU 5/1960 art. 21(1) & 26(2): il terreno passa allo Stato; art. 33 UU 25/2007 vieta e rende nulli separatamente i nominee su azioni PT)", "Non tutelabile — rischio di perdita integrale del capitale"],
    ],
    mistakesHeading: "Errori Comuni da Evitare Quando Si Compra a Bali",
    mistakes: [
      "Versare una caparra non rimborsabile prima di verificare che il terreno non sia in Green Zone / LP2B protetta (Perda Bali 4/2026).",
      "Firmare accordi paralleli con un prestanome indonesiano (nominee Hak Milik): nulli per legge ed esposti alla perdita totale dell'investimento.",
      "Acquistare una villa già costruita senza verificare che PBG e SLF corrispondano allo stato di fatto e che l'accesso stradale sia garantito per atto notarile.",
      "Accettare clausole di rinnovo leasehold vaghe senza formula di prezzo né diritti chiari di eredità o cessione.",
    ],
    leadsHeading: "Referenti del Desk Immobiliare & Corporate Bali Zero",
    leadsNote: "Verificato a dicembre 2026 · Fonti ufficiali: regolamento fondiario UU 5/1960 (UUPA), PP 18/2021 art. 37 & 52 (peraturan.go.id), PP 16/2021 PBG/SLF (simbg.pu.go.id), UU 41/2009 art. 44 & 72 & Perda Bali 4/2026 (LP2B).",
    faqHeading: "Domande Frequenti su Acquisto Villa e Leasehold a Bali",
    faqs: [
      { q: "Uno straniero può comprare casa o villa in Indonesia?", a: "Gli stranieri non possono detenere la piena proprietà Hak Milik, ma possono stipulare contratti Leasehold (Hak Sewa, in genere 25-30 anni iniziali con clausole notarili di rinnovo), acquisire Hak Pakai residenziale (fino a 80 anni su terreno statale/HPL; 30 anni su Hak Milik) oppure detenere diritti di costruzione HGB tramite una società PT PMA (fino a 80 anni su terreno statale/HPL; 30 anni su Hak Milik)." },
      { q: "Cos'è il diritto Hak Guna Bangunan (HGB) tramite PT PMA?", a: "L'HGB è il diritto legale di costruire e possedere immobili su un terreno. Ai sensi dell'art. 37 del PP 18/2021, una PT PMA può detenere l'HGB fino a 80 anni totali su terreno statale o HPL (30 anni iniziali + 20 di estensione + 30 di rinnovo, ciascuna fase soggetta ad approvazione); su terreno Hak Milik, l'art. 37(2) fissa la durata massima a 30 anni rinnovabile con nuovo atto." },
      { q: "Un accordo con prestanome (nominee) per Hak Milik è sicuro?", a: "No. Gli accordi nominee su terreni Hak Milik sono vietati e nulli di diritto ai sensi della Legge Agraria UU 5/1960 art. 21(1) e 26(2) (il terreno passa allo Stato); la Legge 25/2007 art. 33 vieta e rende nulli separatamente i nominee sulle azioni di una PT. Vanno usati solo PT PMA (HGB) o leasehold notarile." },
      { q: "Qual è la differenza tra vecchio IMB e nuovi permessi PBG e SLF?", a: "L'IMB (Izin Mendirikan Bangunan) è stato abolito e sostituito dal PP 16/2021 con il PBG (Persetujuan Bangunan Gedung) per l'approvazione edilizia e l'SLF (Sertifikat Laik Fungsi) per l'agibilità, gestiti sul portale SIMBG insieme alla conformità urbanistica PKKPR." },
    ],
    guidesHeading: "Guide Approfondite e Controllo Zonizzazione",
    guides: [
      { href: "/it/property/buying-property-bali-foreigners-guide", label: "Guida Comprare Proprietà a Bali per Stranieri (Hak Sewa, HGB, Hak Pakai)" },
      { href: "/it/property/property-due-diligence-bali", label: "Checklist Due Diligence Immobiliare Bali (BPN, Zonizzazione, PBG)" },
      { href: "/it/property/land-certificates-indonesia-guide", label: "Certificati Fondiari Indonesiani Spiegati: SHM, SHGB, SHP e SHMSRS" },
      { href: "/it/property/leasehold-vs-freehold", label: "Leasehold vs Freehold in Indonesia: Diritti, Rischi e Durate" },
      { href: "/property/due-diligence-checklist", label: "Checklist Interattiva Due Diligence Immobiliare Bali (12 Controlli)" },
      { href: "/property/eligibility", label: "Strumento di Verifica Idoneità Terreno e Zonizzazione Bali" },
    ],
  },
  fr: {
    locale: "fr",
    ogLocale: "fr_FR",
    metaTitle: "Acheter une Villa à Bali | Leasehold & HGB | Bali Zero",
    metaDescription:
      "Due diligence immobilière indépendante à Bali (hors courtage) : titres BPN, zonage LP2B/Perda 4/2026, permis PBG/SLF, bail Hak Sewa et HGB PT PMA.",
    eyebrow: "Bali Zero · Audit Juridique Immobilier Indépendant (Français)",
    h1: "Acheter une Villa à Bali en tant qu'Étranger : Leasehold, HGB et Due Diligence",
    directAnswer:
      "Un étranger ne peut pas détenir la pleine propriété foncière (Hak Milik) en Indonésie. Les trois cadres légaux à Bali sont le bail de longue durée (Hak Sewa / Leasehold), le droit d'usage (Hak Pakai) ou le droit de construire (HGB) via une société PT PMA. Bali Zero intervient comme conseil indépendant en due diligence et conformité (non cabinet d'avocats et jamais agent immobilier) pour vérifier titres BPN, zonage RTRW/LP2B, permis PBG/SLF et contrats avant signature devant notaire PPAT indépendant.",
    homeLabel: "Accueil Français",
    homeHref: "/fr",
    crumbLabel: "Immobilier & Due Diligence",
    pricesHeading: "Services Associés au Tarif Public (Catalogue Live Bali Zero)",
    pricesNote: "La due diligence juridique, la rédaction du bail Hak Sewa et l'audit PBG/SLF font l'objet d'un devis selon la parcelle et les certificats ; ci-dessous les prestations connexes à tarif catalogue fixe.",
    pmaLabel: "Création PT PMA (Structure HGB)",
    pmaSub: "Société à capitaux étrangers habilitée à détenir un titre SHGB jusqu'à 80 ans sur terrain d'État/HPL (PP 18/2021 art. 37)",
    slsLabel: "SLS — Villa & Boutique Accommodation",
    slsSub: "Certification sanitaire pour villas/boutiques éligibles (note : KBLI 55203 fermé aux nouvelles PT PMA ; analyses laboratoire KAN en sus)",
    ctaLabel: "Demander un Audit Immobilier Indépendant sur WhatsApp →",
    englishLinkLabel: "Version anglaise complète (/services/property)",
    stepsHeading: "Notre Audit Juridique Indépendant en 4 Étapes",
    steps: [
      { title: "1. Vérification du certificat foncier BPN et des charges", detail: "Contrôle direct du titre original (SHM, SHGB ou SHP) auprès du cadastre national BPN afin de confirmer le propriétaire réel, les bornes et l'absence d'hypothèque ou de litige." },
      { title: "2. Audit de zonage (RTRW / RDTR / LP2B)", detail: "Vérification si la parcelle se situe en zone Touristique (Pink), Résidentielle (Yellow) ou agricole protégée Green Zone / LP2B (construction interdite sous UU 41/2009 art. 44 & 72 et Perda Bali 4/2026)." },
      { title: "3. Contrôle PBG, SLF, accès routier et impôts PBB", detail: "Vérification des permis de construire SIMBG (PBG et certificat de conformité SLF), de la servitude d'accès notariée et des quittances PBB antérieures." },
      { title: "4. Structuration juridique et revue notariale PPAT", detail: "Rédaction ou révision des clauses de prolongation, succession et sous-location Hak Sewa, ou acquisition SHGB via PT PMA devant un notaire PPAT indépendant." },
    ],
    tableHeading: "Comparatif des Structures Immobilières Légales pour Étrangers à Bali",
    tableCols: ["Structure", "Titulaire Éligible", "Durée Légale Maximale", "Location Commerciale"],
    tableRows: [
      ["Hak Sewa (Leasehold)", "Particulier ou société étrangère", "Contractuelle (souvent 25–30 ans initiaux + clause notariale de prolongation)", "Sous réserve de zonage, PBG/SLF et licence d'exploitation"],
      ["Hak Pakai (Droit d'Usage)", "Résident étranger titulaire d'un permis éligible (seuils de valeur)", "Jusqu'à 80 ans sur terrain d'État/HPL (30 + 20 + 30 ans selon PP 18/2021 art. 52(1) ; 30 ans sur Hak Milik ex art. 52(3))", "Usage résidentiel uniquement — interdit en location hôtelière"],
      ["HGB via PT PMA", "Société indonésienne à capitaux étrangers (PT PMA)", "Jusqu'à 80 ans sur terrain d'État/HPL (30 + 20 + 30 ans avec approbation par étape selon PP 18/2021 art. 37 ; 30 ans sur Hak Milik ex art. 37(2))", "Oui, avec code KBLI 2025 adapté, Pink Zone, PBG et SLF"],
      ["Prête-nom (Nominee Hak Milik)", "ILLÉGAL pour les étrangers", "Nul de plein droit (UUPA UU 5/1960 art. 21(1) & 26(2) : le terrain revient à l'État ; art. 33 UU 25/2007 interdit et annule séparément les prête-noms sur parts de PT)", "Inopposable — risque de perte totale du capital"],
    ],
    mistakesHeading: "Erreurs Courantes à Éviter avant d'Acheter à Bali",
    mistakes: [
      "Verser un dépôt non remboursable avant de vérifier que le terrain n'est pas classé en zone verte agricole LP2B protégée (Perda Bali 4/2026).",
      "Signer un montage prête-nom (nominee) sur un titre Hak Milik : nul de plein droit en droit agraire indonésien (UU 5/1960 art. 21(1) & 26(2) : le terrain revient à l'État).",
      "Acheter une villa existante sans confirmer que le PBG et le SLF correspondent au bâti réel et qu'un accès routier légal existe par acte notarié.",
      "Accepter une clause de renouvellement leasehold imprécise, sans formule tarifaire ni droits clairs de transmission ou de sous-location.",
    ],
    leadsHeading: "Responsables du Pôle Immobilier & Corporate Bali Zero",
    leadsNote: "Vérifié en décembre 2026 · Sources officielles : Loi agraire UU 5/1960 (UUPA), PP 18/2021 art. 37 & 52 (peraturan.go.id), PP 16/2021 PBG/SLF (simbg.pu.go.id), UU 41/2009 art. 44 & 72 & Perda Bali 4/2026 (LP2B).",
    faqHeading: "Questions Fréquentes sur l'Achat de Villa et le Leasehold à Bali",
    faqs: [
      { q: "Un étranger peut-il acheter une maison ou une villa en Indonésie ?", a: "Les étrangers ne peuvent pas détenir la pleine propriété Hak Milik, mais peuvent signer un bail longue durée Hak Sewa (généralement 25 à 30 ans initiaux avec clauses notariées de prolongation), acquérir un Hak Pakai résidentiel (jusqu'à 80 ans sur terrain d'État/HPL ; 30 ans sur Hak Milik) ou détenir un droit de construire HGB via une PT PMA (jusqu'à 80 ans sur terrain d'État/HPL ; 30 ans sur Hak Milik)." },
      { q: "Qu'est-ce que le droit Hak Guna Bangunan (HGB) via PT PMA ?", a: "Le HGB est le droit légal de construire et de posséder des bâtiments sur un terrain. En vertu de l'article 37 du PP 18/2021, une PT PMA peut détenir un HGB jusqu'à 80 ans cumulés sur terrain d'État ou HPL (30 ans initiaux + 20 ans de prolongation + 30 ans de renouvellement, chaque étape soumise à approbation) ; sur terrain Hak Milik, l'art. 37(2) limite le HGB à 30 ans renouvelables par nouvel acte." },
      { q: "Un montage prête-nom (nominee) sur un Hak Milik est-il légal ?", a: "Non. Les accords de prête-nom fonciers sur un Hak Milik sont interdits et nuls de plein droit en vertu de la Loi agraire UU 5/1960 art. 21(1) et 26(2) (le terrain revient à l'État) ; la Loi 25/2007 art. 33 interdit et annule séparément les prête-noms sur les parts sociales de PT. Privilégiez une PT PMA (HGB) ou un bail notarié." },
      { q: "Quelle est la différence entre l'ancien IMB et les permis PBG / SLF ?", a: "L'IMB (Izin Mendirikan Bangunan) a été supprimé et remplacé par le PP 16/2021 par le PBG (Persetujuan Bangunan Gedung) pour l'autorisation de construire et le SLF (Sertifikat Laik Fungsi) pour la conformité d'occupation, instruits via SIMBG avec la conformité spatiale PKKPR." },
    ],
    guidesHeading: "Guides Juridiques Immobiliers & Vérification Zonage",
    guides: [
      { href: "/fr/property/buying-property-bali-foreigners-guide", label: "Guide Acheter une Propriété à Bali pour Étrangers (Hak Sewa, HGB, Hak Pakai)" },
      { href: "/fr/property/property-due-diligence-bali", label: "Checklist Due Diligence Immobilière à Bali (BPN, Zonage, PBG)" },
      { href: "/fr/property/land-certificates-indonesia-guide", label: "Certificats Fonciers en Indonésie : SHM, SHGB, SHP et SHMSRS" },
      { href: "/fr/property/leasehold-vs-freehold", label: "Leasehold vs Freehold en Indonésie : Droits, Risques et Durées" },
      { href: "/property/due-diligence-checklist", label: "Checklist Interactive Due Diligence Immobilière à Bali (12 Points)" },
      { href: "/property/eligibility", label: "Outil de Vérification d'Éligibilité et de Zonage à Bali" },
    ],
  },
};

export function buildLocalizedPropertyMetadata(locale: PropertyServiceLocale): Metadata {
  const c = COPY[locale];
  const url = PROPERTY_SERVICE_ALTERNATES[locale];
  return {
    title: { absolute: c.metaTitle },
    description: c.metaDescription,
    alternates: { canonical: url, languages: { ...PROPERTY_SERVICE_ALTERNATES } },
    openGraph: {
      type: "website", siteName: "Bali Zero", locale: c.ogLocale, title: c.metaTitle, description: c.metaDescription, url,
      images: [{ url: "/static/og-image.jpg", width: 1200, height: 630, alt: c.metaTitle }],
    },
    twitter: { card: "summary_large_image", site: "@balizero", creator: "@balizero", title: c.metaTitle, description: c.metaDescription },
  };
}

export function LocalizedPropertyServicePage({ locale }: { locale: PropertyServiceLocale }) {
  const c = COPY[locale];
  const pageUrl = PROPERTY_SERVICE_ALTERNATES[locale];
  const pmaPrice = getExactSnapshotPrice("company_services", "New Company (PT PMA)");
  const slsPrice = getExactSnapshotPrice("company_services", "SLS — Villa & Boutique Accommodation");
  const waHref = buildWhatsAppLink("property", locale === "it" ? "Ciao Bali Zero! Vorrei una due diligence immobiliare indipendente a Bali." : "Bonjour Bali Zero ! Je souhaite un audit juridique immobilier indépendant à Bali.");

  const serviceJsonLd = {
    "@context": "https://schema.org", "@type": "Service", name: c.h1, description: c.metaDescription, url: pageUrl, inLanguage: locale,
    areaServed: [{ "@type": "AdministrativeArea", name: "Bali" }, { "@type": "Country", name: "Indonesia" }],
    provider: { "@type": "Organization", name: "PT BAYU BALI NOL (trading as Bali Zero)", url: ORIGIN },
  };
  const faqJsonLd = {
    "@context": "https://schema.org", "@type": "FAQPage",
    mainEntity: c.faqs.map((f) => ({ "@type": "Question", name: f.q, acceptedAnswer: { "@type": "Answer", text: f.a } })),
  };

  return (
    <article lang={locale} className="mx-auto max-w-4xl px-4 py-10 sm:px-6 sm:py-14 space-y-10">
      <ContentLangSync locale={locale} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(serviceJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(faqJsonLd) }} />
      <BreadcrumbJsonLd items={[{ name: c.homeLabel, url: `${ORIGIN}${c.homeHref}` }, { name: c.crumbLabel, url: pageUrl }]} />

      <header className="space-y-4">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--text-secondary)]">{c.eyebrow}</p>
        <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight">{c.h1}</h1>
        <p className="text-base sm:text-lg leading-relaxed text-[var(--text-secondary)]">{c.directAnswer}</p>
        <div className="flex flex-wrap items-center gap-3 pt-1">
          <a href={waHref} target="_blank" rel="noopener noreferrer" className="rounded-xl bg-[#1a1a1a] px-5 py-2.5 text-sm font-semibold text-white hover:opacity-90">{c.ctaLabel}</a>
          <Link href="/services/property" className="text-sm font-medium underline underline-offset-4">{c.englishLinkLabel}</Link>
        </div>
      </header>

      {(pmaPrice || slsPrice) && (
        <section aria-labelledby="property-prices-heading" className="space-y-3">
          <h2 id="property-prices-heading" className="text-xl font-bold">{c.pricesHeading}</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {pmaPrice && (
              <div className="rounded-xl border border-[var(--border-default)] p-5">
                <p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">{c.pmaLabel}</p>
                <p className="mt-1 text-2xl font-extrabold">{pmaPrice}</p>
                <p className="mt-1.5 text-xs text-[var(--text-secondary)]">{c.pmaSub}</p>
              </div>
            )}
            {slsPrice && (
              <div className="rounded-xl border border-[var(--border-default)] p-5">
                <p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">{c.slsLabel}</p>
                <p className="mt-1 text-2xl font-extrabold">{slsPrice}</p>
                <p className="mt-1.5 text-xs text-[var(--text-secondary)]">{c.slsSub}</p>
              </div>
            )}
          </div>
          <p className="text-xs text-[var(--text-secondary)]">{c.pricesNote}</p>
        </section>
      )}

      <section aria-labelledby="steps-heading" className="space-y-3">
        <h2 id="steps-heading" className="text-xl font-bold">{c.stepsHeading}</h2>
        <ol className="space-y-2.5">
          {c.steps.map((s) => (
            <li key={s.title} className="rounded-xl border border-[var(--border-default)] p-4">
              <h3 className="text-base font-semibold">{s.title}</h3>
              <p className="mt-1 text-sm leading-relaxed text-[var(--text-secondary)]">{s.detail}</p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="table-heading" className="space-y-3">
        <h2 id="table-heading" className="text-xl font-bold">{c.tableHeading}</h2>
        <div className="overflow-x-auto rounded-xl border border-[var(--border-default)]">
          <table className="w-full text-left text-sm border-collapse">
            <thead>
              <tr className="border-b border-[var(--border-default)]">
                {c.tableCols.map((col) => (<th key={col} scope="col" className="px-4 py-3 font-semibold">{col}</th>))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-default)]">
              {c.tableRows.map((r) => (
                <tr key={r[0]}><th scope="row" className="px-4 py-3 font-semibold">{r[0]}</th><td className="px-4 py-3">{r[1]}</td><td className="px-4 py-3">{r[2]}</td><td className="px-4 py-3">{r[3]}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="mistakes-heading" className="space-y-2">
        <h2 id="mistakes-heading" className="text-xl font-bold">{c.mistakesHeading}</h2>
        <ul className="list-disc pl-5 space-y-1.5 text-sm leading-relaxed">
          {c.mistakes.map((m) => (<li key={m}>{m}</li>))}
        </ul>
      </section>

      <section aria-labelledby="leads-heading" className="rounded-xl border border-[var(--border-default)] p-5 space-y-2 text-sm">
        <h2 id="leads-heading" className="text-base font-bold">{c.leadsHeading}</h2>
        <p><Link href="/team" className="font-semibold underline underline-offset-4">{locale === "it" ? "Bali Zero Property & Corporate Desk" : "Pôle Immobilier & Corporate Bali Zero"}</Link> ({locale === "it" ? "Direzione & Corporate Compliance · Kerobokan, Bali" : "Direction & Conformité Corporate · Kerobokan, Bali"})</p>
        <p className="text-xs text-[var(--text-secondary)]">{c.leadsNote}</p>
      </section>

      <section aria-labelledby="faq-heading" className="space-y-4">
        <h2 id="faq-heading" className="text-xl font-bold">{c.faqHeading}</h2>
        <div className="space-y-3">
          {c.faqs.map((item) => (<div key={item.q} className="rounded-xl border border-[var(--border-default)] p-4"><h3 className="text-base font-semibold">{item.q}</h3><p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">{item.a}</p></div>))}
        </div>
      </section>

      <nav aria-label={c.guidesHeading} className="rounded-xl border border-[var(--border-default)] p-5 space-y-2 text-sm">
        <p className="font-semibold">{c.guidesHeading}</p>
        <ul className="list-disc pl-5 space-y-1">
          {c.guides.map((g) => (<li key={g.href}><Link href={g.href} className="underline underline-offset-4">{g.label}</Link></li>))}
        </ul>
      </nav>
    </article>
  );
}
