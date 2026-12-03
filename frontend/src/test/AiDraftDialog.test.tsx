import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { AiDraft } from "../api/types";

const put = vi.fn(async () => ({}));
vi.mock("../api/client", () => ({
  ApiError: class extends Error {
    status = 0;
  },
  api: { put: (...args: unknown[]) => put(...(args as [])) },
}));

import { AiDraftDialog } from "../components/AiDraftDialog";

const draft: AiDraft = {
  model: "llama3.1:8b",
  missing: ["Course in hospital is empty."],
  conflicts: ["Amlodipine is in the plan but not in drug history."],
  suggestions: [
    {
      key: "drug_history",
      title: "Drug History",
      original: "tab metformin 500mg BD",
      suggestion: "- Tab. Metformin 500 mg BD\n- Tab. Amlodipine 5 mg OD",
      version: 3,
      unsupported_numbers: ["5"],
      omitted_numbers: ["250"],
    },
  ],
};

describe("AI draft review", () => {
  it("shows warnings and saves only after Accept", async () => {
    const onSaved = vi.fn();
    render(<AiDraftDialog admissionId="adm-1" draft={draft} onClose={() => {}} onSaved={onSaved} />);

    expect(screen.getByText("Course in hospital is empty.")).toBeInTheDocument();
    expect(screen.getByText(/Amlodipine is in the plan/)).toBeInTheDocument();
    expect(screen.getByText(/not in your notes/)).toBeInTheDocument();
    expect(screen.getByText(/left out/)).toBeInTheDocument();
    expect(put).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: /Accept/ }));
    await waitFor(() => expect(screen.getByText("Saved")).toBeInTheDocument());
    expect(put).toHaveBeenCalledWith("/api/admissions/adm-1/sections/drug_history", {
      text: draft.suggestions[0].suggestion,
      version: 3,
    });
    expect(onSaved).toHaveBeenCalled();
  });
});
