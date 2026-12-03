import { ClipboardList, Home, LogOut, Settings, ShieldCheck, UserCircle, UserPlus, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { cx } from "./ui";

export function Layout() {
  const { user, logout, can, options } = useAuth();
  const [online, setOnline] = useState(navigator.onLine);
  useEffect(() => {
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);

  const isAdmin = can("users.manage");
  const links = [
    { to: "/", label: "Home", icon: Home, show: true, end: true },
    { to: "/patients/new", label: "Add Patient", icon: UserPlus, show: can("patients.create") },
    { to: "/patients", label: "Patients", icon: ClipboardList, show: can("patients.read_own"), end: true },
    { to: "/admin/users", label: "Doctors", icon: Users, show: isAdmin },
    { to: "/admin/audit", label: "Audit Log", icon: ShieldCheck, show: can("audit.read") },
    { to: "/admin/settings", label: "Settings", icon: Settings, show: can("settings.manage") },
  ].filter((l) => l.show);

  return (
    <div className="min-h-screen pb-20 sm:pb-0">
      <header className="sticky top-0 z-40 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3">
          <div className="flex min-w-0 items-center gap-3">
            <img src="/icon.svg" alt="" className="h-8 w-8" />
            <div className="min-w-0">
              <div className="text-sm font-semibold leading-tight text-brand-700">HIMS</div>
              <div className="truncate text-xs text-slate-500">{options?.hospital_name}</div>
            </div>
          </div>
          <nav className="hidden items-center gap-1 sm:flex">
            {links.map((l) => (
              <NavLink
                key={l.to}
                to={l.to}
                end={l.end}
                className={({ isActive }) =>
                  cx("rounded-lg px-3 py-2 text-sm font-medium", isActive ? "bg-brand-50 text-brand-700" : "text-slate-600 hover:bg-slate-100")
                }
              >
                {l.label}
              </NavLink>
            ))}
          </nav>
          <div className="flex items-center gap-1">
            <NavLink to="/profile" className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm text-slate-700 hover:bg-slate-100" title="My profile">
              <UserCircle className="h-5 w-5" />
              <span className="hidden max-w-[10rem] truncate md:inline">{user?.full_name}</span>
            </NavLink>
            <button
              onClick={() => logout()}
              className="rounded-lg p-2 text-slate-600 hover:bg-slate-100"
              title="Sign out"
              aria-label="Sign out"
            >
              <LogOut className="h-5 w-5" />
            </button>
          </div>
        </div>
        {!online && (
          <div className="bg-amber-100 px-4 py-1.5 text-center text-xs font-medium text-amber-900">
            You are offline. Your typing is kept on this device and will sync when you are back online.
          </div>
        )}
      </header>
      <main className="mx-auto max-w-6xl px-4 py-5">
        <Outlet />
      </main>
      {/* Bottom navigation on phones */}
      <nav className="fixed inset-x-0 bottom-0 z-40 flex border-t border-slate-200 bg-white sm:hidden">
        {links.slice(0, 4).map((l) => (
          <NavLink
            key={l.to}
            to={l.to}
            end={l.end}
            className={({ isActive }) =>
              cx("flex flex-1 flex-col items-center gap-0.5 py-2 text-[11px]", isActive ? "text-brand-700" : "text-slate-500")
            }
          >
            <l.icon className="h-5 w-5" />
            {l.label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
