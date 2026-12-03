import { Route, Routes } from "react-router-dom";
import Layout, { PersonalLayout } from "./components/Layout";
import { ApiErrorState, PageSkeleton } from "./components/states";
import { useMe } from "./lib/me";
import PrefToggles from "./components/PrefToggles";
import AnalyticsPage from "./pages/AnalyticsPage";
import ChangelogPage from "./pages/ChangelogPage";
import CopilotPage from "./pages/CopilotPage";
import DashboardPage from "./pages/DashboardPage";
import DataPage from "./pages/DataPage";
import HistoryPage from "./pages/HistoryPage";
import ImportPage from "./pages/ImportPage";
import LoginPage, { ChangePasswordPage } from "./pages/LoginPage";
import MyTimetablePage, { AccountPage } from "./pages/MyTimetablePage";
import PublicViewerPage from "./pages/PublicViewerPage";
import RequestsPage from "./pages/RequestsPage";
import SharePage from "./pages/SharePage";
import TimetablePage from "./pages/TimetablePage";
import UsersPage from "./pages/UsersPage";
import ValidatorPage from "./pages/ValidatorPage";
import SettingsPage from "./pages/SettingsPage";
import StudentsPage from "./pages/StudentsPage";

/** Decides what a visitor sees: login page, forced password change, the teacher/student view, or the staff app.
 *  The backend checks every request on its own; this only chooses the screens. */
function AuthGate() {
  const { me, err, status, loading, needsLogin } = useMe();
  if (needsLogin) return <><PrefToggles floating /><LoginPage /></>;
  if (!me) {
    if (loading) return <div className="p-8"><PageSkeleton cards={3} /></div>;
    return <div className="p-8"><ApiErrorState error={err ?? `HTTP ${status}`} onRetry={() => window.location.reload()} /></div>;
  }
  // No account exists yet (backend "dev" mode): never open the app without signing in — show the first-Admin setup.
  if (me.mode === "dev") return <><PrefToggles floating /><LoginPage /></>;
  if (me.must_change_password) return <><PrefToggles floating /><ChangePasswordPage me={me} forced /></>;
  if (me.role === "teacher" || me.role === "student") {
    return (
      <PersonalLayout me={me}>
        <Routes>
          <Route path="/account" element={<AccountPage me={me} />} />
          <Route path="/changelog" element={<ChangelogPage staff={false} />} />
          <Route path="*" element={<MyTimetablePage me={me} />} />
        </Routes>
      </PersonalLayout>
    );
  }
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/timetable" element={<TimetablePage />} />
        <Route path="/analytics" element={<AnalyticsPage />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/requests" element={<RequestsPage />} />
        <Route path="/share" element={<SharePage />} />
        <Route path="/import" element={<ImportPage />} />
        <Route path="/data" element={<DataPage />} />
        <Route path="/validator" element={<ValidatorPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/students" element={<StudentsPage />} />
        <Route path="/copilot" element={<CopilotPage />} />
        <Route path="/users" element={<UsersPage />} />
        <Route path="/changelog" element={<ChangelogPage staff />} />
        <Route path="/account" element={me.mode === "account" ? <AccountPage me={me} /> : <DashboardPage />} />
        <Route path="*" element={<DashboardPage />} />
      </Routes>
    </Layout>
  );
}

export default function App() {
  return (
    <Routes>
      {/* Public read-only QR viewer: no login, no role headers */}
      <Route path="/v/:token" element={<><PrefToggles floating /><PublicViewerPage /></>} />
      <Route path="*" element={<AuthGate />} />
    </Routes>
  );
}
