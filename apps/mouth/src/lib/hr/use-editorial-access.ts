"use client";

import { useEffect, useState } from "react";

import {
  getEditorialAccess,
  type EditorialAccess,
} from "@/lib/api/hr/editorial";

/** A failed or pending read grants nothing. */
export const NO_EDITORIAL_ACCESS: EditorialAccess = {
  can_contribute: false,
  can_review: false,
  can_configure: false,
};

export function useEditorialAccess(): {
  access: EditorialAccess;
  loaded: boolean;
  failed: boolean;
} {
  const [state, setState] = useState({
    access: NO_EDITORIAL_ACCESS,
    loaded: false,
    failed: false,
  });

  useEffect(() => {
    let mounted = true;
    Promise.resolve()
      .then(getEditorialAccess)
      .then((access) => {
        if (mounted) setState({ access, loaded: true, failed: false });
      })
      .catch(() => {
        if (mounted)
          setState({
            access: NO_EDITORIAL_ACCESS,
            loaded: true,
            failed: true,
          });
      });
    return () => {
      mounted = false;
    };
  }, []);

  return state;
}
