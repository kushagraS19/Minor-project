import { AdminOverviewSection } from '../components/admin/AdminOverviewSection';
import {
  AdminActivityLogsSection,
  AdminAnalysesSection,
  AdminEvidenceSection,
  AdminProgressDelaysSection,
  AdminProjectsSection,
  AdminSchedulesSection,
  AdminSettingsSection,
  AdminUsersSection,
} from '../components/admin/AdminSections';

export function AdminOverviewPage() {
  return <AdminOverviewSection />;
}

export function AdminUsersPage() {
  return <AdminUsersSection />;
}

export function AdminProjectsPage() {
  return <AdminProjectsSection />;
}

export function AdminSchedulesPage() {
  return <AdminSchedulesSection />;
}

export function AdminEvidencePage() {
  return <AdminEvidenceSection />;
}

export function AdminAnalysesPage() {
  return <AdminAnalysesSection />;
}

export function AdminProgressDelaysPage() {
  return <AdminProgressDelaysSection />;
}

export function AdminActivityLogsPage() {
  return <AdminActivityLogsSection />;
}

export function AdminSettingsPage() {
  return <AdminSettingsSection />;
}
