"use client";

import { PortalDoor } from "@/components/portal/door/PortalDoor";
import { SignInForm } from "@/components/portal/door/SignInForm";

export default function UpgradedLoginPage() {
  return (
    <PortalDoor>
      <SignInForm />
    </PortalDoor>
  );
}
