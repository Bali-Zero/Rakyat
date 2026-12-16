import { describe, expect, it } from 'vitest';

import {
  CALLING_VISA_COUNTRIES,
  GUARANTOR_REQUIRED_COUNTRIES,
  isCallingVisa,
  isGuarantorRequired,
} from './nationalities';

describe('calling visa countries', () => {
  it('are the seven of the decree', () => {
    expect([...CALLING_VISA_COUNTRIES].sort()).toEqual([
      'Afghanistan',
      'Guinea',
      'Israel',
      'Liberia',
      'Nigeria',
      'North Korea',
      'Somalia',
    ]);
  });

  it('gives Guinea the answer of Nigeria', () => {
    expect(isCallingVisa('Guinea')).toBe(true);
    expect(isCallingVisa('Guinea')).toBe(isCallingVisa('Nigeria'));
    expect(isGuarantorRequired('Guinea')).toBe(isGuarantorRequired('Nigeria'));
    expect(isGuarantorRequired('Guinea')).toBe(false);
  });

  it.each(['Guinea-Bissau', 'Equatorial Guinea', 'Papua New Guinea', 'guinea', 'Guinean', ' Guinea'])(
    'does not match %s',
    (name) => {
      expect(isCallingVisa(name)).toBe(false);
      expect(isGuarantorRequired(name)).toBe(false);
    },
  );

  it('keeps a calling visa country out of the guarantor list', () => {
    for (const country of CALLING_VISA_COUNTRIES) {
      expect(GUARANTOR_REQUIRED_COUNTRIES.has(country)).toBe(false);
    }
  });
});
