import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import PrivacyPage from "./page";
import PrivacyPolicyPage from "../../(blog)/privacy/page";
import TermsPage from "../../(blog)/terms/page";

// What the two pages promise has to be what the code does (December 2026): Claude writes the chat answers
// (services/visa_oracle/), ChatGPT when Claude is not there (chat_fallback.py), OpenAI turns the question into the
// numbers of the search (hybrid_search.py), and no message about the conversation leaves for the team.
const text = (page: React.ReactElement) =>
  (render(page).container.textContent ?? "").replace(/\s+/g, " ");

describe("privacy pages", () => {
  it.each([
    ["/visa/privacy", <PrivacyPage key="visa" />],
    ["/privacy", <PrivacyPolicyPage key="site" />],
  ])("%s names the services in use and not the retired ones", (_path, page) => {
    const body = text(page);
    expect(body).not.toMatch(/Telegram|Gemini/);
    for (const name of ["Claude", "Anthropic", "ChatGPT", "OpenAI"])
      expect(body).toContain(name);
  });

  it("/visa/privacy says how long the site keeps what a visitor leaves", () => {
    expect(text(<PrivacyPage />)).toContain(
      "In the systems we use, the answers of your visa quiz, your chat session and our record of your visit are deleted at the latest after 90 days. The visa and dates you give to the visa clock, and a reminder you asked for, stay until your visa date, or for up to 90 days if that date comes sooner. The answers you give to the Visa on Arrival check are not part of this cleaning yet and can stay longer. You can delete them from the result page, in the same browser, until you close it or start a new check. Daily totals, which name no person, are kept for 365 days.",
    );
    expect(text(<PrivacyPage />)).toContain(
      "If you write to us from a button on our site, the page or tool you wrote from, with its result (for example the visa and its dates), can stay in your client file. If you sign in to our client portal, the section of the site where your visit began and its date can stay there too.",
    );
    expect(text(<PrivacyPage />)).toContain(
      "If you asked for more than one reminder, all of them stay until the last one is over.",
    );
    expect(text(<PrivacyPage />)).toContain(
      "The technical records of our systems keep the address itself.",
    );
  });

  // /privacy gives the same limits in its table: change one page and the other has to follow.
  it.each([
    [
      "Visa quiz answers, website chat session and our record of your visit",
      "At most 90 days. If you write to us from a button on our site, the page or tool you wrote from, with its result (for example the visa and its dates), can stay in your client file. If you sign in to our client portal, the section of the site where your visit began and its date can stay there too",
    ],
    [
      "Visa clock, our countdown to the end of a visa, and its reminders",
      "90 days, or until your visa date if that is later. If you asked for more than one reminder, all of them stay until the last one is over",
    ],
    ["Daily totals of our website tools, which name no person", "365 days"],
    ["Messages", "At least 5 years after the last one"],
  ])("/privacy gives the same limit to: %s", (data, limit) => {
    render(<PrivacyPolicyPage />);
    expect(
      screen.getByRole("rowheader", { name: data }).parentElement
        ?.lastElementChild,
    ).toHaveTextContent(limit);
  });

  it("/privacy says that the Visa on Arrival answers are not deleted by themselves yet, and names the other AI providers", () => {
    const body = text(<PrivacyPolicyPage />);
    const open = body.slice(body.indexOf("Not deleted automatically yet"));
    expect(open).toContain("The answers you give to the Visa on Arrival check");
    expect(open).toContain(
      "The Visa on Arrival answers can also be deleted from the result page, in the same browser, until you close it or start a new check.",
    );
    expect(body).toContain("We also use other AI providers for internal work.");
  });

  it("/terms names only the channels in use", () => {
    const body = text(<TermsPage />);
    expect(body).toContain("via your chosen channel (WhatsApp or email).");
    expect(body).not.toContain("Telegram");
  });

  it("/visa/privacy says what the Visa on Arrival form asks for", () => {
    const body = text(<PrivacyPage />);
    expect(body).toContain(
      "If you apply for a Visa on Arrival on this site: your full name, passport number, email address, phone number and a photo of your passport page.",
    );
    expect(body).toContain("In the quiz and in the chat we do not ask for:");
    expect(body).not.toMatch(
      /no personally identifiable|no interest in collecting/,
    );
  });

  it("/visa/privacy says what the visa checks and the reminders ask for", () => {
    expect(text(<PrivacyPage />)).toContain(
      "If you use a visa check: your visa type, your entry date and, for the Visa on Arrival, your nationality and your passport expiry date. If you ask for reminders: your email address.",
    );
  });

  // The hand-off of /visa-oracle puts no interview answer in its message, the visa clock puts the visa and the dates:
  // one sentence has to be true for both.
  it("/visa/privacy says what a WhatsApp message may hold and that nothing goes to the team by itself", () => {
    const body = text(<PrivacyPage />);
    expect(body).toContain(
      "We do not send summaries of your conversation to our team. If you press a WhatsApp button, WhatsApp opens with a message that may hold details of your check, such as the visa and your dates. You can change it before you send it. Our team reads it only if you send it.",
    );
    expect(body).not.toContain("holds your quiz answers");
  });

  it("/visa/privacy says that the chat code stored on the device is sent to us", () => {
    const body = text(<PrivacyPage />);
    expect(body).toContain("The chat code is sent to us with your questions.");
    expect(body).not.toContain("never sent to our servers");
  });

  it("/visa/privacy promises nothing on how long the AI services keep a question", () => {
    expect(text(<PrivacyPage />)).not.toMatch(
      /not stored by|beyond the session/,
    );
  });
});
