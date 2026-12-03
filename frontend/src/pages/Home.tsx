import { useQuery } from "@tanstack/react-query";
import { ClipboardList, Settings, ShieldCheck, UserPlus, Users } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";

function BigLink({ to, title, text, icon: Icon, badge }: { to: string; title: string; text: string; icon: typeof UserPlus; badge?: number }) {
  return (
    <Link
      to={to}
      className="group relative flex items-center gap-4 rounded-2xl bg-white p-6 shadow-sm ring-1 ring-slate-200 transition hover:shadow-md hover:ring-brand-200 sm:flex-col sm:items-start sm:p-8"
    >
      <span className="rounded-xl bg-brand-50 p-3 text-brand-700 group-hover:bg-brand-100">
        <Icon className="h-8 w-8" />
      </span>
      <span>
        <span className="block text-lg font-semibold text-slate-900">{title}</span>
        <span className="block text-sm text-slate-500">{text}</span>
      </span>
      {!!badge && <span className="absolute right-4 top-4 rounded-full bg-red-600 px-2 py-0.5 text-xs font-semibold text-white">{badge}</span>}
    </Link>
  );
}

export function HomePage() {
  const { user, can } = useAuth();
  const isAdmin = can("users.manage");
  const counts = useQuery({
    queryKey: ["user-counts"],
    queryFn: () => api.get<Record<string, number>>("/api/admin/users/counts"),
    enabled: isAdmin,
  });

  return (
    <div>
      <h1 className="mb-1 text-xl font-semibold text-slate-900 sm:text-2xl">Welcome, {user?.full_name}</h1>
      <p className="mb-6 text-sm text-slate-500">{isAdmin ? "Administrator" : user?.department || "Doctor"}</p>
      <div className="grid gap-4 sm:grid-cols-2">
        {can("patients.create") && <BigLink to="/patients/new" title="Add Patient" text="Register an admission and upload notes" icon={UserPlus} />}
        {can("patients.read_own") && <BigLink to="/patients" title="Patients" text="View, edit and finalise discharge summaries" icon={ClipboardList} />}
        {isAdmin && <BigLink to="/admin/users" title="Doctor accounts" text="Approve or manage doctors" icon={Users} badge={counts.data?.PENDING} />}
        {can("audit.read") && <BigLink to="/admin/audit" title="Audit log" text="Who did what, and when" icon={ShieldCheck} />}
        {can("settings.manage") && <BigLink to="/admin/settings" title="Settings" text="Hospital details, letterhead, options" icon={Settings} />}
      </div>
    </div>
  );
}
