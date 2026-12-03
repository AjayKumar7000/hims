import type { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth/AuthContext";
import { Layout } from "./components/Layout";
import { Card, PageTitle, Spinner } from "./components/ui";
import { AddPatientPage } from "./pages/AddPatient";
import { AdmissionPage } from "./pages/Admission";
import { AdminAuditPage } from "./pages/admin/Audit";
import { AdminSettingsPage } from "./pages/admin/Settings";
import { AdminUsersPage } from "./pages/admin/Users";
import { HomePage } from "./pages/Home";
import { LoginPage } from "./pages/Login";
import { PatientsPage } from "./pages/Patients";
import { ChangePasswordForm, ProfilePage } from "./pages/Profile";
import { RegisterPage } from "./pages/Register";
import { VerifyPage } from "./pages/Verify";

function RequireAuth({ children, permission }: { children: ReactNode; permission?: string }) {
  const { user, loading, can } = useAuth();
  const loc = useLocation();
  if (loading) return <Spinner />;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  if (user.must_change_password && loc.pathname !== "/change-password") return <Navigate to="/change-password" replace />;
  if (permission && !can(permission)) return <Navigate to="/" replace />;
  return <>{children}</>;
}

function ForcedPasswordChange() {
  return (
    <div className="mx-auto max-w-md">
      <PageTitle title="Choose a new password" subtitle="Your password was reset by the administrator. Please choose your own." />
      <Card>
        <ChangePasswordForm onDone={() => (window.location.href = "/")} />
      </Card>
    </div>
  );
}

export default function App() {
  const { user, loading } = useAuth();
  return (
    <Routes>
      <Route path="/login" element={!loading && user ? <Navigate to="/" replace /> : <LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/verify/:code" element={<VerifyPage />} />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route path="/" element={<HomePage />} />
        <Route path="/change-password" element={<ForcedPasswordChange />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="/patients" element={<RequireAuth permission="patients.read_own"><PatientsPage /></RequireAuth>} />
        <Route path="/patients/new" element={<RequireAuth permission="patients.create"><AddPatientPage /></RequireAuth>} />
        <Route path="/admissions/:id" element={<RequireAuth permission="patients.read_own"><AdmissionPage /></RequireAuth>} />
        <Route path="/admin/users" element={<RequireAuth permission="users.manage"><AdminUsersPage /></RequireAuth>} />
        <Route path="/admin/audit" element={<RequireAuth permission="audit.read"><AdminAuditPage /></RequireAuth>} />
        <Route path="/admin/settings" element={<RequireAuth permission="settings.manage"><AdminSettingsPage /></RequireAuth>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
