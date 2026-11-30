import type { ReactNode } from 'react'
import { BrowserRouter, Link, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'

import { AdminAuditPage } from '../features/admin/AdminAuditPage'
import { AdminLayout } from '../features/admin/AdminLayout'
import { AdminOverviewPage } from '../features/admin/AdminOverviewPage'
import { AdminUserPage } from '../features/admin/AdminUserPage'
import { AdminUsersPage } from '../features/admin/AdminUsersPage'

import { ForgotPasswordPage } from '../features/auth/ForgotPasswordPage'
import { AuthLayout } from '../features/auth/AuthLayout'
import { LoginPage } from '../features/auth/LoginPage'
import { MfaPage } from '../features/auth/MfaPage'
import { RegisterPage } from '../features/auth/RegisterPage'
import { ResetPasswordPage } from '../features/auth/ResetPasswordPage'
import { DiaryEditorPage, DiaryNewPage } from '../features/diary/DiaryEditorPage'
import { DiaryEntryPage } from '../features/diary/DiaryEntryPage'
import { DiaryIndexPage } from '../features/diary/DiaryIndexPage'
import { DiaryTagsPage } from '../features/diary/DiaryTagsPage'
import { DashboardPage } from '../features/dashboard/DashboardPage'
import { AccountsPage } from '../features/finance/AccountsPage'
import { AnalyticsPage } from '../features/finance/AnalyticsPage'
import { FinanceOverviewPage } from '../features/finance/FinanceOverviewPage'
import { LedgerPage } from '../features/finance/LedgerPage'
import { PlanPage } from '../features/finance/PlanPage'
import { DataPage } from '../features/settings/DataPage'
import { PreferencesPage } from '../features/settings/PreferencesPage'
import { ProfilePage } from '../features/settings/ProfilePage'
import { SecurityPage } from '../features/settings/SecurityPage'
import { SettingsLayout } from '../features/settings/SettingsLayout'
import { TaskCategoriesPage } from '../features/tasks/TaskCategoriesPage'
import { TasksPage } from '../features/tasks/TasksPage'
import { AppShell } from './shell/AppShell'
import { SessionProvider, useSession } from './session'

function ProtectedShell() {
  const { user, loading } = useSession()
  const location = useLocation()

  if (loading) {
    return <div className="min-h-dvh bg-paper" aria-busy="true" />
  }
  if (!user) {
    return <Navigate to="/auth/login" replace state={{ from: location.pathname }} />
  }

  return (
    <AppShell>
      <Outlet />
    </AppShell>
  )
}

function RequireAdmin({ children }: { children: ReactNode }) {
  const { user } = useSession()
  if (!user) {
    return <Navigate to="/auth/login" replace />
  }
  if (user.role !== 'admin') {
    return <Navigate to="/settings/profile" replace />
  }
  return children
}

function NotFoundPage() {
  return (
    <div className="mx-auto w-full max-w-[820px] px-5 pb-16 pt-16 md:px-10">
      <p className="eyebrow">404</p>
      <h1 className="display mt-3 text-[40px] text-ink">Nothing here.</h1>
      <p className="mt-3 max-w-[46ch] text-[14px] leading-relaxed text-muted">
        This address belongs to no page in the notebook, or to one that has not been built
        yet.
      </p>
      <Link
        to="/"
        className="mt-8 inline-block border-t border-rule pt-5 text-[13px] text-ink underline underline-offset-4"
      >
        Back to Today
      </Link>
    </div>
  )
}

export function App() {
  return (
    <BrowserRouter>
      <SessionProvider>
        <Routes>
          <Route path="/auth" element={<AuthLayout />}>
            <Route index element={<Navigate to="/auth/login" replace />} />
            <Route path="login" element={<LoginPage />} />
            <Route path="mfa" element={<MfaPage />} />
            <Route path="register" element={<RegisterPage />} />
            <Route path="forgot-password" element={<ForgotPasswordPage />} />
            <Route path="reset-password" element={<ResetPasswordPage />} />
          </Route>

          <Route element={<ProtectedShell />}>
            <Route index element={<DashboardPage />} />
            <Route path="diary" element={<DiaryIndexPage />} />
            <Route path="diary/new" element={<DiaryNewPage />} />
            <Route path="diary/tags" element={<DiaryTagsPage />} />
            <Route path="diary/:id" element={<DiaryEntryPage />} />
            <Route path="diary/:id/edit" element={<DiaryEditorPage />} />
            <Route path="finance" element={<FinanceOverviewPage />} />
            <Route path="finance/ledger" element={<LedgerPage />} />
            <Route path="finance/plan" element={<PlanPage />} />
            <Route path="finance/accounts" element={<AccountsPage />} />
            <Route path="finance/analytics" element={<AnalyticsPage />} />
            <Route path="tasks" element={<TasksPage view="today" />} />
            <Route path="tasks/week" element={<TasksPage view="week" />} />
            <Route path="tasks/all" element={<TasksPage view="all" />} />
            <Route path="tasks/overdue" element={<TasksPage view="overdue" />} />
            <Route path="tasks/done" element={<TasksPage view="completed" />} />
            <Route path="tasks/categories" element={<TaskCategoriesPage />} />
            <Route
              path="admin"
              element={
                <RequireAdmin>
                  <AdminLayout />
                </RequireAdmin>
              }
            >
              <Route index element={<AdminOverviewPage />} />
              <Route path="users" element={<AdminUsersPage />} />
              <Route path="users/:id" element={<AdminUserPage />} />
              <Route path="audit" element={<AdminAuditPage />} />
            </Route>
            <Route path="settings" element={<SettingsLayout />}>
              <Route index element={<Navigate to="/settings/profile" replace />} />
              <Route path="profile" element={<ProfilePage />} />
              <Route path="preferences" element={<PreferencesPage />} />
              <Route path="security" element={<SecurityPage />} />
              <Route path="data" element={<DataPage />} />
            </Route>
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Routes>
      </SessionProvider>
    </BrowserRouter>
  )
}
