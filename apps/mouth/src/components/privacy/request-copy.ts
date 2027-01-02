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
  tooMany: string;
  failed: string;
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
    name: "Full name",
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
      "Say it in your own words. Please do not write passwords or card numbers.",
    send: "Send the request",
    sending: "Sending…",
    sentTitle: "We have received your request",
    sentNumber: "Your request number is {reference}. Please keep it.",
    sentDeadline:
      "The law gives us 3 x 24 hours to answer: until {due}, Bali time.",
    sentNext:
      "A person of our team follows it. They may first ask you to show that it is really you, so nobody else can get or change your data.",
    another: "Send another request",
    contactMissing: "Leave an e-mail or a phone number, so we can answer you.",
    tooMany: "Too many requests at once. Please wait a minute and send again.",
    failed: "The request was not sent. Please try again, or write to us at",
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
    name: "Nama lengkap",
    email: "E-mail",
    phone: "Telepon atau WhatsApp",
    contactHint:
      "Cukup salah satu. Jika Anda klien kami, gunakan yang sudah ada pada kami.",
    behalfLabel: "Data ini tentang siapa?",
    behalf: {
      self: "Saya sendiri",
      child: "Anak saya, atau anak di bawah perwalian saya",
      represented: "Orang yang saya wakili",
    },
    details: "Permintaan Anda",
    detailsHint:
      "Tulis dengan kata-kata Anda sendiri. Mohon jangan menulis kata sandi atau nomor kartu.",
    send: "Kirim permintaan",
    sending: "Mengirim…",
    sentTitle: "Permintaan Anda sudah kami terima",
    sentNumber: "Nomor permintaan Anda {reference}. Mohon disimpan.",
    sentDeadline:
      "Menurut hukum, kami punya waktu 3 x 24 jam untuk menjawab: sampai {due}, waktu Bali.",
    sentNext:
      "Seorang anggota tim kami menanganinya. Kami mungkin lebih dulu meminta bukti bahwa ini benar-benar Anda, supaya orang lain tidak bisa mengambil atau mengubah data Anda.",
    another: "Kirim permintaan lain",
    contactMissing:
      "Tulis e-mail atau nomor telepon, supaya kami bisa menjawab Anda.",
    tooMany:
      "Terlalu banyak permintaan sekaligus. Mohon tunggu satu menit, lalu kirim lagi.",
    failed:
      "Permintaan tidak terkirim. Mohon coba lagi, atau tulis kepada kami di",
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
    name: "Nome e cognome",
    email: "E-mail",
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
      "Scrivila con parole tue. Non scrivere password o numeri di carta.",
    send: "Invia la richiesta",
    sending: "Invio in corso…",
    sentTitle: "Abbiamo ricevuto la tua richiesta",
    sentNumber: "Il numero della richiesta è {reference}. Conservalo.",
    sentDeadline:
      "La legge ci dà 3 x 24 ore per rispondere: fino al {due}, ora di Bali.",
    sentNext:
      "La segue una persona del nostro team. Prima potrebbe chiederti di dimostrare che sei davvero tu, così nessun altro può avere o cambiare i tuoi dati.",
    another: "Invia un'altra richiesta",
    contactMissing:
      "Lascia un'e-mail o un numero di telefono, così possiamo risponderti.",
    tooMany: "Troppe richieste insieme. Aspetta un minuto e invia di nuovo.",
    failed: "La richiesta non è partita. Riprova, oppure scrivici a",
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
    name: "Имя и фамилия",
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
      "Напишите своими словами. Пожалуйста, не указывайте пароли и номера карт.",
    send: "Отправить запрос",
    sending: "Отправляем…",
    sentTitle: "Мы получили ваш запрос",
    sentNumber: "Номер запроса: {reference}. Сохраните его.",
    sentDeadline:
      "По закону у нас есть 3 x 24 часа на ответ: до {due} по времени Бали.",
    sentNext:
      "Запросом занимается сотрудник нашей команды. Сначала он может попросить вас подтвердить, что это действительно вы, чтобы никто другой не смог получить или изменить ваши данные.",
    another: "Отправить ещё один запрос",
    contactMissing:
      "Оставьте e-mail или номер телефона, чтобы мы могли ответить.",
    tooMany:
      "Слишком много запросов сразу. Подождите минуту и отправьте ещё раз.",
    failed: "Запрос не отправлен. Попробуйте ещё раз или напишите нам:",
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
    name: "Nom complet",
    email: "E-mail",
    phone: "Téléphone ou WhatsApp",
    contactHint:
      "Un seul suffit. Si vous êtes notre client, indiquez celui que nous avons déjà.",
    behalfLabel: "De qui sont ces données ?",
    behalf: {
      self: "De moi",
      child: "De mon enfant, ou d'un mineur dont je suis le tuteur",
      represented: "D'une personne que je représente",
    },
    details: "Votre demande",
    detailsHint:
      "Écrivez-la avec vos mots. N'indiquez ni mot de passe ni numéro de carte.",
    send: "Envoyer la demande",
    sending: "Envoi en cours…",
    sentTitle: "Nous avons reçu votre demande",
    sentNumber: "Le numéro de votre demande est {reference}. Gardez-le.",
    sentDeadline:
      "La loi nous donne 3 x 24 heures pour répondre : jusqu'au {due}, heure de Bali.",
    sentNext:
      "Une personne de notre équipe la suit. Elle peut d'abord vous demander de prouver que c'est bien vous, pour que personne d'autre ne puisse obtenir ou modifier vos données.",
    another: "Envoyer une autre demande",
    contactMissing:
      "Laissez un e-mail ou un numéro de téléphone, pour que nous puissions vous répondre.",
    tooMany:
      "Trop de demandes à la fois. Attendez une minute et envoyez à nouveau.",
    failed: "La demande n'est pas partie. Réessayez, ou écrivez-nous à",
  },
};
