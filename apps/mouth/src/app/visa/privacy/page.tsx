import Link from "next/link";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: { absolute: "Privacy Policy — Bali Zero — Visa" },
  description:
    "How Bali Zero — Visa handles your data and protects your privacy.",
  robots: { index: false, follow: false },
};

export default function PrivacyPage() {
  return (
    <div
      className="max-w-3xl mx-auto py-8"
      style={{ color: "var(--text-primary)" }}
    >
      <h1
        className="text-3xl font-bold mb-2"
        style={{ color: "var(--accent-funnel-text)" }}
      >
        Privacy Policy — Bali Zero — Visa
      </h1>
      <p className="text-sm mb-10" style={{ color: "var(--text-secondary)" }}>
        Last updated: December 2026
      </p>

      <section className="mb-8">
        <h2
          className="text-xl font-semibold mb-3"
          style={{ color: "var(--accent-funnel-text)" }}
        >
          1. What We Collect
        </h2>
        <p style={{ color: "var(--text-secondary)" }}>
          We collect the following information when you use Bali Zero — Visa:
        </p>
        <ul
          className="list-disc list-inside mt-2 space-y-1"
          style={{ color: "var(--text-secondary)" }}
        >
          <li>
            Nationality, purpose of stay, duration, and family situation — as
            provided through the quiz.
          </li>
          <li>Chat messages you send and AI responses you receive.</li>
          <li>
            Your IP address, to limit how many questions can be asked and to
            keep our systems safe.
          </li>
          <li>
            If you use a visa check: your visa type, your entry date and, for
            the Visa on Arrival, your nationality and your passport expiry date.
            If you ask for reminders: your email address.
          </li>
          <li>
            If you apply for a Visa on Arrival on this site: your full name,
            passport number, email address, phone number and a photo of your
            passport page.
          </li>
        </ul>
      </section>

      <section className="mb-8">
        <h2
          className="text-xl font-semibold mb-3"
          style={{ color: "var(--accent-funnel-text)" }}
        >
          2. What We Don&apos;t Collect
        </h2>
        <p style={{ color: "var(--text-secondary)" }}>
          In the quiz and in the chat we do not ask for:
        </p>
        <ul
          className="list-disc list-inside mt-2 space-y-1"
          style={{ color: "var(--text-secondary)" }}
        >
          <li>Your name</li>
          <li>Email address</li>
          <li>Passport number</li>
          <li>Phone number</li>
          <li>Photographs</li>
        </ul>
      </section>

      <section className="mb-8">
        <h2
          className="text-xl font-semibold mb-3"
          style={{ color: "var(--accent-funnel-text)" }}
        >
          3. How We Store It
        </h2>
        <ul
          className="list-disc list-inside space-y-1"
          style={{ color: "var(--text-secondary)" }}
        >
          <li>
            In the systems we use, the answers of your visa quiz, your chat
            session and our record of your visit are deleted at the latest after
            90 days. The visa and dates you give to the visa clock, and a
            reminder you asked for, stay until your visa date, or for up to 90
            days if that date comes sooner. The answers you give to the Visa on
            Arrival check are not part of this cleaning yet and can stay longer.
            You can delete them from the result page, in the same browser, until
            you close it or start a new check. Daily totals, which name no
            person, are kept for 365 days.
          </li>
          <li>
            If you write to us from a button on our site, the page or tool you
            wrote from, with its result (for example the visa and its dates),
            can stay in your client file. If you sign in to our client portal,
            the section of the site where your visit began and its date can stay
            there too.
          </li>
          <li>
            If you asked for more than one reminder, all of them stay until the
            last one is over.
          </li>
          <li>
            Your quiz and chat session holds your IP address only as a SHA-256
            hash. The technical records of our systems keep the address itself.
          </li>
          <li>
            We use <code>localStorage</code> on your device to remember your
            question counter, a random chat code, your answers to a check and
            your choices on our pages. The chat code is sent to us with your
            questions.
          </li>
        </ul>
      </section>

      <section className="mb-8">
        <h2
          className="text-xl font-semibold mb-3"
          style={{ color: "var(--accent-funnel-text)" }}
        >
          4. Data Protection
        </h2>
        <p style={{ color: "var(--text-secondary)" }}>
          Indonesian Law No. 27/2022 on Personal Data Protection (UU PDP)
          applies to the data you give us here. In the quiz and in the chat we
          do not ask who you are, so our data footprint there is minimal.
        </p>
      </section>

      <section className="mb-8">
        <h2
          className="text-xl font-semibold mb-3"
          style={{ color: "var(--accent-funnel-text)" }}
        >
          5. Third Parties
        </h2>
        <p style={{ color: "var(--text-secondary)" }}>
          Our chat answers are written by Claude, an AI model made by Anthropic.
          If Claude is not available, ChatGPT, made by OpenAI, writes them:
          before that step, the phone numbers, email addresses and document
          numbers that our system recognises are taken out of your text. To find
          the right sources, your question is also sent to OpenAI as you wrote
          it. We do not send summaries of your conversation to our team. If you
          press a WhatsApp button, WhatsApp opens with a message that may hold
          details of your check, such as the visa and your dates. You can change
          it before you send it. Our team reads it only if you send it.
        </p>
      </section>

      <section className="mb-8">
        <h2
          className="text-xl font-semibold mb-3"
          style={{ color: "var(--accent-funnel-text)" }}
        >
          6. Your Rights
        </h2>
        <p style={{ color: "var(--text-secondary)" }}>
          You have the right to request information about your data, or to ask
          for its deletion. Use the form at the end of our{" "}
          <Link
            href="/privacy#request"
            className="underline hover:opacity-80 transition-opacity"
            style={{ color: "var(--accent-funnel-text)" }}
          >
            Privacy Policy
          </Link>
          , or contact us at{" "}
          <a
            href="mailto:zantara@balizero.com"
            className="underline hover:opacity-80 transition-opacity"
            style={{ color: "var(--accent-funnel-text)" }}
          >
            zantara@balizero.com
          </a>{" "}
          for any privacy questions.
        </p>
      </section>
    </div>
  );
}
