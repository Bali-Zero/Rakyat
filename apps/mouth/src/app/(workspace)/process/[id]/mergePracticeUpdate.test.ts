import { describe, expect, it } from "vitest";
import type { Practice } from "@/lib/api/crm/crm.types";
import { mergePracticeUpdate } from "./mergePracticeUpdate";

const base = {
  id: 5,
  client_id: 7,
  status: "inquiry",
  priority: "normal",
  payment_status: "unpaid",
  practice_type_id: 1,
  created_at: "2026-11-12T00:00:00Z",
} as Practice;

describe("mergePracticeUpdate", () => {
  it("takes the response's own fields", () => {
    const merged = mergePracticeUpdate(base, { ...base, priority: "urgent" });
    expect(merged.priority).toBe("urgent");
  });

  it("an older response never restores an older invoice company, in either order", () => {
    const savedB = {
      ...base,
      invoice_company_id: 2,
      invoice_company_name: "PT B",
    };
    const olderA = {
      ...base,
      notes: "older save",
      invoice_company_id: 1,
      invoice_company_name: "PT A",
    };
    // card saved B, then the older notes response (carrying A) arrives
    const afterOlder = mergePracticeUpdate(savedB, olderA);
    expect(afterOlder.notes).toBe("older save");
    expect(afterOlder.invoice_company_id).toBe(2);
    expect(afterOlder.invoice_company_name).toBe("PT B");
    // older response first, card's own patch second
    const first = mergePracticeUpdate(base, olderA);
    expect(first.invoice_company_id).toBeUndefined();
    const second = {
      ...first,
      invoice_company_id: 2,
      invoice_company_name: "PT B",
    };
    expect(
      mergePracticeUpdate(second, { ...base, priority: "high" })
        .invoice_company_id,
    ).toBe(2);
  });

  it("starts from the response when there is no current practice", () => {
    expect(mergePracticeUpdate(null, base)).toBe(base);
  });

  it("an unrelated save never restores an older service, the picker's own save does", () => {
    const tax = {
      ...base,
      practice_type_id: 9,
      practice_type_code: "tax",
      practice_type_name: "Tax",
    };
    const olderNotes = {
      ...base,
      notes: "older",
      practice_type_id: 1,
      practice_type_code: "open_inquiry",
      practice_type_name: "Open inquiry",
    };
    const kept = mergePracticeUpdate(tax, olderNotes);
    expect(kept.notes).toBe("older");
    expect(kept.practice_type_code).toBe("tax");
    expect(kept.practice_type_id).toBe(9);
    expect(kept.practice_type_name).toBe("Tax");
    const picked = mergePracticeUpdate(base, tax, { service: true });
    expect(picked.practice_type_code).toBe("tax");
  });

  it("moves the category with the service: held for an unrelated save, taken from the picker's", () => {
    const company = {
      ...base,
      practice_type_code: "company_revision",
      practice_category: "company",
    };
    const older = {
      ...base,
      practice_type_code: "tax",
      practice_category: "tax",
    };
    expect(mergePracticeUpdate(company, older).practice_category).toBe(
      "company",
    );
    expect(
      mergePracticeUpdate(company, older, { service: true }).practice_category,
    ).toBe("tax");
  });

  it("takes newer and equal status histories, but holds a newer one against an older response", () => {
    const held = {
      ...base,
      status_history: [
        {
          from: "inquiry",
          to: "waiting_documents",
          at: "2026-11-20T12:00:00Z",
          by: null,
        },
      ],
    };
    const newer = [
      {
        from: "waiting_documents",
        to: "sending_invoice",
        at: "2026-11-21T12:00:00Z",
        by: "Rani",
      },
    ];
    expect(
      mergePracticeUpdate(held, { ...base, status_history: newer })
        .status_history,
    ).toBe(newer);
    const equal = [
      {
        from: "waiting_documents",
        to: "sending_invoice",
        at: "2026-11-20T12:00:00Z",
        by: null,
      },
    ];
    expect(
      mergePracticeUpdate(held, { ...base, status_history: equal })
        .status_history,
    ).toBe(equal);
    expect(
      mergePracticeUpdate(held, {
        ...base,
        status_history: [
          {
            from: "inquiry",
            to: "waiting_documents",
            at: "2026-11-19T12:00:00Z",
            by: null,
          },
        ],
      }).status_history,
    ).toBe(held.status_history);
  });

  it("keeps a held history when the answer omits it or returns an empty one", () => {
    const held = {
      ...base,
      status_history: [
        {
          from: "inquiry",
          to: "waiting_documents",
          at: "2026-11-20T12:00:00Z",
          by: null,
        },
      ],
    };
    expect(mergePracticeUpdate(held, { ...base }).status_history).toBe(
      held.status_history,
    );
    expect(
      mergePracticeUpdate(held, { ...base, status_history: [] }).status_history,
    ).toBe(held.status_history);
  });

  it("takes an answer history when the held history is empty", () => {
    const answer = [
      {
        from: "inquiry",
        to: "waiting_documents",
        at: "2026-11-20T12:00:00Z",
        by: null,
      },
    ];
    expect(
      mergePracticeUpdate(
        { ...base, status_history: [] },
        { ...base, status_history: answer },
      ).status_history,
    ).toBe(answer);
  });

  it("uses the longer history when a leading date does not parse, keeping held on a tie", () => {
    const held = {
      ...base,
      status_history: [
        {
          from: "inquiry",
          to: "waiting_documents",
          at: "not a date",
          by: null,
        },
      ],
    };
    const longer = [
      {
        from: "waiting_documents",
        to: "sending_invoice",
        at: "also not a date",
        by: null,
      },
      {
        from: "inquiry",
        to: "waiting_documents",
        at: "2026-11-20T12:00:00Z",
        by: null,
      },
    ];
    expect(
      mergePracticeUpdate(held, { ...base, status_history: longer })
        .status_history,
    ).toBe(longer);
    expect(
      mergePracticeUpdate(held, {
        ...base,
        status_history: [...held.status_history!],
      }).status_history,
    ).toBe(held.status_history);
  });

  it("uses length when exactly one leading history date cannot be parsed", () => {
    const heldWithDate = [
      {
        from: "inquiry",
        to: "waiting_documents",
        at: "2026-11-20T12:00:00Z",
        by: null,
      },
    ];
    const answerWithBadDate = [
      {
        from: "waiting_documents",
        to: "sending_invoice",
        at: "not a date",
        by: null,
      },
      {
        from: "inquiry",
        to: "waiting_documents",
        at: "2026-11-19T12:00:00Z",
        by: null,
      },
    ];
    expect(
      mergePracticeUpdate(
        { ...base, status_history: heldWithDate },
        { ...base, status_history: answerWithBadDate },
      ).status_history,
    ).toBe(answerWithBadDate);

    const heldLonger = [...heldWithDate, heldWithDate[0]];
    const answerNotLonger = [answerWithBadDate[0]];
    expect(
      mergePracticeUpdate(
        { ...base, status_history: heldLonger },
        { ...base, status_history: answerNotLonger },
      ).status_history,
    ).toBe(heldLonger);

    const heldWithBadDate = [answerWithBadDate[0]];
    const answerWithDate = [
      heldWithDate[0],
      {
        from: "waiting_documents",
        to: "sending_invoice",
        at: "2026-11-21T12:00:00Z",
        by: null,
      },
    ];
    expect(
      mergePracticeUpdate(
        { ...base, status_history: heldWithBadDate },
        { ...base, status_history: answerWithDate },
      ).status_history,
    ).toBe(answerWithDate);
  });
});

describe("reconciliation after a practice save", () => {
  const refunded: Practice = {
    ...base,
    payment_status: "paid",
    voa_stage: "refunded",
  };

  it.each(["cancelled", "rejected"])(
    "keeps the verified refund on a %s service until the balance is reconciled",
    (status) => {
      const update = { ...base, payment_status: "paid", status } as Practice;
      const saved = mergePracticeUpdate(refunded, update);
      expect(saved.voa_stage).toBe("refunded");
      expect(saved.payment_status).toBe("paid");
      expect(saved.status).toBe(status);
      expect(
        mergePracticeUpdate({ ...base, voa_stage: "blocked" }, update)
          .voa_stage,
      ).toBeUndefined();
    },
  );

  it("does not carry the earlier order over to a different service", () => {
    const changed = { ...base, practice_type_id: 17 };
    expect(
      mergePracticeUpdate(refunded, changed, { service: true }).voa_stage,
    ).toBeUndefined();
    expect(mergePracticeUpdate(refunded, changed).voa_stage).toBe("refunded");
  });
});
