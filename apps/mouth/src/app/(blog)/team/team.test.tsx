import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, beforeEach, vi } from "vitest";

// The consumer-wiring probe (see the second describe block): the page composes its
// sections at MODULE LOAD, so each case sets `extraExcluded` and then imports the
// page fresh. With an empty set this delegates to the real filter, so the first
// block below is the real behaviour, not a stub.
const extraExcluded = new Set<string>();

vi.mock("@/lib/team-public-listing", async (importOriginal) => {
  const actual =
    await importOriginal<typeof import("@/lib/team-public-listing")>();
  return {
    ...actual,
    publicEntries: <T extends { slug?: string }>(entries: readonly T[]) =>
      actual
        .publicEntries(entries)
        .filter((e) => !e.slug || !extraExcluded.has(e.slug)),
  };
});

async function renderTeamPage() {
  const { default: TeamPage } = await import("./page");
  render(<TeamPage />);
}

function html(): string {
  return document.body.innerHTML;
}

beforeEach(() => {
  vi.resetModules();
  extraExcluded.clear();
});

describe("/team — the public directory", () => {
  it("does not publish the two people the owner excluded", async () => {
    await renderTeamPage();

    // Not by name, not under the other spelling of the first one, not through a
    // photo path or an alt text: the whole rendered document is checked.
    expect(html()).not.toMatch(/faisha|faysha|sahira/i);
    expect(screen.queryByText("Faisha")).toBeNull();
    expect(screen.queryByText("Sahira")).toBeNull();
  });

  it("keeps every other person, with the role label this page carries today", async () => {
    await renderTeamPage();

    const expected: Array<[string, string]> = [
      ["Pak Heru", "Commissioner · Founder (30 years)"],
      ["Zainal Abidin", "CEO · Founder"],
      ["Ruslana", "Board Member & Special Advisory"],
      ["Dian Purnomo", "Corporate Manager"],
      ["Adi", "Operations Manager"],
      ["Adit", "Director"],
      ["Ari", "Tax Responsible"],
      ["Krisna", "Senior Consultant"],
      ["Surya", "Senior Consultant"],
      ["Damar", "Junior Consultant"],
      ["Vino", "Junior Consultant"],
      ["Rio", "Junior Consultant"],
      ["Angel", "Tax Supervisor"],
      ["Kadek", "Tax Consultant"],
      ["Dewa Ayu", "Tax Consultant"],
      ["Dea", "Tax Consultant"],
      ["Candra", "Tax Consultant"],
      ["Asya Nadia", "HR & Accounting"],
      ["Rina", "Reception"],
      ["Oman Maturi", "Bank Relations"],
      ["Herdini Agustin", "Finance & HR"],
      ["Agus Satrio", "Chief Immigration Denpasar"],
      ["Farid Catur Prasetyo", "Chief Immigration Ngurah Rai"],
      ["Nanang Tri Jaya", "Immigration Denpasar"],
      ["Yoyok Supriadi", "General Affairs"],
      ["Yudi Agus Setiawan", "General Affairs"],
      ["Megi Saputra", "Business Licensing & OSS"],
      ["David Prawira", "Immigration Processing"],
      ["Novitasari", "Immigration Processing Supervisor"],
      ["Lia Amaliya", "Immigration Processing"],
      ["Sri Wijayanti", "Work Permit Supervisor"],
      ["Ropik", "Security"],
      ["Zero", "SOTA Marketing"],
      ["Subhi", "AI"],
    ];

    for (const [name, role] of expected) {
      const heading = screen.getByRole("heading", { name, level: 3 });
      expect(heading, `${name} is missing`).toBeInTheDocument();
      expect(
        heading.parentElement?.textContent,
        `${name} lost the role label "${role}"`,
      ).toContain(role);
    }
    // 34 people, no more: the two excluded are the only difference from the
    // composition this page shipped before.
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(
      expected.length,
    );
  });

  it("announces exactly as many leaders as it renders", async () => {
    await renderTeamPage();

    const leadership = document.getElementById("leadership")!;
    const section = leadership.closest("section")!;
    const cards = section.querySelectorAll("h3");
    const words = ["no", "one", "two", "three", "four", "five", "six"];
    expect(section.textContent).toContain(
      `The ${words[cards.length]} people who set direction`,
    );
    expect(cards.length).toBeGreaterThan(0);
  });

  it("sends each tool owner to the real page of the tool", async () => {
    await renderTeamPage();

    const studio = screen.getByRole("link", { name: /Second Home Studio/i });
    expect(studio).toHaveAttribute("href", "/visa/second-home/studio");
    const evoa = screen.getByRole("link", { name: /E-VOA/i });
    expect(evoa).toHaveAttribute("href", "/visa/voa");
  });

  it("keeps the reviews block and the sourced trust figures", async () => {
    await renderTeamPage();

    // DK-21: the unsourced client count is gone from the trust pill.
    expect(screen.queryAllByText(/5[,.]?000\+/)).toHaveLength(0);
    expect(screen.getByText(/Licensed since 2020/)).toBeInTheDocument();
    // the curated Google reviews block still renders under the directory
    expect(screen.getByText(/Marco R\./)).toBeInTheDocument();
  });

  it("gives every section of the directory a heading its nav can reach", async () => {
    await renderTeamPage();

    for (const id of [
      "leadership",
      "setup",
      "tax",
      "accounting",
      "immigration",
      "operations",
      "security",
      "marketing",
    ]) {
      expect(document.getElementById(id), `#${id} is missing`).not.toBeNull();
    }
  });

  it("renders the 9 certified Indonesian trailer triggers with zero SSR <video> tags and full E-E-A-T JSON-LD", async () => {
    await renderTeamPage();

    const triggers = screen.getAllByRole("button", {
      name: /Watch \d+-second Indonesian intro video for /i,
    });
    expect(triggers).toHaveLength(9);
    expect(document.querySelectorAll("video")).toHaveLength(0);

    const ldScript = document.querySelector(
      'script[type="application/ld+json"]',
    );
    expect(ldScript?.textContent).toBeTruthy();
    const parsed = JSON.parse(ldScript!.textContent!) as {
      "@context": string;
      "@graph": Array<Record<string, unknown>>;
    };
    expect(parsed["@context"]).toBe("https://schema.org");

    const persons = parsed["@graph"].filter((n) => n["@type"] === "Person");
    const videos = parsed["@graph"].filter((n) => n["@type"] === "VideoObject");
    expect(persons).toHaveLength(34);
    expect(videos).toHaveLength(9);
    expect(
      videos.every(
        (v) =>
          typeof v.contentUrl === "string" &&
          v.contentUrl.startsWith("https://media.balizero.com/team/trailers/"),
      ),
    ).toBe(true);
    expect(html()).not.toContain("TRL-ADIT-01");
    expect(html()).not.toContain("TRL-ANGEL-01");
  });

  it("contains keyboard Tab and Shift+Tab focus inside an open trailer modal on /team", async () => {
    const user = userEvent.setup();
    await renderTeamPage();

    const ariTrigger = screen.getByRole("button", {
      name: /Watch 21-second Indonesian intro video for Ari/i,
    });
    await user.click(ariTrigger);

    const dialog = screen.getByRole("dialog");
    expect(dialog.contains(document.activeElement)).toBe(true);

    await user.tab();
    expect(dialog.contains(document.activeElement)).toBe(true);

    await user.tab({ shift: true });
    expect(dialog.contains(document.activeElement)).toBe(true);
    expect(screen.getAllByRole("dialog")).toHaveLength(1);

    await user.keyboard("{Enter}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryAllByRole("dialog")).toHaveLength(0);
    expect(document.activeElement).toBe(ariTrigger);
  });
});

describe("/team — the exclusion filter is wired into this consumer", () => {
  it("drops a person the filter excludes, whoever it is", async () => {
    // Guilt probe: with the filter reporting Candra as not publicly listed, the
    // page must stop rendering Candra. If this page ever stops routing its
    // editorial entries through publicEntries(), this case goes green→red.
    extraExcluded.add("candra");
    await renderTeamPage();

    expect(screen.queryByText("Candra")).toBeNull();
    expect(html()).not.toContain("TRL-CANDRA-01");
    expect(html()).not.toContain("#trailer-candra");
    // and nobody else is disturbed
    expect(
      screen.getByRole("heading", { name: "Vino", level: 3 }),
    ).toBeTruthy();
    expect(
      screen.getByRole("heading", { name: "Adit", level: 3 }),
    ).toBeTruthy();
  });

  it("applies the filter to every section, not only the first", async () => {
    extraExcluded.add("kadek"); // tax
    extraExcluded.add("damar"); // marketing
    extraExcluded.add("rina"); // accounting
    await renderTeamPage();

    expect(screen.queryByText("Kadek")).toBeNull();
    expect(screen.queryByText("Damar")).toBeNull();
    expect(screen.queryByText("Rina")).toBeNull();
  });
});
