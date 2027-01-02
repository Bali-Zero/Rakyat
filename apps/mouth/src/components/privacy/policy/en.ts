import type { Policy } from "./types";

// Every sentence here is checked against the code or the production settings. Before you add one,
// find the code that makes it true; a new promise to clients is the owner's decision.
export const en: Policy = {
  title: "Privacy Policy",
  description:
    "Which personal data Bali Zero keeps, why, where it goes and for how long, and how to ask about yours, under Indonesian law (UU PDP No. 27/2022 and PP No. 33/2026).",
  eyebrow: "Legal",
  updated: "Last updated: January 2027",
  lead: "This page says which personal data we keep, why we need it, where it goes and for how long. It also says how you can see, correct or delete yours. It is for clients, for whoever writes to us and for visitors of our website.",
  sections: [
    {
      title: "1. Who We Are",
      blocks: [
        {
          p: "Bali Zero (“we”, “us”, “our”) helps foreign nationals and companies in Indonesia with immigration, company registration, tax and property. Our AI assistant Zantara answers on WhatsApp, on our website and on other channels.",
        },
        {
          p: "Under the Indonesian Personal Data Protection Law (UU PDP No. 27/2022), we act as the **Personal Data Controller** for the data described here. The Personal Data Controller is PT Bayu Bali Nol, trading as Bali Zero, Bali, Indonesia.",
        },
      ],
    },
    {
      title: "2. Data We Collect",
      blocks: [
        { h: "When you write to us" },
        {
          p: "Your name, phone number or email address, the messages you send, the files you attach and the requests you make about your own data. Our AI assistant makes notes from the conversation, such as your work or where you live, to remember who it is talking to.",
        },
        { h: "When you become a client" },
        {
          list: [
            "Nationality, date of birth, gender and address",
            "Passport number, passport scan and photograph",
            "KTP (Indonesian ID card) and NPWP (tax number)",
            "Visas and permits, and their expiry dates",
            "Company documents and the people named in them",
            "Financial information a procedure asks for, such as salary or investment",
            "Family members who are part of your application",
            "Invoices, payments and proofs of payment",
          ],
        },
        {
          p: "Indonesian offices ask for these data in visa, company, tax and property procedures. Invoices and payments we need for our accounts.",
        },
        { h: "When you use our website" },
        {
          list: [
            "The answers you give to our tools, such as the visa quiz. They can be about your nationality, dates, work, family, money, earlier visas or a piece of land",
            "Usage data (pages visited, device and browser type, traffic source), through Google Analytics with anonymized IP. On balizero.com its cookies are on by default; on our client portal they stay off (see our [Cookie Policy](/cookies))",
            "Our own record of your visit: the pages, where you came from, and a code made from your IP address",
            "Your email address, if you ask us for a reminder or for our newsletter. For the newsletter also your name, if you give it, the topics you choose, how often you want it and in which language",
            "Technical records of requests to our systems, with your IP address",
          ],
        },
        {
          p: "We use these to give you an answer, to see which pages are useful and to keep our systems safe.",
        },
        { h: "When you use our client portal" },
        {
          p: "Your sign-in details (of a password or PIN we keep only a code, not the password itself), your language, how you want to be notified and when you read our messages.",
        },
        { h: "When you apply to work with us" },
        {
          p: "Your name, your application and your answers to our tests. For some tests also how you took them: the time, attempts to paste text and whether you left the page.",
        },
        { h: "When you are our partner" },
        {
          p: "Who you are, your contacts, company, tax and bank details, the clients you send us and what we pay you.",
        },
        { h: "Where the data comes from" },
        {
          p: "From you, or from somebody who writes for you, such as a family member, your company or a partner. Documents we obtain for you, such as a visa, come from the office that issues them. We also collect news and legal texts that are public and may name people.",
        },
        { h: "Children" },
        {
          p: "Our services are intended for adults. Where we process personal data of a child (under 18) — for example for a dependent or family visa — we do so only with the consent of the child's parent or legal guardian.",
        },
      ],
    },
    {
      title: "3. Why We Use It, and on What Legal Basis",
      blocks: [
        {
          list: [
            "**Contract, and what you ask us before one (UU PDP Art. 20(2)(b)):** to prepare and follow your visa, company, tax or property procedure, to write to you about it and to be paid for it, and to give you the result of Visa Oracle, our visa tool, when you ask for it; to run our client portal; to look at your application to work with us; to follow our agreement when you are our partner",
            "**Explicit consent (UU PDP Art. 20(2)(a)):** where the law asks for it, such as for data of children and personal financial information, and for the reminders and the newsletter you ask for",
            "**Legal obligation (UU PDP Art. 20(2)(c)):** to keep tax records as Indonesian tax law requires",
            "**Legitimate interest (UU PDP Art. 20(2)(f)):** to answer you before you are a client, to check the answers of our AI, to see how our website is used, to see how a job test was taken, to collect public news and legal texts, to keep our systems safe and to improve our service",
          ],
        },
        {
          p: "We use AI to answer messages, to read documents and to find information. We also use other AI providers for internal work.",
        },
      ],
    },
    {
      title: "4. Where Your Data Goes",
      blocks: [
        {
          p: "We give your data to the Indonesian offices your procedure needs, such as immigration, the tax office and the company registration system, and to the notary, bank or accountant involved. If you check a piece of land with our tool, we send its position to the public maps of the Badung government and of the land ministry (ATR/BPN).",
        },
        {
          p: "Our main database is in Singapore (Fly.io) and our search index in the United States (Qdrant Cloud). On our own computers we also keep messages, documents and the text read from them, a copy of our client list and recent safety copies. The companies below run services for us and may receive part of your data:",
        },
        {
          table: {
            head: ["Company", "What it does for us", "Where"],
            rows: [
              ["Fly.io", "Runs our systems and main database", "Singapore"],
              [
                "Tigris",
                "Client photos, some documents and our safety copies",
                "Worldwide",
              ],
              ["Qdrant Cloud", "Search index", "United States"],
              [
                "Upstash",
                "Temporary copies that keep the service fast",
                "Outside Indonesia",
              ],
              [
                "Google",
                "Documents (Drive), website statistics, maps, AI tools our team uses",
                "Worldwide",
              ],
              ["Vercel", "Runs balizero.com", "Worldwide"],
              [
                "Dropbox",
                "Documents our team stores there",
                "Outside Indonesia",
              ],
              [
                "Cloudflare",
                "Carries scans between our systems and delivers our videos",
                "Worldwide",
              ],
              [
                "Anthropic (Claude), OpenAI (ChatGPT)",
                "AI that answers and reads text",
                "United States",
              ],
              [
                "Voyage AI, Tavily, Brave",
                "Search: they receive the words of a question",
                "United States",
              ],
              ["Meta", "WhatsApp and Instagram messages", "Worldwide"],
              ["Zoho, Brevo, Resend, SendGrid", "Email", "Outside Indonesia"],
              ["Xendit", "Online payments", "Indonesia"],
              [
                "Sentry, Langfuse",
                "Error and quality reports, with personal details removed",
                "Outside Indonesia",
              ],
            ],
          },
        },
        {
          p: "When data leaves Indonesia, these rules apply: Art. 56 of UU PDP, and Art. 160–174 of PP No. 33/2026, the regulation that carries out that law.",
        },
      ],
    },
    {
      title: "5. How Long We Keep It",
      blocks: [
        {
          p: "We use your data as long as we need it for what you asked: while we work for you, until you unsubscribe from the newsletter, until we have answered your job application. This is how long we keep it:",
        },
        {
          table: {
            head: ["Data", "How long"],
            rows: [
              ["Client file", "As long as we work for you, and 5 years after"],
              ["Document scans", "5 years after the visa or permit expires"],
              ["Messages", "At least 5 years after the last one"],
              ["Tax records", "10 years (Indonesian tax law)"],
              [
                "Visa quiz answers, website chat session and our record of your visit",
                "At most 90 days. If you write to us from a button on our site, the page or tool you wrote from, with its result (for example the visa and its dates), can stay in your client file. If you sign in to our client portal, the section of the site where your visit began and its date can stay there too",
              ],
              [
                "Answers and results of Visa Oracle, our tool that says which visa you can ask for",
                "30 days, or 90 if you ask us to pass them to a consultant",
              ],
              [
                "Visa clock, our countdown to the end of a visa, and its reminders",
                "90 days, or until your visa date if that is later. If you asked for more than one reminder, all of them stay until the last one is over",
              ],
              [
                "Daily totals of our website tools, which name no person",
                "365 days",
              ],
              ["Google Analytics data tied to a visitor", "At most 14 months"],
              [
                "Temporary copies, also those of our draft email replies",
                "From a few seconds to about 14 days",
              ],
              [
                "Messages passing through our internal queues",
                "7 days in the queue that prepares answers, and 30 days after reading in the queue that passes events on. The other queues have no period yet",
              ],
              ["Technical records with the IP address", "90 days"],
              [
                "Safety copies of our database and search index",
                "The 30 newest daily copies, and for the search index also the 4 newest weekly ones; the oldest goes when a new one is made",
              ],
            ],
          },
        },
        { h: "Not deleted automatically yet" },
        {
          list: [
            "Messages, once the 5 years are over",
            "The text read from documents, and the documents in Dropbox",
            "Client files we have moved to our archive",
            "Messages in our other internal queues, and messages in a queue that were never read",
            "The copy of our client list on our own computers, and old working copies",
            "The answers you give to the Visa on Arrival check",
            "Questions put to our AI assistant, with its answers and notes",
            "Newsletter subscriptions, also after you unsubscribe",
            "Job applications, test answers and the data of our partners",
            "Accounts of our client portal and the choices made there",
            "The news and legal texts we collected",
            "Our records of emails sent, sign-ins, requests about personal data and changes to a file",
          ],
        },
        {
          p: "Some technical records are older than the table says and are waiting to be deleted. Client files, document scans and tax records are never deleted by a computer alone: a person checks first. You can ask us to delete your data with the form at the end of this page. The Visa on Arrival answers can also be deleted from the result page, in the same browser, until you close it or start a new check.",
        },
      ],
    },
    {
      title: "6. Your Rights",
      blocks: [
        { p: "You have the right to:" },
        {
          list: [
            "**Access:** Know which data we keep about you, and get a copy",
            "**Rectification:** Correct data that is wrong or incomplete",
            "**Erasure:** Ask us to stop using your data and to delete it. Once we have checked that the request is yours we delete it, and we confirm it to you within 3 x 24 hours (72 hours) of the deletion. Data we must keep by law (for example tax records, kept for 10 years) is deleted when that period ends, and a safety copy goes when newer ones replace it, as the table above says",
            "**Portability:** Receive your data in a structured format, and use it with another organization where the two systems can exchange it safely",
            "**Withdraw consent:** Take back, at any time, a consent you gave, with the form at the end of this page",
            "**Restrict:** Ask us to pause or limit how we use your data",
            "**Object:** Object to a decision made only by a computer that affects you in an important way",
            "**Complaint:** Lodge a complaint with the Indonesian personal data protection authority",
            "**Compensation:** Ask us for compensation if your personal data is used against the law, and go to court if we refuse or we do not reach an agreement",
          ],
        },
        {
          p: "The form at the end of this page is the quickest way. You can use it for yourself, for your child or for somebody you represent. You get a number and the time by which a member of our team answers: 3 x 24 hours (72 hours). The law gives us the same time to show you your data, to correct it or to stop using it. Before we send or change anything we check that the request really comes from you, for example by writing to the email or phone number already in your file. You can also write to our Data Protection Officer at [privacy@balizero.com](mailto:privacy@balizero.com).",
        },
      ],
    },
    {
      title: "7. How We Protect It",
      blocks: [
        {
          list: [
            "Connections to our website, portal and internal systems are encrypted",
            "The disks of our main database are encrypted",
            "Our team signs in with personal accounts, and what each person sees depends on their work",
            "Changes to a client's file are recorded, with who made them and when",
          ],
        },
      ],
    },
    {
      title: "8. If Something Goes Wrong",
      blocks: [
        {
          p: "In the event of a data breach affecting your personal data, we will notify you and the relevant Indonesian authorities (Komdigi, the Ministry of Communication and Digital Affairs, and Lembaga PDP, the personal data protection authority) within **72 hours** (3 x 24 hours) of discovery, as required by Art. 46 of UU PDP.",
        },
      ],
    },
    {
      title: "9. Contact",
      blocks: [
        {
          p: "**Data Protection Officer:** [privacy@balizero.com](mailto:privacy@balizero.com)",
        },
        {
          p: "**General inquiries:** [info@balizero.com](mailto:info@balizero.com)",
        },
        {
          p: "Bali Zero · Jalan Raya Anyar No. 2, Kerobokan, Badung, Bali 80361, Indonesia · +62 821 3454 721 · Registration as an electronic system operator (PSE): TD-PSE 029817.01/DJAI.PSE/09/2026 (Komdigi, registered 14 September 2026)",
        },
      ],
    },
  ],
};
