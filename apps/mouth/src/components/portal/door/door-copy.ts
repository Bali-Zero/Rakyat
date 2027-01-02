import type { Language } from "@/lib/schemas/settings";

/**
 * Every word of the sign-in screens. Kept apart from PORTAL_COPY: the public
 * login bundle must not pull in the signed-in portal or its API routes.
 */
const en = {
  role: "Client portal",
  heroLine1: "Your Bali file,",
  heroLine2: "kept in order.",
  heroLede:
    "Visas, company, taxes and documents — one place, one team, and always a clear next step.",
  language: "Language",
  help: "Need help? Write to us",
  privacy: "Privacy",
  terms: "Terms",
  email: "Email",
  tryAgain: "Try again",
  usePin: "Use my PIN instead",
  agree: "By continuing you agree to our Terms of Service and Privacy Policy.",
  checking: { title: "One moment.", hint: "Checking your invitation…" },
  checkFailed: {
    title: "We couldn’t check your invitation.",
    hint: "Your link may still be fine. Check your connection and try again.",
  },
  badLink: {
    title: "Let’s get you in.",
    hint: "This invitation link isn’t valid. Enter the email your Bali Zero contact has on file.",
  },
  dead: {
    expired: "This invitation has expired.",
    already_used: "This invitation has already been used.",
    already_registered: "Your portal account is already set up.",
    refused: "This invitation link no longer works.",
    hint: "We can send a fresh sign-in link to the email your Bali Zero contact has on file.",
    renew: "Email me a new link",
  },
  welcome: {
    title: "Welcome.",
    titleName: "Welcome, {name}.",
    hint: "Your portal is ready. One press signs you in.",
    open: "Open my portal",
    failed: "We couldn’t open your portal. Please try again.",
    preferPin: "I prefer to set a PIN",
  },
  setPin: {
    title: "Set your PIN.",
    hint: "4 to 6 digits. You’ll sign in with it.",
    repeat: "Repeat PIN",
    save: "Save PIN and open my portal",
    skip: "Open without a PIN",
    invalid: "Choose a PIN of 4 to 6 digits.",
    mismatch: "The two PINs don’t match.",
    failed: "We couldn’t set your PIN. Please try again or write to us.",
    readyTitle: "Your PIN is set.",
  },
  signIn: {
    title: "Welcome back.",
    hintLink: "We’ll email you a link that signs you in. No password needed.",
    hintPin: "Sign in with your email and PIN.",
    submitLink: "Email me a sign-in link",
    sending: "Sending…",
    submitPin: "Sign in",
    signingIn: "Signing in…",
    useLink: "Email me a sign-in link instead",
    note: "New here? Your Bali Zero contact sends the invitation — there is nothing to register.",
    emailInvalid: "Enter your email address.",
    pinInvalid: "Enter your PIN (4 to 8 digits).",
    linkFailed: "We couldn’t send the link. Please try again.",
    tooMany: "Too many requests. Wait a minute, then try again.",
  },
  errors: {
    invalid_credentials: "Wrong email or PIN. Please try again.",
    portal_unavailable:
      "Portal access is not available for this account. Contact team@balizero.com.",
    rate_limited: "Too many attempts. Retry in {seconds} seconds.",
    invalid_2fa: "Invalid 2FA code.",
    network_error: "Connection lost. Check your network and retry.",
    email_not_found: "Email not found.",
    server_error: "Server error. Retry in a few minutes.",
    maintenance: "Maintenance in progress. Please return later.",
  },
  inbox: {
    title: "Check your inbox.",
    hintEmail:
      "If {email} opens a client portal, a sign-in link is on its way.",
    hintOnFile:
      "Look for our sign-in link in the email your Bali Zero contact has on file.",
    once: "It works once and expires in 15 minutes.",
    again: "Send it again",
    againIn: "Send it again in {seconds} s",
    asked: "Asked again. An earlier link that is still unused works too.",
    failed: "We couldn’t send it. Please try again.",
    anotherEmail: "Use another email",
    note: "Nothing yet? Look in spam. Partners and team members sign in with their PIN.",
  },
  magic: {
    title: "Signing you in…",
    hint: "One moment while we check your link.",
    deadTitle: "That link no longer works.",
    deadHint: "Sign-in links work once and last 15 minutes. Ask for a new one.",
  },
};

export type DoorCopy = typeof en;

const it: DoorCopy = {
  role: "Portale clienti",
  heroLine1: "Le tue pratiche a Bali,",
  heroLine2: "sempre in ordine.",
  heroLede:
    "Visti, società, tasse e documenti: un solo posto, una sola squadra e il prossimo passo sempre chiaro.",
  language: "Lingua",
  help: "Serve aiuto? Scrivici",
  privacy: "Privacy",
  terms: "Termini",
  email: "Email",
  tryAgain: "Riprova",
  usePin: "Usa il mio PIN",
  agree:
    "Continuando accetti i nostri Termini di servizio e l’Informativa sulla privacy.",
  checking: { title: "Un momento.", hint: "Controlliamo il tuo invito…" },
  checkFailed: {
    title: "Non siamo riusciti a controllare l’invito.",
    hint: "Il link potrebbe essere ancora valido. Controlla la connessione e riprova.",
  },
  badLink: {
    title: "Ti facciamo entrare.",
    hint: "Questo link di invito non è valido. Inserisci l’email che hai dato al tuo referente Bali Zero.",
  },
  dead: {
    expired: "Questo invito è scaduto.",
    already_used: "Questo invito è già stato usato.",
    already_registered: "Il tuo accesso al portale è già attivo.",
    refused: "Questo link di invito non funziona più.",
    hint: "Possiamo mandarti un nuovo link di accesso all’email che hai dato al tuo referente Bali Zero.",
    renew: "Mandami un nuovo link",
  },
  welcome: {
    title: "Ti diamo il benvenuto.",
    titleName: "Ti diamo il benvenuto, {name}.",
    hint: "Il tuo portale è pronto. Entri con un solo tocco.",
    open: "Apri il mio portale",
    failed: "Non siamo riusciti ad aprire il portale. Riprova.",
    preferPin: "Preferisco scegliere un PIN",
  },
  setPin: {
    title: "Scegli il tuo PIN.",
    hint: "Da 4 a 6 cifre. Lo userai per entrare.",
    repeat: "Ripeti il PIN",
    save: "Salva il PIN e apri il portale",
    skip: "Entra senza PIN",
    invalid: "Scegli un PIN da 4 a 6 cifre.",
    mismatch: "I due PIN non coincidono.",
    failed: "Non siamo riusciti a salvare il PIN. Riprova o scrivici.",
    readyTitle: "Il tuo PIN è pronto.",
  },
  signIn: {
    title: "Accedi al tuo portale.",
    hintLink: "Ti mandiamo per email un link per entrare. Nessuna password.",
    hintPin: "Accedi con la tua email e il PIN.",
    submitLink: "Mandami il link di accesso",
    sending: "Invio in corso…",
    submitPin: "Accedi",
    signingIn: "Accesso in corso…",
    useLink: "Mandami invece un link per email",
    note: "È la prima volta? L’invito te lo manda il tuo referente Bali Zero: non devi registrarti.",
    emailInvalid: "Inserisci il tuo indirizzo email.",
    pinInvalid: "Inserisci il tuo PIN (da 4 a 8 cifre).",
    linkFailed: "Non siamo riusciti a mandare il link. Riprova.",
    tooMany: "Troppe richieste. Aspetta un minuto e riprova.",
  },
  errors: {
    invalid_credentials: "Email o PIN non corretti. Riprova.",
    portal_unavailable:
      "L’accesso al portale non è disponibile per questo account. Contatta team@balizero.com.",
    rate_limited: "Troppi tentativi. Riprova tra {seconds} secondi.",
    invalid_2fa: "Codice 2FA non valido.",
    network_error: "Connessione persa. Controlla la rete e riprova.",
    email_not_found: "Email non trovata.",
    server_error: "Errore del server. Riprova tra qualche minuto.",
    maintenance: "Manutenzione in corso. Torna più tardi.",
  },
  inbox: {
    title: "Controlla la posta.",
    hintEmail:
      "Se {email} è collegata a un portale clienti, il link di accesso è in arrivo.",
    hintOnFile:
      "Cerca il nostro link di accesso nella casella email che hai indicato al tuo referente Bali Zero.",
    once: "Funziona una volta sola e scade dopo 15 minuti.",
    again: "Invia di nuovo",
    againIn: "Invia di nuovo tra {seconds} s",
    asked:
      "Richiesta inviata di nuovo. Anche un link precedente non ancora usato funziona.",
    failed: "Non siamo riusciti a mandarlo. Riprova.",
    anotherEmail: "Usa un’altra email",
    note: "Non è arrivato nulla? Guarda nello spam. Partner e collaboratori accedono con il PIN.",
  },
  magic: {
    title: "Ti facciamo entrare…",
    hint: "Un momento, controlliamo il tuo link.",
    deadTitle: "Questo link non funziona più.",
    deadHint:
      "Il link di accesso funziona una volta sola e dura 15 minuti. Chiedine uno nuovo.",
  },
};

const fr: DoorCopy = {
  role: "Portail client",
  heroLine1: "Votre dossier à Bali,",
  heroLine2: "toujours en ordre.",
  heroLede:
    "Visas, société, impôts et documents : un seul endroit, une seule équipe et toujours une prochaine étape claire.",
  language: "Langue",
  help: "Besoin d’aide ? Écrivez-nous",
  privacy: "Confidentialité",
  terms: "Conditions",
  email: "E-mail",
  tryAgain: "Réessayer",
  usePin: "Utiliser mon PIN",
  agree:
    "En continuant, vous acceptez nos Conditions d’utilisation et notre Politique de confidentialité.",
  checking: { title: "Un instant.", hint: "Vérification de votre invitation…" },
  checkFailed: {
    title: "Impossible de vérifier votre invitation.",
    hint: "Votre lien est peut-être toujours valable. Vérifiez votre connexion et réessayez.",
  },
  badLink: {
    title: "Accédons à votre portail.",
    hint: "Ce lien d’invitation n’est pas valide. Saisissez l’adresse e-mail que vous avez donnée à votre contact Bali Zero.",
  },
  dead: {
    expired: "Cette invitation a expiré.",
    already_used: "Cette invitation a déjà été utilisée.",
    already_registered: "Votre accès au portail est déjà actif.",
    refused: "Ce lien d’invitation ne fonctionne plus.",
    hint: "Nous pouvons envoyer un nouveau lien de connexion à l’adresse e-mail que vous avez donnée à votre contact Bali Zero.",
    renew: "Recevoir un nouveau lien",
  },
  welcome: {
    title: "Bienvenue.",
    titleName: "Bienvenue, {name}.",
    hint: "Votre portail est prêt. Un seul clic suffit pour entrer.",
    open: "Ouvrir mon portail",
    failed: "Impossible d’ouvrir votre portail. Veuillez réessayer.",
    preferPin: "Je préfère choisir un PIN",
  },
  setPin: {
    title: "Choisissez votre PIN.",
    hint: "De 4 à 6 chiffres. Il vous servira à vous connecter.",
    repeat: "Répétez le PIN",
    save: "Enregistrer le PIN et ouvrir mon portail",
    skip: "Entrer sans PIN",
    invalid: "Choisissez un PIN de 4 à 6 chiffres.",
    mismatch: "Les deux codes PIN ne correspondent pas.",
    failed: "Impossible d’enregistrer votre PIN. Réessayez ou écrivez-nous.",
    readyTitle: "Votre PIN est enregistré.",
  },
  signIn: {
    title: "Accédez à votre portail.",
    hintLink:
      "Nous vous envoyons par e-mail un lien de connexion. Aucun mot de passe requis.",
    hintPin: "Connectez-vous avec votre e-mail et votre PIN.",
    submitLink: "Recevoir un lien de connexion",
    sending: "Envoi en cours…",
    submitPin: "Se connecter",
    signingIn: "Connexion en cours…",
    useLink: "Recevoir plutôt un lien par e-mail",
    note: "Première visite ? Votre contact Bali Zero vous envoie l’invitation : aucune inscription n’est nécessaire.",
    emailInvalid: "Saisissez votre adresse e-mail.",
    pinInvalid: "Saisissez votre PIN (de 4 à 8 chiffres).",
    linkFailed: "Impossible d’envoyer le lien. Veuillez réessayer.",
    tooMany: "Trop de demandes. Patientez une minute, puis réessayez.",
  },
  errors: {
    invalid_credentials: "E-mail ou PIN incorrect. Veuillez réessayer.",
    portal_unavailable:
      "L’accès au portail n’est pas disponible pour ce compte. Contactez team@balizero.com.",
    rate_limited: "Trop de tentatives. Réessayez dans {seconds} secondes.",
    invalid_2fa: "Code 2FA invalide.",
    network_error: "Connexion perdue. Vérifiez votre réseau et réessayez.",
    email_not_found: "E-mail introuvable.",
    server_error: "Erreur du serveur. Réessayez dans quelques minutes.",
    maintenance: "Maintenance en cours. Revenez plus tard.",
  },
  inbox: {
    title: "Consultez votre messagerie.",
    hintEmail:
      "Si {email} est associé à un portail client, un lien de connexion est en route.",
    hintOnFile:
      "Cherchez notre lien de connexion dans la messagerie dont vous avez donné l’adresse à votre contact Bali Zero.",
    once: "Il fonctionne une seule fois et expire après 15 minutes.",
    again: "Renvoyer le lien",
    againIn: "Renvoyer dans {seconds} s",
    asked:
      "Nouvelle demande envoyée. Un lien précédent non utilisé fonctionne aussi.",
    failed: "Impossible de l’envoyer. Veuillez réessayer.",
    anotherEmail: "Utiliser un autre e-mail",
    note: "Rien reçu ? Regardez dans les spams. Les partenaires et l’équipe se connectent avec leur PIN.",
  },
  magic: {
    title: "Connexion en cours…",
    hint: "Un instant, nous vérifions votre lien.",
    deadTitle: "Ce lien ne fonctionne plus.",
    deadHint:
      "Un lien de connexion fonctionne une seule fois et dure 15 minutes. Demandez-en un nouveau.",
  },
};

const ru: DoorCopy = {
  role: "Портал клиента",
  heroLine1: "Ваши дела на Бали",
  heroLine2: "всегда в порядке.",
  heroLede:
    "Визы, компания, налоги и документы — в одном месте, с одной командой и всегда понятным следующим шагом.",
  language: "Язык",
  help: "Нужна помощь? Напишите нам",
  privacy: "Конфиденциальность",
  terms: "Условия",
  email: "Эл. почта",
  tryAgain: "Попробовать снова",
  usePin: "Войти по PIN-коду",
  agree:
    "Продолжая, вы принимаете наши Условия использования и Политику конфиденциальности.",
  checking: { title: "Одну минуту.", hint: "Проверяем ваше приглашение…" },
  checkFailed: {
    title: "Не удалось проверить приглашение.",
    hint: "Возможно, ссылка ещё действует. Проверьте соединение и попробуйте снова.",
  },
  badLink: {
    title: "Поможем вам войти.",
    hint: "Эта ссылка-приглашение недействительна. Укажите адрес почты, который вы дали вашему контакту в Bali Zero.",
  },
  dead: {
    expired: "Срок действия приглашения истёк.",
    already_used: "Это приглашение уже использовано.",
    already_registered: "Ваш доступ к порталу уже настроен.",
    refused: "Эта ссылка-приглашение больше не работает.",
    hint: "Мы можем отправить новую ссылку для входа на адрес, который вы дали вашему контакту в Bali Zero.",
    renew: "Прислать новую ссылку",
  },
  welcome: {
    title: "Добро пожаловать.",
    titleName: "Добро пожаловать, {name}.",
    hint: "Ваш портал готов. Вход — одним нажатием.",
    open: "Открыть мой портал",
    failed: "Не удалось открыть портал. Попробуйте ещё раз.",
    preferPin: "Хочу задать PIN-код",
  },
  setPin: {
    title: "Задайте PIN-код.",
    hint: "От 4 до 6 цифр. Он понадобится для входа.",
    repeat: "Повторите PIN-код",
    save: "Сохранить PIN-код и открыть портал",
    skip: "Войти без PIN-кода",
    invalid: "Выберите PIN-код из 4–6 цифр.",
    mismatch: "PIN-коды не совпадают.",
    failed:
      "Не удалось сохранить PIN-код. Попробуйте ещё раз или напишите нам.",
    readyTitle: "PIN-код сохранён.",
  },
  signIn: {
    title: "С возвращением.",
    hintLink: "Мы пришлём на почту ссылку для входа. Пароль не нужен.",
    hintPin: "Войдите по адресу почты и PIN-коду.",
    submitLink: "Прислать ссылку для входа",
    sending: "Отправляем…",
    submitPin: "Войти",
    signingIn: "Входим…",
    useLink: "Прислать ссылку на почту",
    note: "Вы здесь впервые? Приглашение пришлёт ваш контакт в Bali Zero — регистрироваться не нужно.",
    emailInvalid: "Введите адрес электронной почты.",
    pinInvalid: "Введите PIN-код (от 4 до 8 цифр).",
    linkFailed: "Не удалось отправить ссылку. Попробуйте ещё раз.",
    tooMany: "Слишком много запросов. Подождите минуту и попробуйте снова.",
  },
  errors: {
    invalid_credentials:
      "Неверный адрес почты или PIN-код. Попробуйте ещё раз.",
    portal_unavailable:
      "Портал недоступен для этого аккаунта. Напишите на team@balizero.com.",
    rate_limited: "Слишком много попыток. Повторите через {seconds} с.",
    invalid_2fa: "Неверный код 2FA.",
    network_error: "Соединение потеряно. Проверьте сеть и попробуйте снова.",
    email_not_found: "Адрес почты не найден.",
    server_error: "Ошибка сервера. Повторите попытку через несколько минут.",
    maintenance: "Идут технические работы. Зайдите позже.",
  },
  inbox: {
    title: "Проверьте почту.",
    hintEmail:
      "Если {email} привязан к порталу клиента, ссылка для входа уже в пути.",
    hintOnFile:
      "Найдите нашу ссылку для входа в почте, адрес которой вы дали вашему контакту в Bali Zero.",
    once: "Она работает один раз и действует 15 минут.",
    again: "Отправить ещё раз",
    againIn: "Отправить ещё раз через {seconds} с",
    asked:
      "Запрос отправлен ещё раз. Прежняя неиспользованная ссылка тоже работает.",
    failed: "Не удалось отправить. Попробуйте ещё раз.",
    anotherEmail: "Указать другой адрес",
    note: "Ничего не пришло? Проверьте папку «Спам». Партнёры и сотрудники входят по PIN-коду.",
  },
  magic: {
    title: "Выполняем вход…",
    hint: "Одну минуту, проверяем вашу ссылку.",
    deadTitle: "Эта ссылка больше не работает.",
    deadHint:
      "Ссылка для входа работает один раз и действует 15 минут. Запросите новую.",
  },
};

const id: DoorCopy = {
  role: "Portal klien",
  heroLine1: "Urusan Anda di Bali,",
  heroLine2: "selalu tertata rapi.",
  heroLede:
    "Visa, perusahaan, pajak, dan dokumen — satu tempat, satu tim, dan langkah berikutnya selalu jelas.",
  language: "Bahasa",
  help: "Butuh bantuan? Hubungi kami",
  privacy: "Privasi",
  terms: "Ketentuan",
  email: "Email",
  tryAgain: "Coba lagi",
  usePin: "Gunakan PIN saya",
  agree:
    "Dengan melanjutkan, Anda menyetujui Ketentuan Layanan dan Kebijakan Privasi kami.",
  checking: { title: "Mohon tunggu.", hint: "Memeriksa undangan Anda…" },
  checkFailed: {
    title: "Undangan belum bisa diperiksa.",
    hint: "Tautan Anda mungkin masih berlaku. Periksa koneksi, lalu coba lagi.",
  },
  badLink: {
    title: "Kami bantu Anda masuk.",
    hint: "Tautan undangan ini tidak valid. Masukkan email yang Anda berikan kepada kontak Bali Zero Anda.",
  },
  dead: {
    expired: "Undangan ini sudah kedaluwarsa.",
    already_used: "Undangan ini sudah digunakan.",
    already_registered: "Akses portal Anda sudah aktif.",
    refused: "Tautan undangan ini tidak berlaku lagi.",
    hint: "Kami bisa mengirim tautan masuk baru ke email yang Anda berikan kepada kontak Bali Zero Anda.",
    renew: "Kirimi saya tautan baru",
  },
  welcome: {
    title: "Selamat datang.",
    titleName: "Selamat datang, {name}.",
    hint: "Portal Anda sudah siap. Cukup satu ketukan untuk masuk.",
    open: "Buka portal saya",
    failed: "Portal belum bisa dibuka. Silakan coba lagi.",
    preferPin: "Saya ingin membuat PIN",
  },
  setPin: {
    title: "Buat PIN Anda.",
    hint: "4 sampai 6 angka. PIN ini dipakai untuk masuk.",
    repeat: "Ulangi PIN",
    save: "Simpan PIN dan buka portal saya",
    skip: "Masuk tanpa PIN",
    invalid: "Pilih PIN 4 sampai 6 angka.",
    mismatch: "Kedua PIN tidak sama.",
    failed: "PIN belum bisa disimpan. Coba lagi atau hubungi kami.",
    readyTitle: "PIN Anda sudah tersimpan.",
  },
  signIn: {
    title: "Selamat datang kembali.",
    hintLink: "Kami kirim tautan masuk ke email Anda. Tanpa kata sandi.",
    hintPin: "Masuk dengan email dan PIN Anda.",
    submitLink: "Kirimi saya tautan masuk",
    sending: "Mengirim…",
    submitPin: "Masuk",
    signingIn: "Sedang masuk…",
    useLink: "Kirimi saya tautan lewat email",
    note: "Baru pertama kali? Undangan dikirim oleh kontak Bali Zero Anda — tidak perlu mendaftar.",
    emailInvalid: "Masukkan alamat email Anda.",
    pinInvalid: "Masukkan PIN Anda (4 sampai 8 angka).",
    linkFailed: "Tautan belum bisa dikirim. Silakan coba lagi.",
    tooMany: "Terlalu banyak permintaan. Tunggu satu menit, lalu coba lagi.",
  },
  errors: {
    invalid_credentials: "Email atau PIN salah. Silakan coba lagi.",
    portal_unavailable:
      "Akses portal tidak tersedia untuk akun ini. Hubungi team@balizero.com.",
    rate_limited: "Terlalu banyak percobaan. Coba lagi dalam {seconds} detik.",
    invalid_2fa: "Kode 2FA tidak valid.",
    network_error: "Koneksi terputus. Periksa jaringan dan coba lagi.",
    email_not_found: "Email tidak ditemukan.",
    server_error: "Kesalahan server. Coba lagi dalam beberapa menit.",
    maintenance: "Sedang dalam pemeliharaan. Silakan kembali nanti.",
  },
  inbox: {
    title: "Periksa email Anda.",
    hintEmail:
      "Jika {email} terhubung ke portal klien, tautan masuk sedang dikirim.",
    hintOnFile:
      "Cari tautan masuk dari kami di email yang Anda berikan kepada kontak Bali Zero Anda.",
    once: "Tautan berlaku satu kali dan kedaluwarsa dalam 15 menit.",
    again: "Kirim lagi",
    againIn: "Kirim lagi dalam {seconds} dtk",
    asked:
      "Permintaan dikirim lagi. Tautan sebelumnya yang belum dipakai juga masih berlaku.",
    failed: "Belum bisa dikirim. Silakan coba lagi.",
    anotherEmail: "Gunakan email lain",
    note: "Belum ada? Periksa folder spam. Mitra dan anggota tim masuk dengan PIN.",
  },
  magic: {
    title: "Sedang masuk…",
    hint: "Mohon tunggu, kami memeriksa tautan Anda.",
    deadTitle: "Tautan itu tidak berlaku lagi.",
    deadHint:
      "Tautan masuk berlaku satu kali selama 15 menit. Minta yang baru.",
  },
};

export const DOOR_COPY: Record<Language, DoorCopy> = { en, it, id, fr, ru };
