"use client";

import { createContext } from "react";

// Information only. Checkout reads the server flag again on its own request.
export const PaymentAvailability = createContext(false);
