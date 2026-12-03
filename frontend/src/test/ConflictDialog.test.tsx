import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConflictDialog } from "../components/ConflictDialog";

describe("ConflictDialog", () => {
  it("shows both versions and lets the doctor keep theirs", async () => {
    const keep = vi.fn();
    render(
      <ConflictDialog open title="Course in Hospital" mine="My edit" theirs="Other device edit" onKeepMine={keep} onUseTheirs={vi.fn()} onCombine={vi.fn()} />,
    );
    expect(screen.getByText("My edit")).toBeInTheDocument();
    expect(screen.getByText("Other device edit")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Keep my version" }));
    expect(keep).toHaveBeenCalled();
  });
});
