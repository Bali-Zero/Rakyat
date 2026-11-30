"use client";

import { useEffect, useState } from "react";

import { getCapabilities, type HrCapabilities } from "@/lib/api/hr/hr";

/** A failed or pending read grants nothing: the member view is the floor. */
export const NO_CAPABILITIES: HrCapabilities = {
  hr_admin: false,
  accounting_admin: false,
  has_employee_record: false,
  people_scope: null,
  hr_edit: false,
  hr_card_write: false,
  hr_payroll_write: false,
  member_desk_view: false,
};

export interface HrCapabilitiesState {
  capabilities: HrCapabilities;
  loaded: boolean;
  /** The read failed: the member view is shown, but nothing is known. */
  failed: boolean;
}

/**
 * What the signed-in member may see in the HR & accounting space, as answered
 * by the backend predicates that guard the routes themselves.
 */
export function useHrCapabilities(
  options: { enabled?: boolean } = {},
): HrCapabilitiesState {
  const { enabled = true } = options;
  const [state, setState] = useState<HrCapabilitiesState>({
    capabilities: NO_CAPABILITIES,
    loaded: false,
    failed: false,
  });

  useEffect(() => {
    if (!enabled) return;
    let mounted = true;
    getCapabilities()
      .then((capabilities) => {
        if (mounted) setState({ capabilities, loaded: true, failed: false });
      })
      .catch(() => {
        if (mounted)
          setState({
            capabilities: NO_CAPABILITIES,
            loaded: true,
            failed: true,
          });
      });
    return () => {
      mounted = false;
    };
  }, [enabled]);

  return state;
}
