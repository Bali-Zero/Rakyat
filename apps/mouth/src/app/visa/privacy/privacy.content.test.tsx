import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import PrivacyPage from "./page";
import PrivacyPolicyPage from "../../(blog)/privacy/page";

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

  it("/visa/privacy promises nothing on how long the AI services keep a question", () => {
    expect(text(<PrivacyPage />)).not.toMatch(
      /not stored by|beyond the session/,
    );
  });
});
