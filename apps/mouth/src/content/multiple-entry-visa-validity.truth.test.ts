import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

// Source of record: bali_zero_official_prices_2026.json
// D2 Business: multiple-entry, valid 1, 2 or 5 years. C1 Tourism: 60 days, extendable to 180 in total.
const DIR = join(__dirname, 'articles', 'immigration');
const SLUG = 'multiple-entry-vs-single-entry-visa-indonesia';
const LOCALES = ['', '.id', '.it', '.fr', '.ru'];
const BAD_RANGE = /6\s*(?:-|\u2013|à)\s*12/;
const VALIDITY_LABEL = /^- (Validity|Validité|Validità|Masa berlaku|Срок действия)(?=[\s:])/;

export function d2ValidityLines(body: string): string[] {
  return body.split('\n').filter((l) => VALIDITY_LABEL.test(l));
}
export function c1StayStep(body: string): string[] {
  return body.split('\n').filter((l) => /^3\. /.test(l) && /C1/.test(l));
}
export function validityStatesYears(line: string): boolean {
  return /\b1\b/.test(line) && /\b2\b/.test(line) && /\b5\b/.test(line);
}

describe('multiple-entry vs single-entry guide follows the official price list', () => {
  for (const l of LOCALES) {
    const body = readFileSync(join(DIR, SLUG + l + '.mdx'), 'utf8');
    it('D2 validity states 1, 2 or 5 years (' + (l || 'en') + ')', () => {
      const lines = d2ValidityLines(body);
      expect(lines.length).toBeGreaterThan(0);
      for (const line of lines) expect(line).not.toMatch(BAD_RANGE);
      expect(lines.some(validityStatesYears)).toBe(true);
    });
    it('C1 stay step states 180 days, not 6-12 months (' + (l || 'en') + ')', () => {
      const lines = c1StayStep(body);
      expect(lines.length).toBe(1);
      expect(lines[0]).not.toMatch(BAD_RANGE);
      expect(lines[0]).toMatch(/180/);
    });
  }

  it('guilt and innocence samples', () => {
    expect(BAD_RANGE.test('- Validity: Typically 6-12 months')).toBe(true);
    expect(BAD_RANGE.test('- Validité : généralement 6 à 12 mois')).toBe(true);
    expect(BAD_RANGE.test('- Срок действия: обычно 6–12 месяцев')).toBe(true);
    expect(BAD_RANGE.test('- Validity: 1, 2 or 5 years (multiple entry)')).toBe(false);
    expect(BAD_RANGE.test('up to 180 days in total')).toBe(false);
    expect(validityStatesYears('- Validity: 1, 2 or 5 years (multiple entry)')).toBe(true);
    expect(validityStatesYears('- Validity: 12 months')).toBe(false);
  });
});
