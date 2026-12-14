import React from "react";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type {
  PortalChallengeEntry,
  PortalChallengeResponse,
} from "@/lib/api/dashboard/dashboard.api";
import { ChampionArena } from "./ChampionArena";

/**
 * The CLOSED Round 2 view's money. Backend truth
 * (backend/services/portal/challenge_round2.py::_assign_rank_prizes):
 * members tied on a prize slot carry playoff_pending=true with
 * prize_idr=total_prize_idr=0 until the play-off decides; a member with no
 * reachable slot carries prize_slot=null. Neither may surface as "Rp 0" or a
 * fabricated "Slot #<rank>".
 */

const entry = (
  over: Partial<PortalChallengeEntry> = {},
): PortalChallengeEntry => ({
  member: "member-one",
  display_name: "Member One",
  avatar_url: null,
  department: null,
  is_tax: false,
  is_me: false,
  rank: 1,
  activations: 10,
  invited: 0,
  last_activation_at: null,
  award_tier: null,
  prize_idr: 0,
  tax_bonus_idr: 0,
  total_prize_idr: 0,
  next_tier_threshold: null,
  to_next_tier: null,
  points: 100,
  prize_slot: null,
  september_rank: null,
  playoff_pending: false,
  sprint_points: 30,
  sprint_reached: true,
  ...over,
});

const closedRound = (
  entries: PortalChallengeEntry[],
  over: Partial<PortalChallengeResponse> = {},
): PortalChallengeResponse => ({
  status: "closed",
  round: 2,
  campaign: "Lascia o raddoppia",
  window_start: "2026-09-29T00:00:00+07:00",
  window_end: "2026-10-30T00:00:00+07:00",
  timezone: "Asia/Makassar",
  generated_at: "2026-10-30T01:00:00+07:00",
  tiers: [],
  tax_rules: {
    podium_super_bonus_idr: 0,
    best_tax_fallback_idr: 0,
    best_tax_fallback_threshold: 0,
  },
  team_total_activations: 0,
  team_total_points: entries.reduce((acc, e) => acc + (e.points ?? 0), 0),
  entries,
  recent_activations: [],
  asya_mission: null,
  sprint: null,
  ...over,
});

const arena = (data: PortalChallengeResponse) =>
  render(<ChampionArena data={data} countdown={null} />);

const target = () => screen.getByTestId("champion-target");

describe("a closed round with a winner and the mission reached", () => {
  it("draws the exact IDR amounts and the exact grand total", () => {
    // prize_idr ≠ total_prize_idr on purpose (rank prize + tax bonus): the
    // grand total must sum total_prize_idr, never prize_idr.
    const winner = entry({
      member: "member-one",
      display_name: "Member One",
      rank: 1,
      points: 150,
      prize_slot: 1,
      prize_idr: 5_500_000,
      total_prize_idr: 6_000_000,
      september_rank: 1,
    });
    const second = entry({
      member: "member-two",
      display_name: "Member Two",
      rank: 2,
      points: 120,
    });
    arena(
      closedRound([winner, second], {
        asya_mission: {
          member: "member-mission",
          display_name: "Member Mission",
          avatar_url: null,
          target_points: 60,
          prize_idr: 1_000_000,
          bonus_points: 3,
          mission_bonuses: 20,
          unanswered_requests: 0,
          unreviewed_documents: 0,
          penalty_points: 0,
          points: 60,
          reached: true,
          is_me: false,
        },
      }),
    );
    const grand = screen.getByTestId("champion-grand-bonus");
    expect(grand).toHaveTextContent("Total Bonus Tim Tercapai");
    expect(grand).toHaveTextContent("Rp 7.000.000");
    expect(grand).toHaveTextContent(
      "Podium & Slot 1–4 Rp 6.000.000 · Misi Asya Rp 1.000.000",
    );
    // The winner's podium card and the certificate panel both draw the total.
    expect(screen.getAllByText("Rp 6.000.000")).toHaveLength(2);
    expect(screen.getByText("Bonus Diraih")).toBeInTheDocument();
    expect(within(target()).getByText("Bonus Oktober")).toBeInTheDocument();
    expect(within(target()).getByText("Slot #1")).toBeInTheDocument();
  });
});

describe("a closed round with a tied slot still in play-off", () => {
  const tied = (member: string, name: string) =>
    entry({
      member,
      display_name: name,
      rank: 1,
      points: 100,
      prize_slot: 2,
      prize_idr: 0,
      total_prize_idr: 0,
      playoff_pending: true,
    });

  it("shows no Rp 0 and says the play-off decides the slot bonus", () => {
    arena(
      closedRound([
        tied("member-one", "Member One"),
        tied("member-two", "Member Two"),
      ]),
    );
    expect(screen.queryByText("Rp 0")).toBeNull();
    expect(
      within(target()).getByText(
        "Play-off belum selesai — bonus slot #2 ditentukan setelah play-off.",
      ),
    ).toBeInTheDocument();
    // Each tied podium card carries the slot and the play-off note, no amount.
    expect(screen.getAllByText("Slot #2")).toHaveLength(2);
    expect(screen.getAllByText("Play-off belum selesai")).toHaveLength(2);
    expect(screen.queryByText("Bonus Diraih")).toBeNull();
    expect(screen.queryByTestId("champion-grand-bonus")).toBeNull();
  });
});

describe("a closed round with a member who won no slot", () => {
  it("fabricates no Slot # from the rank and says there is no prize slot", () => {
    arena(
      closedRound([
        entry({ rank: 3, points: 40, prize_slot: null, sprint_reached: true }),
      ]),
    );
    expect(
      within(target()).getByText("Tidak ada slot hadiah"),
    ).toBeInTheDocument();
    expect(within(target()).queryByText(/Slot #/)).toBeNull();
  });
});

describe("the september_rank comparison", () => {
  it("says Tidak ada bonus when the October rank is worse than the September rank", () => {
    arena(
      closedRound([
        entry({
          rank: 3,
          points: 40,
          september_rank: 1,
          prize_slot: null,
          total_prize_idr: 0,
        }),
      ]),
    );
    expect(
      within(target()).getByText(/Tidak ada bonus \(#1 Sep → #\s*3 Okt\)/),
    ).toBeInTheDocument();
  });

  it("shows the slot and the climb when the October rank is better", () => {
    arena(
      closedRound([
        entry({
          rank: 1,
          points: 150,
          september_rank: 3,
          prize_slot: 1,
          prize_idr: 6_000_000,
          total_prize_idr: 6_000_000,
        }),
      ]),
    );
    expect(within(target()).queryByText(/Tidak ada bonus/)).toBeNull();
    expect(within(target()).getByText("Slot #1")).toBeInTheDocument();
    expect(screen.getByText(/Naik #3 Sep → #1 Okt/)).toBeInTheDocument();
  });

  it("never mentions September when september_rank is null", () => {
    arena(
      closedRound([
        entry({
          rank: 2,
          points: 90,
          september_rank: null,
          prize_slot: 2,
          prize_idr: 3_500_000,
          total_prize_idr: 3_500_000,
        }),
      ]),
    );
    expect(within(target()).getByText("Slot #2")).toBeInTheDocument();
    expect(screen.queryByText(/Tidak ada bonus/)).toBeNull();
    expect(screen.queryByText(/Sep →/)).toBeNull();
  });
});

describe("a contradiction between the rank rule and the server amount", () => {
  it("lets the non-zero server amount win: no Tidak ada bonus next to it", () => {
    arena(
      closedRound([
        entry({
          rank: 3,
          points: 60,
          september_rank: 1,
          prize_slot: 3,
          prize_idr: 2_000_000,
          total_prize_idr: 2_000_000,
        }),
      ]),
    );
    expect(screen.getAllByText("Rp 2.000.000").length).toBeGreaterThan(0);
    expect(within(target()).getByText("Slot #3")).toBeInTheDocument();
    expect(screen.queryByText(/Tidak ada bonus/)).toBeNull();
  });
});
