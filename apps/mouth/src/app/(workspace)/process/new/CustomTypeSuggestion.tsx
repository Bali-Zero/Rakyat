"use client";

import { Button } from "@/components/ui/button";
import type { TypeSuggestion } from "@/lib/practice-type-suggest";

interface Props {
  suggestion: TypeSuggestion;
  onPick: (categoryCode: string, serviceCode: string) => void;
  disabled?: boolean;
}

export function CustomTypeSuggestion({ suggestion, onPick, disabled }: Props) {
  const { candidates, tooMany } = suggestion;
  if (candidates.length === 0 && !tooMany) return null;

  return (
    <div
      className="p-3 rounded-lg border border-[var(--border)] text-sm space-y-2"
      data-testid="custom-type-suggestion"
    >
      {tooMany ? (
        <p className="text-[var(--foreground-muted)]">
          Several services match {tooMany}: pick one in Service
        </p>
      ) : candidates.length === 1 ? (
        <div className="flex items-center justify-between gap-3">
          <p>
            Looks like <span className="font-medium">{candidates[0].name}</span>
          </p>
          <Button
            type="button"
            variant="outline"
            disabled={disabled}
            onClick={() =>
              onPick(candidates[0].categoryCode, candidates[0].code)
            }
          >
            Use that type
          </Button>
        </div>
      ) : (
        <>
          <p>Looks like one of these</p>
          <div className="flex flex-wrap gap-2">
            {candidates.map((c) => (
              <Button
                key={c.code}
                type="button"
                variant="outline"
                disabled={disabled}
                onClick={() => onPick(c.categoryCode, c.code)}
              >
                {c.name}
              </Button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
