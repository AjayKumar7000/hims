import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

// Fake server: signed in until /api/auth/logout is called.
let signedIn = true;
vi.mock("../api/client", () => {
  class ApiError extends Error {
    constructor(public status: number, message = "error") {
      super(message);
    }
  }
  return {
    ApiError,
    setSessionExpiredHandler: () => {},
    refreshSession: async () => false,
    api: {
      get: async (path: string) => {
        if (path === "/api/auth/me") {
          if (!signedIn) throw new ApiError(401);
          return { id: "1", full_name: "Dr Test", permissions: [], must_change_password: false };
        }
        return { idle_timeout_minutes: 15 };
      },
      post: async (path: string) => {
        if (path === "/api/auth/logout") signedIn = false;
      },
    },
  };
});
vi.mock("../lib/offlineDrafts", () => ({ clearAllDrafts: async () => {} }));

import { AuthProvider, useAuth } from "../auth/AuthContext";

function Probe() {
  const { user, loading, logout } = useAuth();
  if (loading) return <p>loading</p>;
  return (
    <div>
      <p>{user ? `signed in as ${user.full_name}` : "signed out"}</p>
      <button onClick={() => logout()}>Sign out</button>
    </div>
  );
}

describe("sign out", () => {
  beforeEach(() => {
    signedIn = true;
  });

  it("shows the user as signed out after clicking Sign out", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <Probe />
        </AuthProvider>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("signed in as Dr Test")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(screen.getByText("signed out")).toBeInTheDocument());
  });
});
