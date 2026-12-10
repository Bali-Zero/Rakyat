import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const prefsHook = vi.fn();
const profileWaPhone = vi.fn<() => string | null>();

vi.mock("@/hooks/useNotificationPrefs", () => ({
  useNotificationPrefs: () => prefsHook(),
}));
vi.mock("@/hooks/usePortalProfileWaPhone", () => ({
  usePortalProfileWaPhone: () => profileWaPhone(),
}));

import { NotificationSettings } from "./NotificationSettings";

function mockPrefs(wa_phone: string | null) {
  const updatePrefs = vi.fn().mockResolvedValue(null);
  prefsHook.mockReturnValue({
    data: { email_enabled: true, wa_enabled: false, wa_phone },
    migrationMissing: false,
    isLoading: false,
    error: undefined,
    mutate: vi.fn(),
    updatePrefs,
    isUpdating: false,
  });
  return updatePrefs;
}

describe("NotificationSettings — leaving the WhatsApp field saves only changes", () => {
  beforeEach(() => {
    prefsHook.mockReset();
    profileWaPhone.mockReset();
    profileWaPhone.mockReturnValue(null);
  });

  it("does not save a number pre-filled from the profile that the client did not change", () => {
    profileWaPhone.mockReturnValue("6289000000000");
    const updatePrefs = mockPrefs(null);
    render(<NotificationSettings />);

    fireEvent.blur(screen.getByLabelText(/whatsapp number/i));
    expect(updatePrefs).toHaveBeenCalledTimes(0);
  });

  it("does not save the already-saved number when the field is left untouched", () => {
    const updatePrefs = mockPrefs("6289000000001");
    render(<NotificationSettings />);

    fireEvent.blur(screen.getByLabelText(/whatsapp number/i));
    expect(updatePrefs).toHaveBeenCalledTimes(0);
  });

  it("does not save when the client retypes the saved number in another format", () => {
    const updatePrefs = mockPrefs("6289000000001");
    render(<NotificationSettings />);

    const phone = screen.getByLabelText(/whatsapp number/i);
    fireEvent.change(phone, { target: { value: "+62 890-0000-0001" } });
    fireEvent.blur(phone);
    expect(updatePrefs).toHaveBeenCalledTimes(0);
  });

  it("does not save an empty field when nothing is saved", () => {
    const updatePrefs = mockPrefs(null);
    render(<NotificationSettings />);

    fireEvent.blur(screen.getByLabelText(/whatsapp number/i));
    expect(updatePrefs).toHaveBeenCalledTimes(0);
  });

  it("saves once when the client changes the number and leaves the field", () => {
    const updatePrefs = mockPrefs("6289000000001");
    render(<NotificationSettings />);

    const phone = screen.getByLabelText(/whatsapp number/i);
    fireEvent.change(phone, { target: { value: "+62 890-0000-0002" } });
    fireEvent.blur(phone);
    expect(updatePrefs).toHaveBeenCalledTimes(1);
    expect(updatePrefs).toHaveBeenCalledWith({
      email_enabled: true,
      wa_enabled: false,
      wa_phone: "6289000000002",
    });
  });

  it("saves once when the client edits the pre-filled profile number", () => {
    profileWaPhone.mockReturnValue("6289000000000");
    const updatePrefs = mockPrefs(null);
    render(<NotificationSettings />);

    const phone = screen.getByLabelText(/whatsapp number/i);
    fireEvent.change(phone, { target: { value: "6289000000003" } });
    fireEvent.blur(phone);
    expect(updatePrefs).toHaveBeenCalledTimes(1);
  });

  it("still saves a cleared number so the client can remove it", () => {
    const updatePrefs = mockPrefs("6289000000001");
    render(<NotificationSettings />);

    const phone = screen.getByLabelText(/whatsapp number/i);
    fireEvent.change(phone, { target: { value: "" } });
    fireEvent.blur(phone);
    expect(updatePrefs).toHaveBeenCalledTimes(1);
    expect(updatePrefs).toHaveBeenCalledWith({
      email_enabled: true,
      wa_enabled: false,
      wa_phone: null,
    });
  });
});
