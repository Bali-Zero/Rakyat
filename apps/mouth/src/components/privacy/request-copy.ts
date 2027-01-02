import type { Locale } from "@/i18n/types";

/** The kinds the backend accepts (`services/privacy/requests.py::Kind`), in the order people see them. */
export const REQUEST_KINDS = [
  "access",
  "copy",
  "correct",
  "delete",
  "withdraw_consent",
  "restrict",
  "object",
  "other",
] as const;
export type RequestKind = (typeof REQUEST_KINDS)[number];

export interface RequestCopy {
  title: string;
  kindLabel: string;
  kinds: Record<RequestKind, string>;
  name: string;
  email: string;
  phone: string;
  contactHint: string;
  behalfLabel: string;
  behalf: Record<"self" | "child" | "represented", string>;
  details: string;
  detailsHint: string;
  send: string;
  sending: string;
  sentTitle: string;
  /** `{reference}` and `{due}` are replaced. */
  sentNumber: string;
  sentDeadline: string;
  sentNext: string;
  another: string;
  contactMissing: string;
  detailsMissing: string;
  /** The server refused what was typed: a name of one letter, a phone without its digits. */
  check: string;
  tooMany: string;
  /** The server refused it. */
  failed: string;
  /** No answer came back: it may have arrived. Saying "not sent" would be untrue. */
  unsure: string;
  /** What only the portal's privacy tab says. */
  portal: {
    intro: string;
    policy: string;
    readOnly: string;
    /** Here the login has already said who is asking: nobody checks it again. */
    sentNext: string;
    /** The list is on the same page, so it can settle the doubt. */
    unsure: string;
    mine: string;
    status: Record<"received" | "in_progress" | "done" | "refused", string>;
    /** `{due}` is replaced. */
    answerBy: string;
    loadFailed: string;
    tryAgain: string;
  };
}

export const REQUEST_COPY: Record<Locale, RequestCopy> = {
  en: {
    title: "Ask about your data",
    kindLabel: "What do you want to ask?",
    kinds: {
      access: "See which data you keep about me",
      copy: "Get a copy of my data",
      correct: "Correct a mistake or complete my data",
      delete: "Delete my data",
      withdraw_consent: "Take back a consent I gave",
      restrict: "Pause or limit a use of my data",
      object: "Object to a decision made only by a computer",
      other: "Something else about my data",
    },
    name: "Your full name",
    email: "E-mail",
    phone: "Phone or WhatsApp",
    contactHint:
      "One of the two is enough. Use the one we already have, if you are our client.",
    behalfLabel: "Who is the data about?",
    behalf: {
      self: "Me",
      child: "My child, or a minor I am the guardian of",
      represented: "A person I represent",
    },
    details: "Your request",
    detailsHint:
      "Say it in your own words. If the data is about somebody else, write their name too. Please do not write passwords or card numbers. Up to 4,000 characters.",
    send: "Send the request",
    sending: "Sending…",
    sentTitle: "We have received your request",
    sentNumber: "Your request number is {reference}. Please keep it.",
    sentDeadline: "We answer within 3 x 24 hours: by {due}, Bali time.",
    sentNext:
      "A member of our team follows it. Before they send or change anything they check that it is really you, so nobody else can get or change your data.",
    another: "Send another request",
    contactMissing: "Leave an e-mail or a phone number, so we can answer you.",
    detailsMissing: "Write your request in a few words.",
    check: "Check your name, e-mail and phone: one of them is incomplete.",
    tooMany: "Too many requests at once. Please wait a minute and send again.",
    failed: "The request was not sent. Please try again, or write to us at",
    unsure:
      "We cannot tell if your request arrived. Please send it again (twice does no harm), or write to us at",
    portal: {
      intro:
        "You can see, copy, correct or delete the personal data we keep about you. A member of our team answers within 3 x 24 hours.",
      policy: "What we keep, why and for how long",
      readOnly:
        "You are looking at the portal as this client. Only the client can send a request from here.",
      sentNext:
        "A member of our team follows it. Your login already tells us who is asking.",
      unsure:
        "We cannot tell if your request arrived. If you do not find it further down this page, please send it again, or write to us at",
      mine: "Your requests",
      status: {
        received: "Received",
        in_progress: "In progress",
        done: "Answered",
        refused: "Refused, with the reason in our answer",
      },
      answerBy: "we answer by {due}, Bali time",
      loadFailed: "Your earlier requests could not be loaded.",
      tryAgain: "Try again",
    },
  },
  id: {
    title: "Ajukan permintaan tentang data Anda",
    kindLabel: "Apa yang ingin Anda minta?",
    kinds: {
      access: "Mengetahui data apa saja yang Anda simpan tentang saya",
      copy: "Mendapatkan salinan data saya",
      correct: "Memperbaiki kesalahan atau melengkapi data saya",
      delete: "Menghapus data saya",
      withdraw_consent: "Menarik persetujuan yang pernah saya berikan",
      restrict: "Menunda atau membatasi penggunaan data saya",
      object:
        "Mengajukan keberatan atas keputusan yang dibuat hanya oleh komputer",
      other: "Hal lain tentang data saya",
    },
    name: "Nama lengkap Anda",
    email: "Email",
    phone: "Telepon atau WhatsApp",
    contactHint:
      "Cukup salah satu. Jika Anda klien kami, gunakan yang sudah ada pada kami.",
    behalfLabel: "Data siapa yang dimaksud?",
    behalf: {
      self: "Saya sendiri",
      child: "Anak saya, atau anak di bawah perwalian saya",
      represented: "Orang yang saya wakili",
    },
    details: "Permintaan Anda",
    detailsHint:
      "Tulis dengan kata-kata Anda sendiri. Jika datanya tentang orang lain, tulis juga namanya. Mohon jangan menulis kata sandi atau nomor kartu. Paling banyak 4.000 karakter.",
    send: "Kirim permintaan",
    sending: "Mengirim…",
    sentTitle: "Permintaan Anda sudah kami terima",
    sentNumber: "Nomor permintaan Anda {reference}. Mohon disimpan.",
    sentDeadline:
      "Kami menjawab dalam 3 x 24 jam: paling lambat {due}, waktu Bali.",
    sentNext:
      "Seorang anggota tim kami menanganinya. Sebelum mengirim atau mengubah apa pun, ia memastikan bahwa ini benar-benar Anda, supaya orang lain tidak bisa mengambil atau mengubah data Anda.",
    another: "Kirim permintaan lain",
    contactMissing:
      "Tulis email atau nomor telepon, supaya kami bisa menjawab Anda.",
    detailsMissing: "Tulis permintaan Anda dalam beberapa kata.",
    check:
      "Periksa nama, email, dan telepon Anda: salah satunya belum lengkap.",
    tooMany:
      "Terlalu banyak permintaan sekaligus. Mohon tunggu satu menit, lalu kirim lagi.",
    failed:
      "Permintaan tidak terkirim. Mohon coba lagi, atau tulis kepada kami di",
    unsure:
      "Kami belum tahu apakah permintaan Anda sudah masuk. Silakan kirim lagi (terkirim dua kali tidak masalah), atau tulis kepada kami di",
    portal: {
      intro:
        "Anda dapat melihat, menyalin, memperbaiki, atau menghapus data pribadi Anda yang kami simpan. Seorang anggota tim kami menjawab dalam 3 x 24 jam.",
      policy: "Data apa yang kami simpan, mengapa dan berapa lama",
      readOnly:
        "Anda melihat portal sebagai klien ini. Hanya klien yang dapat mengirim permintaan dari sini.",
      sentNext:
        "Seorang anggota tim kami menanganinya. Login Anda sudah memberi tahu kami siapa yang meminta.",
      unsure:
        "Kami tidak tahu apakah permintaan Anda sudah sampai. Jika tidak Anda temukan di bagian bawah halaman ini, silakan kirim lagi, atau tulis kepada kami di",
      mine: "Permintaan Anda",
      status: {
        received: "Diterima",
        in_progress: "Sedang diproses",
        done: "Sudah dijawab",
        refused: "Ditolak, dengan alasan dalam jawaban kami",
      },
      answerBy: "kami menjawab paling lambat {due}, waktu Bali",
      loadFailed: "Permintaan Anda sebelumnya tidak dapat dimuat.",
      tryAgain: "Coba lagi",
    },
  },
  it: {
    title: "Fai una richiesta sui tuoi dati",
    kindLabel: "Che cosa vuoi chiedere?",
    kinds: {
      access: "Sapere quali dati conservate su di me",
      copy: "Avere una copia dei miei dati",
      correct: "Correggere un errore o completare i miei dati",
      delete: "Cancellare i miei dati",
      withdraw_consent: "Ritirare un consenso che ho dato",
      restrict: "Sospendere o limitare un uso dei miei dati",
      object: "Oppormi a una decisione presa solo da un computer",
      other: "Altro sui miei dati",
    },
    name: "Il tuo nome e cognome",
    email: "Email",
    phone: "Telefono o WhatsApp",
    contactHint:
      "Ne basta uno. Se sei nostro cliente, usa quello che abbiamo già.",
    behalfLabel: "Di chi sono i dati?",
    behalf: {
      self: "Miei",
      child: "Di mio figlio, o di un minore di cui sono tutore",
      represented: "Di una persona che rappresento",
    },
    details: "La tua richiesta",
    detailsHint:
      "Scrivila con parole tue. Se i dati sono di un'altra persona, scrivi anche il suo nome. Non scrivere password o numeri di carta. Al massimo 4.000 caratteri.",
    send: "Invia la richiesta",
    sending: "Invio in corso…",
    sentTitle: "Abbiamo ricevuto la tua richiesta",
    sentNumber: "Il numero della richiesta è {reference}. Conservalo.",
    sentDeadline: "Ti rispondiamo in 3 x 24 ore. Scadenza: {due}, ora di Bali.",
    sentNext:
      "La segue una persona del nostro team. Prima di mandare o cambiare qualcosa controlla che a chiederlo sia davvero tu, così nessun altro può avere o cambiare i tuoi dati.",
    another: "Invia un'altra richiesta",
    contactMissing:
      "Lascia un'email o un numero di telefono, così possiamo risponderti.",
    detailsMissing: "Scrivi la tua richiesta in poche parole.",
    check: "Controlla nome, email e telefono: uno dei tre è incompleto.",
    tooMany: "Troppe richieste insieme. Aspetta un minuto e invia di nuovo.",
    failed: "La richiesta non è partita. Riprova, oppure scrivici a",
    unsure:
      "Non sappiamo se la richiesta è arrivata. Mandala di nuovo (due volte non fa danno), oppure scrivici a",
    portal: {
      intro:
        "Puoi vedere, copiare, correggere o cancellare i dati personali che teniamo su di te. Una persona del nostro team risponde entro 3 x 24 ore.",
      policy: "Quali dati teniamo, perché e per quanto tempo",
      readOnly:
        "Stai guardando il portale come questo cliente. Solo il cliente può inviare una richiesta da qui.",
      sentNext:
        "La segue una persona del nostro team. Il tuo accesso ci dice già chi la chiede.",
      unsure:
        "Non sappiamo se la tua richiesta è arrivata. Se non la trovi più in basso in questa pagina, inviala di nuovo, oppure scrivici a",
      mine: "Le tue richieste",
      status: {
        received: "Ricevuta",
        in_progress: "In corso",
        done: "Risposta inviata",
        refused: "Rifiutata, con il motivo nella nostra risposta",
      },
      answerBy: "scadenza della risposta: {due}, ora di Bali",
      loadFailed: "Non è stato possibile caricare le tue richieste precedenti.",
      tryAgain: "Riprova",
    },
  },
  ru: {
    title: "Запрос о ваших данных",
    kindLabel: "О чём вы хотите попросить?",
    kinds: {
      access: "Узнать, какие данные обо мне вы храните",
      copy: "Получить копию моих данных",
      correct: "Исправить ошибку или дополнить мои данные",
      delete: "Удалить мои данные",
      withdraw_consent: "Отозвать данное мной согласие",
      restrict: "Приостановить или ограничить использование моих данных",
      object: "Возразить против решения, принятого только компьютером",
      other: "Другое о моих данных",
    },
    name: "Ваши имя и фамилия",
    email: "E-mail",
    phone: "Телефон или WhatsApp",
    contactHint:
      "Достаточно одного. Если вы наш клиент, укажите тот, который у нас уже есть.",
    behalfLabel: "Чьи это данные?",
    behalf: {
      self: "Мои",
      child: "Моего ребёнка или ребёнка, опекуном которого я являюсь",
      represented: "Человека, которого я представляю",
    },
    details: "Ваш запрос",
    detailsHint:
      "Напишите своими словами. Если данные касаются другого человека, укажите и его имя. Пожалуйста, не указывайте пароли и номера карт. Не более 4000 знаков.",
    send: "Отправить запрос",
    sending: "Отправляем…",
    sentTitle: "Мы получили ваш запрос",
    sentNumber: "Номер запроса: {reference}. Сохраните его.",
    sentDeadline:
      "Мы ответим в течение 3 x 24 часов. Крайний срок: {due} по времени Бали.",
    sentNext:
      "Запросом занимается сотрудник нашей команды. Прежде чем что-либо отправить или изменить, он проверит, что это действительно вы, чтобы никто другой не смог получить или изменить ваши данные.",
    another: "Отправить ещё один запрос",
    contactMissing:
      "Оставьте e-mail или номер телефона, чтобы мы могли ответить.",
    detailsMissing: "Напишите ваш запрос в нескольких словах.",
    check: "Проверьте имя, e-mail и телефон: что-то указано не полностью.",
    tooMany:
      "Слишком много запросов сразу. Подождите минуту и отправьте ещё раз.",
    failed: "Запрос не отправлен. Попробуйте ещё раз или напишите нам:",
    unsure:
      "Мы не знаем, дошёл ли ваш запрос. Отправьте его ещё раз (если придут два, это не страшно) или напишите нам:",
    portal: {
      intro:
        "Вы можете посмотреть, скопировать, исправить или удалить персональные данные, которые мы о вас храним. Сотрудник нашей команды ответит в течение 3 x 24 часов.",
      policy: "Какие данные мы храним, зачем и как долго",
      readOnly:
        "Вы смотрите портал от имени этого клиента. Отправить запрос отсюда может только сам клиент.",
      sentNext:
        "Запросом занимается сотрудник нашей команды. Ваш вход в кабинет уже говорит нам, кто обращается.",
      unsure:
        "Мы не знаем, дошёл ли ваш запрос. Если вы не найдёте его ниже на этой странице, отправьте его ещё раз или напишите нам на",
      mine: "Ваши запросы",
      status: {
        received: "Получен",
        in_progress: "В работе",
        done: "Ответ дан",
        refused: "Отклонён, причина указана в нашем ответе",
      },
      answerBy: "крайний срок ответа: {due} по времени Бали",
      loadFailed: "Не удалось загрузить ваши предыдущие запросы.",
      tryAgain: "Попробовать ещё раз",
    },
  },
  fr: {
    title: "Une demande sur vos données",
    kindLabel: "Que voulez-vous demander ?",
    kinds: {
      access: "Savoir quelles données vous gardez sur moi",
      copy: "Recevoir une copie de mes données",
      correct: "Corriger une erreur ou compléter mes données",
      delete: "Supprimer mes données",
      withdraw_consent: "Retirer un consentement que j'ai donné",
      restrict: "Suspendre ou limiter une utilisation de mes données",
      object: "M'opposer à une décision prise uniquement par un ordinateur",
      other: "Autre chose sur mes données",
    },
    name: "Votre nom complet",
    email: "E-mail",
    phone: "Téléphone ou WhatsApp",
    contactHint:
      "Un seul suffit. Si vous êtes notre client, indiquez celui que nous avons déjà.",
    behalfLabel: "Qui ces données concernent-elles ?",
    behalf: {
      self: "Moi",
      child: "Mon enfant, ou un mineur dont je suis le tuteur",
      represented: "Une personne que je représente",
    },
    details: "Votre demande",
    detailsHint:
      "Écrivez-la avec vos mots. Si les données concernent une autre personne, indiquez aussi son nom. N'indiquez ni mot de passe ni numéro de carte. 4\u00a0000 caractères au maximum.",
    send: "Envoyer la demande",
    sending: "Envoi en cours…",
    sentTitle: "Nous avons reçu votre demande",
    sentNumber: "Le numéro de votre demande est {reference}. Gardez-le.",
    sentDeadline:
      "Nous répondons sous 3 x 24 heures : au plus tard le {due}, heure de Bali.",
    sentNext:
      "Une personne de notre équipe la suit. Avant d'envoyer ou de modifier quoi que ce soit, elle vérifie que c'est bien vous, pour que personne d'autre ne puisse obtenir ou modifier vos données.",
    another: "Envoyer une autre demande",
    contactMissing:
      "Laissez un e-mail ou un numéro de téléphone, pour que nous puissions vous répondre.",
    detailsMissing: "Écrivez votre demande en quelques mots.",
    check:
      "Vérifiez votre nom, votre e-mail et votre téléphone : l'un d'eux est incomplet.",
    tooMany:
      "Trop de demandes à la fois. Attendez une minute et envoyez à nouveau.",
    failed: "La demande n'est pas partie. Réessayez, ou écrivez-nous à",
    unsure:
      "Nous ne savons pas si votre demande est arrivée. Envoyez-la de nouveau (en double, ce n'est pas un problème), ou écrivez-nous à",
    portal: {
      intro:
        "Vous pouvez voir, copier, corriger ou supprimer les données personnelles que nous gardons sur vous. Une personne de notre équipe répond sous 3 x 24 heures.",
      policy: "Ce que nous gardons, pourquoi et combien de temps",
      readOnly:
        "Vous regardez le portail en tant que ce client. Seul le client peut envoyer une demande depuis cette page.",
      sentNext:
        "Une personne de notre équipe la suit. Votre connexion nous dit déjà qui la fait.",
      unsure:
        "Nous ne savons pas si votre demande est arrivée. Si vous ne la trouvez pas plus bas sur cette page, envoyez-la à nouveau, ou écrivez-nous à",
      mine: "Vos demandes",
      status: {
        received: "Reçue",
        in_progress: "En cours",
        done: "Réponse envoyée",
        refused: "Refusée, avec le motif dans notre réponse",
      },
      answerBy: "nous répondons au plus tard le {due}, heure de Bali",
      loadFailed: "Vos demandes précédentes n'ont pas pu être chargées.",
      tryAgain: "Réessayer",
    },
  },
};
