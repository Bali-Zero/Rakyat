import { describe, it, expect, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { ChatSidebar, ChatSidebarProps } from "./ChatSidebar";

// Mock next/navigation
vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: vi.fn(),
  }),
}));

describe("ChatSidebar", () => {
  const mockConversations = [
    { id: 1, title: "Test Conversation", created_at: new Date().toISOString() },
    { id: 2, title: null, created_at: new Date().toISOString() },
  ];

  const defaultProps: ChatSidebarProps = {
    isOpen: true,
    onClose: vi.fn(),
    onNewChat: vi.fn(),
    onConversationClick: vi.fn(),
    onSearchDocsOpen: vi.fn(),
    conversations: mockConversations,
    currentConversationId: null,
    isLoading: false,
  };

  it("renders conversation titles correctly", () => {
    render(<ChatSidebar {...defaultProps} />);
    expect(screen.getByText("Test Conversation")).toBeInTheDocument();
    expect(screen.getByText("Untitled")).toBeInTheDocument();
  });

  it("offers no way to delete a conversation: they are kept", () => {
    render(<ChatSidebar {...defaultProps} />);
    const list = screen.getByRole("list", { name: "Recent Chats" });
    expect(
      within(list)
        .getAllByRole("button")
        .map((button) => button.textContent),
    ).toEqual(["Test Conversation", "Untitled"]);
    expect(
      screen.queryByRole("button", { name: /delete|clear|remove/i }),
    ).toBeNull();
  });

  it("has a close button with a matching title attribute", () => {
    render(<ChatSidebar {...defaultProps} />);
    const closeButton = screen.getByLabelText("Close sidebar");
    expect(closeButton).toBeInTheDocument();
    expect(closeButton).toHaveAttribute("title", "Close sidebar");
  });

  it("applies the inert attribute to the aside element when isOpen is false", () => {
    const { container } = render(
      <ChatSidebar {...defaultProps} isOpen={false} />,
    );
    const aside = container.querySelector("aside");
    expect(aside).toBeInTheDocument();
    expect(aside).toHaveAttribute("inert");
  });

  it("does not apply the inert attribute to the aside element when isOpen is true", () => {
    const { container } = render(
      <ChatSidebar {...defaultProps} isOpen={true} />,
    );
    const aside = container.querySelector("aside");
    expect(aside).toBeInTheDocument();
    expect(aside).not.toHaveAttribute("inert");
  });

  it("buttons have type='button'", () => {
    render(<ChatSidebar {...defaultProps} />);

    const buttons = screen.getAllByRole("button");
    buttons.forEach((button) => {
      expect(button).toHaveAttribute("type", "button");
    });
  });
});
