import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  AttentionItem,
  ClientDocument,
  ClientProfile,
  ClientStay,
} from "@/lib/api/crm/crm.types";
import { buildLedger } from "./attention";
import { ImmigrationTab } from "./ImmigrationTab";
import { VisaCard } from "./VisaCard";

vi.mock("@/lib/api", () => ({
  api: { crm: { getClientRecap: vi.fn() }, post: vi.fn() },
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));
vi.mock("./AiSummaryCard", () => ({ AiSummaryCard: () => null }));
vi.mock("./AiRecap", () => ({ AiRecap: () => null }));

const DAY = "2027-01-02";
const NOW = Date.parse(`${DAY}T00:00:00+08:00`);

const paper: ClientDocument = {
  id: 7,
  client_id: 42,
  document_category: "immigration",
  document_type: "itas",
  issue_date: "2026-02-01",
  expiry_date: "2027-01-20",
  multiple_reentry_expiry: "2027-01-19",
};

const stay = (over: Partial<ClientStay>): ClientStay => ({
  state: "known",
  end: null,
  label: "KITAS",
  document_id: 7,
  old_date: null,
  case_id: null,
  ...over,
});

const card = (value?: ClientStay | null, documents = [paper]) =>
  render(
    <VisaCard
      client={{ id: 42 } as ClientProfile["client"]}
      clientId={42}
      documents={documents}
      activePractices={[]}
      formatDate={(d) => d}
      formatCurrency={String}
      onRefresh={vi.fn()}
      day={DAY}
      stay={value}
    />,
  );

const said = () => screen.getByTestId("visa-stay").textContent;

/** Every state with no end, and the one thing it says. */
const NO_END: [Partial<ClientStay>, string][] = [
  [
    { state: "renewed", old_date: "2027-01-20", case_id: 3 },
    "Renewed: add the new permitwas 2027-01-20",
  ],
  [{ state: "closed" }, "Left Indonesia"],
  [
    { state: "entry", old_date: "2027-03-01" },
    "Last day to enter 2027-03-01: add the arrival stamp",
  ],
  [
    { state: "misfiled", old_date: "2027-01-20" },
    "The dated paper names someone else",
  ],
  [{ state: "unknown", document_id: null }, "No date on file"],
];

afterEach(cleanup);

describe("the client card tells the server's end of stay", () => {
  it.each([undefined, null])("is as before when stay is %s", (value) => {
    card(value);
    expect(said()).toContain("Expires2027-01-20");
    expect(said()).not.toContain("from the");
    expect(screen.getByTestId("permit-runway")).toBeInTheDocument();
    expect(screen.getByText("2027-01-19")).toBeInTheDocument();
  });

  it("known: the server's day and where it comes from, not the paper's", () => {
    card(stay({ end: "2027-05-01", document_id: null }));
    expect(said()).toContain("2027-05-01");
    expect(said()).toContain("from the client card");
    expect(screen.queryByText("2027-01-20")).toBeNull();
    // The runway starts at this paper's issue: not to another source's end.
    expect(screen.queryByTestId("permit-runway")).toBeNull();
  });

  it("known from this paper keeps the runway", () => {
    card(stay({ end: "2027-01-20" }));
    expect(said()).toContain("from the permit on file");
    expect(screen.getByTestId("permit-runway")).toBeInTheDocument();
  });

  it.each(NO_END)("%j: no end, no countdown, no second date", (over, text) => {
    card(stay(over));
    expect(said()).toBe(`Stay${text}`);
    expect(screen.queryByTestId("permit-runway")).toBeNull();
    expect(screen.queryByText(/days? (left|ago)|Expire/i)).toBeNull();
    expect(screen.queryByText("2027-01-19")).toBeNull();
    if (over.state !== "renewed")
      expect(screen.queryByText("2027-01-20")).toBeNull();
    // The paper stays there to be downloaded.
    expect(screen.getByRole("button", { name: "Download visa" })).toBeVisible();
  });

  it("says a known or closed stay with no paper on file", () => {
    card(stay({ end: "2027-05-01", document_id: null }), []);
    expect(said()).toContain("2027-05-01");
    cleanup();
    card(stay({ state: "closed", document_id: null }), []);
    expect(said()).toBe("StayLeft Indonesia");
  });

  it("accepts the 5-field stay payload without case_id", () => {
    const fiveField: ClientStay = {
      state: "known",
      end: "2027-05-01",
      label: "KITAS",
      document_id: 7,
      old_date: null,
    };
    card(fiveField);
    expect(said()).toContain("2027-05-01");
    expect(said()).toContain("from the permit on file");
  });

  it("treats day 0 as expired on VisaCard with and without a paper", () => {
    card(stay({ end: DAY, document_id: 7 }));
    expect(said()).toContain("Expired today");
    expect(said()).not.toContain("Expires today");
    cleanup();
    card(stay({ end: DAY, document_id: null }), []);
    expect(said()).toContain("Expired today");
    expect(said()).not.toContain("Expires today");
  });
});

describe("the ledger's own permit row follows it", () => {
  const row = (value?: ClientStay) =>
    buildLedger(undefined, [paper], NOW, value).rows[0];

  it("keeps the paper's date without stay, and takes the server's with it", () => {
    expect(row().title).toContain("valid until 20 Jan");
    expect(row(stay({ end: "2027-05-01" })).title).toContain(
      "valid until 1 May",
    );
  });

  it.each(NO_END)("%j has no end and no alarm", (over) => {
    const got = row(stay(over));
    expect(got.title).not.toMatch(/valid until|expire|days/i);
    expect(["info", "calm"]).toContain(got.tone);
  });

  const ownPermit = (over: Partial<AttentionItem>): AttentionItem => ({
    kind: "permit",
    subject: "client",
    subject_id: 42,
    subject_name: null,
    label: "KITAS",
    code: null,
    state: "expired",
    date: "2027-01-20",
    opens_on: null,
    days: -17,
    note: null,
    document_id: 7,
    ...over,
  });

  it("overrides a stale expired ownPermit when stay is renewed and drops it from more", () => {
    const ledger = buildLedger(
      [ownPermit({})],
      [paper],
      NOW,
      stay({ state: "renewed", old_date: "2027-01-20" }),
    );
    expect(ledger.rows[0].title).toContain("Renewed: add the new permit");
    expect(ledger.rows[0].tone).toBe("info");
    expect(ledger.rows[0].word).toBe("To do");
    expect(ledger.rows[0].title).not.toMatch(/expired/i);
    expect(ledger.rows).toHaveLength(1);
    expect(ledger.more).toHaveLength(0);
  });

  it("overrides a stale expired ownPermit when stay is known with a different date", () => {
    const ledger = buildLedger(
      [ownPermit({})],
      [paper],
      NOW,
      stay({ state: "known", end: "2027-05-01", document_id: null }),
    );
    expect(ledger.rows[0].title).toContain("valid until 1 May");
    expect(ledger.rows[0].tone).toBe("calm");
    expect(ledger.rows).toHaveLength(1);
    expect(ledger.more).toHaveLength(0);
  });

  it("preserves a matching backend ownPermit when stay agrees on date and document_id", () => {
    const ledger = buildLedger(
      [
        ownPermit({
          date: "2027-01-20",
          document_id: 7,
          state: "urgent",
          days: 18,
          note: "itk_missing",
        }),
      ],
      [paper],
      NOW,
      stay({ state: "known", end: "2027-01-20", document_id: 7 }),
    );
    expect(ledger.rows[0].title).toContain("ITK missing");
  });

  it("treats day 0 as expired and uses the 60-day expiring threshold", () => {
    const dayZero = row(stay({ end: DAY }));
    expect(dayZero.word).toBe("Expired");
    expect(dayZero.tone).toBe("strong");
    expect(dayZero.title).toContain("expired 0 days ago");

    const seventyFiveDays = row(stay({ end: "2027-03-18" }));
    expect(seventyFiveDays.word).toBe("Valid");
    expect(seventyFiveDays.tone).toBe("calm");
  });
});

describe("the Visas tab's current permit follows it", () => {
  const tab = (value?: ClientStay, documents: ClientDocument[] = [paper]) =>
    render(
      <ImmigrationTab
        clientId={42}
        documents={documents}
        formatDate={(d) => d}
        onAddClick={vi.fn()}
        onEditClick={vi.fn()}
        onRefresh={vi.fn()}
        day={DAY}
        stay={value}
      />,
    );

  it("counts down to the paper without stay", () => {
    tab();
    expect(screen.getByText("Days to expiry")).toBeInTheDocument();
  });

  it("counts down to the server's day", () => {
    tab(stay({ end: "2027-05-01", document_id: null }));
    expect(screen.getByText("Days to expiry")).toBeInTheDocument();
    expect(screen.getByText(/from the client card/)).toHaveTextContent(
      "Expires 2027-05-01",
    );
  });

  it.each(NO_END)("%j: words, and no countdown", (over, text) => {
    tab(stay(over));
    expect(screen.queryByText(/Days (to|past) expiry/)).toBeNull();
    expect(
      screen.getByText((_, e) => e?.tagName === "P" && e.textContent === text),
    ).toBeInTheDocument();
  });

  it("renders a known stay even without a paper on file", () => {
    tab(stay({ end: "2027-05-01", document_id: null }), []);
    expect(screen.getByText("Current permit")).toBeInTheDocument();
    expect(screen.getByText("Days to expiry")).toBeInTheDocument();
    expect(screen.getByText(/from the client card/)).toHaveTextContent(
      "Expires 2027-05-01",
    );
  });

  it("renders a closed stay without a paper on file and no countdown", () => {
    tab(stay({ state: "closed", document_id: null }), []);
    expect(screen.getByText("Left Indonesia")).toBeInTheDocument();
    expect(screen.queryByText(/Days (to|past) expiry/)).toBeNull();
  });

  it("hides Start Renewal on main panel and history when stay is renewed or far away", () => {
    const kitasPaper: ClientDocument = {
      ...paper,
      id: 7,
      document_type: "kitas",
      expiry_date: "2027-01-20",
    };
    const olderPaper: ClientDocument = {
      ...paper,
      id: 6,
      document_type: "kitas",
      expiry_date: "2026-01-20",
    };
    tab(stay({ state: "renewed", old_date: "2027-01-20" }), [
      kitasPaper,
      olderPaper,
    ]);
    expect(screen.queryByRole("button", { name: "Start Renewal" })).toBeNull();
    expect(
      screen.queryByRole("button", { name: "Start renewal for kitas" }),
    ).toBeNull();
    cleanup();
    tab(stay({ state: "known", end: "2027-12-01", document_id: null }), [
      kitasPaper,
      olderPaper,
    ]);
    expect(screen.queryByRole("button", { name: "Start Renewal" })).toBeNull();
    expect(
      screen.queryByRole("button", { name: "Start renewal for kitas" }),
    ).toBeNull();
  });

  it("shows Start Renewal when server stay is within the renewal window even if paper is far away", () => {
    const farPaper: ClientDocument = {
      ...paper,
      id: 7,
      document_type: "kitas",
      expiry_date: "2027-12-01",
    };
    const olderPaper: ClientDocument = {
      ...paper,
      id: 6,
      document_type: "kitas",
      expiry_date: "2026-01-20",
    };
    tab(stay({ state: "known", end: "2027-02-15", document_id: 7 }), [
      farPaper,
      olderPaper,
    ]);
    expect(
      screen.getByRole("button", { name: "Start Renewal" }),
    ).toBeInTheDocument();
    expect(
      screen.getAllByRole("button", { name: "Start renewal for kitas" }),
    ).toHaveLength(1);
  });

  it("treats day 0 as expired on ImmigrationTab with and without a paper", () => {
    tab(stay({ end: DAY, document_id: 7 }));
    expect(screen.getByText("Days past expiry")).toBeInTheDocument();
    expect(screen.getByText(/Expired today/)).toBeInTheDocument();
    expect(screen.queryByText("Days to expiry")).toBeNull();
    expect(screen.queryByText(/Expires today/)).toBeNull();
    cleanup();
    tab(stay({ end: DAY, document_id: null }), []);
    expect(screen.getByText("Days past expiry")).toBeInTheDocument();
    expect(screen.getByText(/Expired today/)).toBeInTheDocument();
    expect(screen.queryByText("Days to expiry")).toBeNull();
    expect(screen.queryByText(/Expires today/)).toBeNull();
  });

  it("hides Days on this permit for every non-known stay while keeping Issued and known counts", () => {
    for (const [over, text] of NO_END) {
      tab(stay(over));
      expect(
        screen.getByText(
          (_, e) => e?.tagName === "P" && e.textContent === text,
        ),
      ).toBeInTheDocument();
      expect(screen.queryByText("Days on this permit")).toBeNull();
      if (over.state === "closed") {
        expect(screen.getByText(/Issued/)).toBeInTheDocument();
      }
      cleanup();
    }
    tab(stay({ end: "2027-05-01", document_id: 7 }));
    expect(screen.getByText("Days on this permit")).toBeInTheDocument();
    cleanup();
    tab();
    expect(screen.getByText("Days on this permit")).toBeInTheDocument();
  });
});
