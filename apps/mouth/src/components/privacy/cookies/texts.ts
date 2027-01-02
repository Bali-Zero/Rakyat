import type { Locale } from "@/i18n/types";

/** Every cookie the code sets, in the order of the page; `cookies.test.tsx` reads the code. */
export const COOKIES = [
  ["nz_access_token", "essential"],
  ["nz_csrf_token", "essential"],
  ["garuda_session", "essential"],
  ["garuda_result_session", "essential"],
  ["garuda_magic_pending", "essential"],
  ["bz_assessment_session", "essential"],
  ["bz_tax_iv", "essential"],
  ["vo_internal", "essential"],
  ["bz_lang", "preferences"],
  ["bz_voa_lang", "preferences"],
  ["bz_session", "statistics"],
  ["_ga / _ga_*", "statistics"],
] as const;

type Name = (typeof COOKIES)[number][0];
type Kind = (typeof COOKIES)[number][1];

export interface CookieText {
  title: string;
  description: string;
  eyebrow: string;
  updated: string;
  lead: string;
  purpose: string;
  kinds: Record<Kind, string>;
  /** How long it stays in the browser, and what it is for. */
  about: Record<Name, [lifetime: string, purpose: string]>;
  lifetime: string;
  managing: string;
  paragraphs: [string, string];
  /** May hold [links](/path). */
  questions: string;
}

export const COOKIE_TEXTS: Record<Locale, CookieText> = {
  en: {
    title: "Cookie Policy",
    description:
      "Which cookies balizero.com and our client portal set, what each one is for and how long it stays in your browser.",
    eyebrow: "Legal",
    updated: "Last updated: January 2027",
    lead: "We use cookies to keep the site working, to remember your choices and to understand how people use it. Here is what we set and why.",
    purpose: "Purpose",
    kinds: {
      essential: "Essential",
      preferences: "Preferences",
      statistics: "Statistics",
    },
    about: {
      nz_access_token: [
        "while your sign-in lasts",
        "Keeps you signed in on our client portal and internal pages",
      ],
      nz_csrf_token: [
        "while your sign-in lasts",
        "Checks that a request comes from our own page",
      ],
      garuda_session: [
        "until you close the browser",
        "Keeps you signed in to your Visa on Arrival request",
      ],
      garuda_result_session: [
        "until you close the browser",
        "Shows the result of your Visa on Arrival check only to you",
      ],
      garuda_magic_pending: [
        "10 minutes",
        "Finishes the sign-in when you open the link in our email",
      ],
      bz_assessment_session: [
        "12 hours",
        "Shows that a job test was opened on our own page",
      ],
      bz_tax_iv: ["12 hours", "Lets a job candidate into our tax interview"],
      vo_internal: ["30 days", "Opens pages that only our team can see"],
      bz_lang: ["1 year", "The language of our client portal"],
      bz_voa_lang: [
        "1 hour",
        "The language you asked for in the Visa on Arrival check",
      ],
      bz_session: [
        "30 days",
        "A random number for your visit to balizero.com: which pages you open and which site or campaign you came from. When you write to us or sign in, it tells us which page brought you",
      ],
      "_ga / _ga_*": [
        "up to 2 years",
        "Google Analytics: page views and traffic sources, with anonymized IP",
      ],
    },
    lifetime:
      "Cookie lifetime is how long the cookie stays in your browser; how long we keep analytics data is set out in our Privacy Policy.",
    managing: "Managing cookies",
    paragraphs: [
      "Essential cookies cannot be disabled without breaking login. On our client portal (my.balizero.com), Google Analytics cookies stay off. On balizero.com, Google Analytics storage and our own bz_session are on by default, and advertising storage is always off. You can delete these cookies at any time in your browser settings or contact us; on balizero.com they will be set again on your next visit.",
      "Some pages also keep small notes in your browser without a cookie: your language and colors, the articles you liked, the boxes you ticked in a list, a chat you started, with a random code for your browser, messages you pinned, the answers you give to our visa tools, and those of a job interview you have not finished. If you sign in, your browser also holds your sign-in and the name and email of your account, until you sign out, or until our pages remove them after the sign-in has expired. The other notes are kept in your browser until they expire, or until you clear the data of our site in your browser settings.",
    ],
    questions:
      "For questions, contact [privacy@balizero.com](mailto:privacy@balizero.com). See also our [Privacy Policy](/privacy).",
  },
  id: {
    title: "Kebijakan Cookie",
    description:
      "Cookie apa yang dipasang balizero.com dan portal klien kami, kegunaannya, dan berapa lama cookie itu tersimpan di peramban Anda.",
    eyebrow: "Informasi Hukum",
    updated: "Terakhir diperbarui: Januari 2027",
    lead: "Kami memakai cookie agar situs berfungsi, untuk mengingat pilihan Anda, dan untuk memahami bagaimana situs dipakai. Inilah cookie yang kami pasang dan alasannya.",
    purpose: "Kegunaan",
    kinds: {
      essential: "Wajib",
      preferences: "Preferensi",
      statistics: "Statistik",
    },
    about: {
      nz_access_token: [
        "selama Anda masih login",
        "Menjaga Anda tetap login di portal klien dan halaman internal kami",
      ],
      nz_csrf_token: [
        "selama Anda masih login",
        "Memeriksa bahwa sebuah permintaan berasal dari halaman kami sendiri",
      ],
      garuda_session: [
        "sampai Anda menutup peramban",
        "Menjaga Anda tetap login ke permohonan Visa on Arrival Anda",
      ],
      garuda_result_session: [
        "sampai Anda menutup peramban",
        "Menampilkan hasil pemeriksaan Visa on Arrival hanya kepada Anda",
      ],
      garuda_magic_pending: [
        "10 menit",
        "Menyelesaikan login saat Anda membuka tautan di email kami",
      ],
      bz_assessment_session: [
        "12 jam",
        "Menunjukkan bahwa tes kerja dibuka di halaman kami sendiri",
      ],
      bz_tax_iv: [
        "12 jam",
        "Memberi pelamar kerja akses ke wawancara pajak kami",
      ],
      vo_internal: [
        "30 hari",
        "Membuka halaman yang hanya dapat dilihat tim kami",
      ],
      bz_lang: ["1 tahun", "Bahasa portal klien kami"],
      bz_voa_lang: [
        "1 jam",
        "Bahasa yang Anda pilih dalam pemeriksaan Visa on Arrival",
      ],
      bz_session: [
        "30 hari",
        "Nomor acak untuk kunjungan Anda ke balizero.com: halaman yang Anda buka dan situs atau kampanye asal Anda. Saat Anda menulis kepada kami atau login, nomor ini memberi tahu kami halaman mana yang membawa Anda",
      ],
      "_ga / _ga_*": [
        "paling lama 2 tahun",
        "Google Analytics: kunjungan halaman dan sumber kunjungan, dengan IP yang dianonimkan",
      ],
    },
    lifetime:
      "Masa berlaku cookie adalah lamanya cookie tersimpan di peramban Anda; berapa lama kami menyimpan data analitik dijelaskan dalam Kebijakan Privasi kami.",
    managing: "Mengelola cookie",
    paragraphs: [
      "Cookie wajib tidak dapat dinonaktifkan tanpa mengganggu login. Di portal klien kami (my.balizero.com), cookie Google Analytics tetap nonaktif. Di balizero.com, penyimpanan Google Analytics dan bz_session milik kami aktif secara bawaan, dan penyimpanan untuk iklan selalu nonaktif. Anda dapat menghapus cookie ini kapan saja di pengaturan peramban atau menghubungi kami; di balizero.com cookie ini akan dipasang lagi pada kunjungan berikutnya.",
      "Beberapa halaman juga menyimpan catatan kecil di peramban Anda tanpa cookie: bahasa dan warna pilihan Anda, artikel yang Anda sukai, kotak yang Anda centang dalam sebuah daftar, obrolan yang Anda mulai beserta kode acak untuk peramban Anda, pesan yang Anda sematkan, jawaban yang Anda berikan kepada alat visa kami, dan jawaban wawancara kerja yang belum Anda selesaikan. Jika Anda masuk ke akun Anda, peramban juga menyimpan status masuk itu beserta nama dan email akun Anda, sampai Anda keluar, atau sampai halaman kami menghapusnya setelah masa masuk itu berakhir. Catatan lainnya tersimpan di peramban Anda sampai masa berlakunya habis, atau sampai Anda menghapus data situs kami di pengaturan peramban.",
    ],
    questions:
      "Jika ada pertanyaan, hubungi [privacy@balizero.com](mailto:privacy@balizero.com). Lihat juga [Kebijakan Privasi](/id/privacy) kami.",
  },
  it: {
    title: "Cookie Policy",
    description:
      "Quali cookie impostano balizero.com e il nostro portale clienti, a cosa serve ciascuno e per quanto tempo resta nel tuo browser.",
    eyebrow: "Note legali",
    updated: "Ultimo aggiornamento: gennaio 2027",
    lead: "Usiamo i cookie per far funzionare il sito, per ricordare le tue scelte e per capire come viene usato. Ecco quali impostiamo e perché.",
    purpose: "A cosa serve",
    kinds: {
      essential: "Essenziale",
      preferences: "Preferenze",
      statistics: "Statistiche",
    },
    about: {
      nz_access_token: [
        "finché dura il tuo accesso",
        "Ti tiene collegato al portale clienti e alle nostre pagine interne",
      ],
      nz_csrf_token: [
        "finché dura il tuo accesso",
        "Controlla che una richiesta arrivi da una nostra pagina",
      ],
      garuda_session: [
        "finché non chiudi il browser",
        "Ti tiene collegato alla tua richiesta di Visa on Arrival",
      ],
      garuda_result_session: [
        "finché non chiudi il browser",
        "Mostra solo a te il risultato del controllo Visa on Arrival",
      ],
      garuda_magic_pending: [
        "10 minuti",
        "Completa l'accesso quando apri il link nella nostra email",
      ],
      bz_assessment_session: [
        "12 ore",
        "Mostra che una prova di lavoro è stata aperta dalla nostra pagina",
      ],
      bz_tax_iv: [
        "12 ore",
        "Fa entrare chi si candida nel nostro colloquio fiscale",
      ],
      vo_internal: [
        "30 giorni",
        "Apre le pagine che solo il nostro team può vedere",
      ],
      bz_lang: ["1 anno", "La lingua del portale clienti"],
      bz_voa_lang: [
        "1 ora",
        "La lingua che hai scelto nel controllo Visa on Arrival",
      ],
      bz_session: [
        "30 giorni",
        "Un numero casuale per la tua visita a balizero.com: quali pagine apri e da quale sito o campagna arrivi. Quando ci scrivi o fai l'accesso, ci dice quale pagina ti ha portato da noi",
      ],
      "_ga / _ga_*": [
        "fino a 2 anni",
        "Google Analytics: pagine viste e provenienza delle visite, con IP anonimizzato",
      ],
    },
    lifetime:
      "La durata di un cookie è il tempo in cui resta nel tuo browser; per quanto tempo teniamo i dati statistici è scritto nella nostra Informativa sulla privacy.",
    managing: "Gestire i cookie",
    paragraphs: [
      "I cookie essenziali non si possono disattivare senza compromettere l'accesso. Nel portale clienti (my.balizero.com) i cookie di Google Analytics restano spenti. Su balizero.com i dati salvati da Google Analytics e il nostro bz_session sono attivi per impostazione predefinita, e quelli per la pubblicità sono sempre spenti. Puoi cancellare questi cookie quando vuoi dalle impostazioni del browser, oppure scriverci; su balizero.com verranno impostati di nuovo alla visita successiva.",
      "Alcune pagine tengono anche piccole note nel tuo browser senza cookie: la lingua e i colori, gli articoli che ti sono piaciuti, le caselle che hai spuntato in un elenco, una chat che hai iniziato, con un codice casuale per il tuo browser, i messaggi che hai fissato in alto, le risposte che dai ai nostri strumenti per i visti e quelle di un colloquio di lavoro che non hai finito. Se entri nel tuo account, il browser tiene anche il tuo accesso, con il nome e l'email dell'account, finché non esci, o finché le nostre pagine non li tolgono dopo la scadenza dell'accesso. Le altre note restano nel tuo browser fino alla scadenza, o finché non cancelli i dati del nostro sito dalle impostazioni del browser.",
    ],
    questions:
      "Per domande scrivi a [privacy@balizero.com](mailto:privacy@balizero.com). Leggi anche la nostra [Informativa sulla privacy](/it/privacy).",
  },
  ru: {
    title: "Политика cookie",
    description:
      "Какие cookie устанавливают balizero.com и наш клиентский портал, для чего нужен каждый и сколько он остаётся в вашем браузере.",
    eyebrow: "Правовая информация",
    updated: "Обновлено: январь 2027 г.",
    lead: "Мы используем cookie, чтобы сайт работал, чтобы помнить ваш выбор и чтобы понимать, как сайтом пользуются. Вот какие cookie мы устанавливаем и зачем.",
    purpose: "Назначение",
    kinds: {
      essential: "Обязательный",
      preferences: "Предпочтения",
      statistics: "Статистика",
    },
    about: {
      nz_access_token: [
        "пока действует ваш вход",
        "Сохраняет ваш вход в клиентский портал и на наши внутренние страницы",
      ],
      nz_csrf_token: [
        "пока действует ваш вход",
        "Проверяет, что запрос пришёл с нашей страницы",
      ],
      garuda_session: [
        "пока вы не закроете браузер",
        "Сохраняет ваш вход в заявку на Visa on Arrival",
      ],
      garuda_result_session: [
        "пока вы не закроете браузер",
        "Показывает результат проверки Visa on Arrival только вам",
      ],
      garuda_magic_pending: [
        "10 минут",
        "Завершает вход, когда вы открываете ссылку из нашего письма",
      ],
      bz_assessment_session: [
        "12 часов",
        "Показывает, что тест для кандидата открыт на нашей странице",
      ],
      bz_tax_iv: [
        "12 часов",
        "Открывает кандидату наше собеседование по налогам",
      ],
      vo_internal: [
        "30 дней",
        "Открывает страницы, которые видит только наша команда",
      ],
      bz_lang: ["1 год", "Язык клиентского портала"],
      bz_voa_lang: [
        "1 час",
        "Язык, который вы выбрали в проверке Visa on Arrival",
      ],
      bz_session: [
        "30 дней",
        "Случайный номер вашего посещения balizero.com: какие страницы вы открываете и с какого сайта или из какой кампании пришли. Когда вы пишете нам или входите, он говорит нам, какая страница вас привела",
      ],
      "_ga / _ga_*": [
        "до 2 лет",
        "Google Analytics: просмотры страниц и источники переходов, с обезличенным IP",
      ],
    },
    lifetime:
      "Срок действия — это время, пока cookie остаётся в вашем браузере; сколько мы храним данные статистики, сказано в нашей Политике конфиденциальности.",
    managing: "Управление cookie",
    paragraphs: [
      "Обязательные cookie нельзя отключить, не нарушив вход. В клиентском портале (my.balizero.com) cookie Google Analytics остаются отключёнными. На balizero.com хранилище Google Analytics и наш bz_session включены по умолчанию, а рекламное хранилище всегда отключено. Вы можете в любой момент удалить эти cookie в настройках браузера или написать нам; на balizero.com они будут установлены снова при следующем посещении.",
      "Некоторые страницы также хранят в вашем браузере небольшие записи без cookie: язык и цвета, понравившиеся вам статьи, отмеченные пункты списка, начатый чат и случайный код вашего браузера, закреплённые сообщения, ответы, которые вы даёте нашим визовым инструментам, и ответы незаконченного собеседования о работе. Если вы входите в свой аккаунт, браузер хранит также данные входа, имя и email аккаунта, пока вы не выйдете или пока наши страницы не удалят их после окончания срока входа. Остальные записи хранятся в вашем браузере до истечения срока или пока вы не удалите данные нашего сайта в настройках браузера.",
    ],
    questions:
      "С вопросами пишите на [privacy@balizero.com](mailto:privacy@balizero.com). См. также нашу [Политику конфиденциальности](/ru/privacy).",
  },
  fr: {
    title: "Politique de cookies",
    description:
      "Quels cookies déposent balizero.com et notre portail client, à quoi sert chacun et combien de temps il reste dans votre navigateur.",
    eyebrow: "Mentions légales",
    updated: "Dernière mise à jour : janvier 2027",
    lead: "Nous utilisons des cookies pour faire fonctionner le site, retenir vos choix et comprendre comment il est utilisé. Voici ceux que nous déposons et pourquoi.",
    purpose: "À quoi il sert",
    kinds: {
      essential: "Essentiel",
      preferences: "Préférences",
      statistics: "Statistiques",
    },
    about: {
      nz_access_token: [
        "tant que dure votre connexion",
        "Vous garde connecté au portail client et à nos pages internes",
      ],
      nz_csrf_token: [
        "tant que dure votre connexion",
        "Vérifie qu'une demande vient bien de notre page",
      ],
      garuda_session: [
        "jusqu'à la fermeture du navigateur",
        "Vous garde connecté à votre demande de Visa on Arrival",
      ],
      garuda_result_session: [
        "jusqu'à la fermeture du navigateur",
        "Montre à vous seul le résultat de la vérification Visa on Arrival",
      ],
      garuda_magic_pending: [
        "10 minutes",
        "Termine la connexion quand vous ouvrez le lien de notre e-mail",
      ],
      bz_assessment_session: [
        "12 heures",
        "Montre qu'un test d'embauche a été ouvert sur notre page",
      ],
      bz_tax_iv: ["12 heures", "Ouvre à un candidat notre entretien fiscal"],
      vo_internal: [
        "30 jours",
        "Ouvre les pages que seule notre équipe peut voir",
      ],
      bz_lang: ["1 an", "La langue du portail client"],
      bz_voa_lang: [
        "1 heure",
        "La langue choisie dans la vérification Visa on Arrival",
      ],
      bz_session: [
        "30 jours",
        "Un numéro aléatoire pour votre visite de balizero.com : les pages que vous ouvrez et le site ou la campagne d'où vous venez. Quand vous nous écrivez ou vous connectez, il nous dit quelle page vous a amené",
      ],
      "_ga / _ga_*": [
        "jusqu'à 2 ans",
        "Google Analytics : pages vues et provenance des visites, avec IP anonymisée",
      ],
    },
    lifetime:
      "La durée d'un cookie est le temps pendant lequel il reste dans votre navigateur ; la durée de conservation des données statistiques est indiquée dans notre Politique de confidentialité.",
    managing: "Gérer les cookies",
    paragraphs: [
      "Les cookies essentiels ne peuvent pas être désactivés sans empêcher la connexion. Sur le portail client (my.balizero.com), les cookies de Google Analytics restent désactivés. Sur balizero.com, le stockage de Google Analytics et notre bz_session sont actifs par défaut, et le stockage publicitaire est toujours désactivé. Vous pouvez supprimer ces cookies à tout moment dans les réglages de votre navigateur ou nous écrire ; sur balizero.com, ils seront déposés de nouveau à votre prochaine visite.",
      "Certaines pages gardent aussi de petites notes dans votre navigateur, sans cookie : votre langue et vos couleurs, les articles que vous avez aimés, les cases cochées dans une liste, une discussion commencée, avec un code aléatoire propre à votre navigateur, les messages épinglés, les réponses que vous donnez à nos outils de visa et celles d'un entretien d'embauche que vous n'avez pas terminé. Si vous vous connectez à votre compte, votre navigateur garde aussi votre connexion, avec le nom et l'e-mail du compte, jusqu'à ce que vous vous déconnectiez, ou que nos pages les effacent après la fin de la connexion. Les autres notes restent dans votre navigateur jusqu'à leur expiration, ou jusqu'à ce que vous effaciez les données de notre site dans les réglages du navigateur.",
    ],
    questions:
      "Pour toute question, écrivez à [privacy@balizero.com](mailto:privacy@balizero.com). Voir aussi notre [Politique de confidentialité](/fr/privacy).",
  },
};

export const cookiesPath = (locale: Locale) =>
  locale === "en" ? "/cookies" : `/${locale}/cookies`;
