import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles/business");
const VIDEO_MANIFEST_PATH = path.resolve(__dirname, "../data/video-manifest.json");
const LOCALES = ["", ".it", ".id", ".fr", ".ru"] as const;

describe("Round-2 normative truth guards (alcohol SKPL/NPPBKC, UU 40/2007 60-day creditor period, offshore TSP)", () => {
  it.each(LOCALES)(
    "restaurant-business-guide%s uses accurate Perpres 74/2013 & Permendag 33/2025 alcohol classes (SKPL + NPPBKC) without inverted SIUP-MB table",
    (locale) => {
      const raw = fs.readFileSync(
        path.join(ARTICLES_ROOT, `restaurant-business-guide${locale}.mdx`),
        "utf8",
      );
      expect(raw).not.toMatch(/SIUP-MB\s+[ABC]/);
      expect(raw).not.toMatch(/SIUP for trading/);
      expect(raw).toMatch(/Golongan A/);
      expect(raw).toMatch(/Golongan B/);
      expect(raw).toMatch(/Golongan C/);
      expect(raw).toMatch(/SKPL-A/);
      expect(raw).toMatch(/NPPBKC/);
    },
  );

  it.each(LOCALES)(
    "pt-pma-closure-dissolution%s states the 60-day creditor claim period (UU 40/2007 Pasal 147(3)) and CoreTax Penghapusan NPWP ceiling",
    (locale) => {
      const raw = fs.readFileSync(
        path.join(ARTICLES_ROOT, `pt-pma-closure-dissolution${locale}.mdx`),
        "utf8",
      );
      expect(raw).not.toMatch(/30-day (?:creditor )?claim|claims within 30 days|have 30 days from the newspaper/i);
      expect(raw).not.toMatch(/reclamo(?: creditori di)? 30 giorni|pretesa di 30 giorni|periodo di 30 giorni per le pretese|pretese entro 30 giorni|hanno 30 giorni/i);
      expect(raw).not.toMatch(/klaim kreditur 30 hari|tagihan selama 30 hari|Tagihan 30 Hari|tagihan dalam waktu 30 hari|waktu 30 hari sejak/i);
      expect(raw).not.toMatch(/réclamation(?: des créanciers)? de 30 jours|délai de 30 jours pour la réclamation|créances dans les 30 jours|ont 30 jours/i);
      expect(raw).not.toMatch(/30-дневный (?:период|срок)|требования в течение 30 дней|имеют 30 дней/i);
      expect(raw).not.toMatch(/\|\s*3\.[^|\n]+\|\s*30\+/);
      expect(raw).toMatch(/147\(3\)|147 ayat \(3\)/);
      expect(raw).toMatch(/Penghapusan NPWP/);
      expect(raw).toMatch(/Formulir H/);
      expect(raw).toMatch(/E25B/);
    },
  );

  it("video-manifest.json P6 permit-ending-exit names offshore TSP rather than Exit Re-entry Permit", () => {
    const manifest = JSON.parse(fs.readFileSync(VIDEO_MANIFEST_PATH, "utf8")) as Array<{
      slug: string;
      description: string;
      actionCue: string;
    }>;
    const p6 = manifest.find((item) => item.slug === "permit-ending-exit");
    expect(p6).toBeDefined();
    expect(p6!.description).toContain("Termination of Stay Permit (TSP)");
    expect(p6!.description).not.toMatch(/Exit Re-entry Permit/i);
    expect(p6!.description.length).toBeGreaterThanOrEqual(50);
    expect(p6!.description.length).toBeLessThanOrEqual(155);
    expect(p6!.actionCue).toContain("Termination of Stay Permit (TSP / Offshore EPO)");
    expect(p6!.actionCue).not.toMatch(/Exit Re-entry Permit/i);
  });
});
