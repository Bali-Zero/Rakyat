import { setAsideReason } from "./useSetAsideLabel";

const SELECTED = "bg-[var(--cc-sel)]";

const tiles = [
  {
    label: "Client's tax money. We pay the tax office for them",
    reason: "Client's tax money",
    field: "Client (optional)",
  },
  {
    label: "Payment for a case not in Kita yet",
    reason: "Case not in Kita yet",
    field: "Client (optional)",
  },
  {
    label: "Refund or move between our accounts",
    reason: "Refund or internal move",
    field: "Note (optional)",
  },
  {
    label: "Bank interest or other",
    reason: "Bank interest or other",
    field: "Note (optional)",
  },
] as const;

export type Classification = { tile: string; detail: string };
export const emptyClassification: Classification = { tile: "", detail: "" };

export const PRESELECTION_NOTE =
  "Picked for you: the amount is not a whole thousand rupiah.";

const BANK_INTEREST = /\b(?:bunga|interest|jasa\s+giro)\b/i;

/**
 * What the form starts with for a transfer nothing can be proposed for. An amount that is not a
 * whole thousand rupiah is most likely the client's tax money (of 1272 invoices of 2026 only 6
 * are not a whole thousand; many unmatched transfers are 98% of a round price, net of PPh23,
 * which are invoices, so "not a multiple of 100,000" would be wrong), unless the bank line names
 * bank interest. Nothing is recorded until she presses the button.
 */
export function preselectedClassification(
  item: { amount_idr: number; applied_idr?: number; description: string },
  nothingProposed: boolean,
): Classification {
  if (!nothingProposed) return emptyClassification;
  const left = item.amount_idr - (item.applied_idr ?? 0);
  if (left % 1000 === 0) return emptyClassification;
  if (BANK_INTEREST.test(item.description)) return emptyClassification;
  return { tile: tiles[0].reason, detail: "" };
}

export function classificationReason(
  { tile, detail }: Classification,
  agent: string | null,
) {
  if (tile === "agent" && agent) return setAsideReason(agent);
  const choice = tiles.find((choice) => choice.reason === tile);
  if (!choice) return "";
  const suffix = Array.from(detail.trim().replace(/\s+/g, " "))
    .slice(0, 198 - choice.reason.length)
    .join("");
  return suffix ? choice.reason + ": " + suffix : choice.reason;
}

export function TransferClassification({
  agent,
  draft,
  onChange,
  locked,
}: {
  agent: string | null;
  draft: Classification;
  onChange: (next: Classification) => void;
  locked: boolean;
}) {
  const selected = tiles.find((choice) => choice.reason === draft.tile);
  const choices = agent
    ? [...tiles, { reason: "agent", label: `Money of ${agent}'s clients` }]
    : tiles;
  return (
    <div data-testid="cc-ignore-form" className="space-y-3">
      <h3 id="cc-classification" className="font-semibold">
        What is this money?
      </h3>
      <div
        role="radiogroup"
        aria-labelledby="cc-classification"
        className="grid gap-2 lg:grid-cols-2"
      >
        {choices.map((choice) => (
          <label
            key={choice.reason}
            className={`flex min-w-0 items-start gap-3 rounded-xl border border-[var(--cc-edge)] p-3 text-sm ${draft.tile === choice.reason ? SELECTED : ""}`}
          >
            <input
              type="radio"
              name="cc-classification"
              className="mt-1"
              checked={draft.tile === choice.reason}
              disabled={locked}
              onChange={() => onChange({ tile: choice.reason, detail: "" })}
            />
            {choice.label}
          </label>
        ))}
      </div>
      {selected && (
        <label className="block text-sm">
          {selected.field}
          <input
            className="mt-1 block h-10 w-full rounded-[10px] border border-[var(--cc-line-control)] bg-[var(--cc-card)] px-3"
            value={draft.detail}
            maxLength={198 - selected.reason.length}
            disabled={locked}
            onChange={(event) =>
              onChange({ ...draft, detail: event.target.value })
            }
          />
        </label>
      )}
    </div>
  );
}
