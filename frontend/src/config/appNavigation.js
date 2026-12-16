import {
  NavAnalysisIcon,
  NavAssistantIcon,
  NavDelaysIcon,
  NavEvidenceIcon,
  NavOverviewIcon,
  NavProgressIcon,
  NavProjectsIcon,
  NavReportsIcon,
  NavScheduleIcon,
} from '../components/ui/Icons';

export const APP_NAV_ITEMS = [
  {
    path: '/app',
    label: 'Overview',
    shortLabel: 'Overview',
    end: true,
    icon: NavOverviewIcon,
    roles: ['project_manager'],
    description: 'Workspace status and connected module summary.',
  },
  {
    path: '/app/projects',
    label: 'Projects',
    shortLabel: 'Projects',
    end: false,
    icon: NavProjectsIcon,
    roles: ['project_manager', 'site_engineer'],
    description: 'Construction projects, schedules, geofences, and engineer assignments.',
  },
  {
    path: '/app/schedule',
    label: 'Schedule Management',
    shortLabel: 'Schedule',
    end: false,
    icon: NavScheduleIcon,
    roles: ['project_manager'],
    description: 'Manage planned activities, durations, milestones, and planned vs actual tracking.',
  },
  {
    path: '/app/evidence',
    label: 'Evidence',
    shortLabel: 'Evidence',
    end: false,
    icon: NavEvidenceIcon,
    roles: ['project_manager', 'site_engineer'],
    description: 'Site photo and video submissions with GPS geofence verification.',
  },
  {
    path: '/app/analysis',
    label: 'AI Analysis',
    shortLabel: 'Analysis',
    end: false,
    icon: NavAnalysisIcon,
    roles: ['project_manager'],
    description: 'Vision analysis jobs and structured component inspection outputs.',
  },
  {
    path: '/app/progress',
    label: 'Progress',
    shortLabel: 'Progress',
    end: false,
    icon: NavProgressIcon,
    roles: ['project_manager'],
    description: 'Deterministic progress records and manager progress confirmations.',
  },
  {
    path: '/app/delays',
    label: 'Delay Analysis',
    shortLabel: 'Delays',
    end: false,
    icon: NavDelaysIcon,
    roles: ['project_manager'],
    description: 'Rule-based schedule variance assessments and grounded explanations.',
  },
  {
    path: '/app/reports',
    label: 'Reports',
    shortLabel: 'Reports',
    end: false,
    icon: NavReportsIcon,
    roles: ['project_manager'],
    description: 'Consolidated project summaries and exportable audit snapshots.',
  },
  {
    path: '/app/assistant',
    label: 'Project Assistant',
    shortLabel: 'Assistant',
    end: false,
    icon: NavAssistantIcon,
    roles: ['project_manager'],
    description: 'RAG-grounded Q&A over schedules, evidence, analysis, and delays.',
  },
];

export const MOBILE_PRIMARY_PATHS = new Set([
  '/app',
  '/app/projects',
  '/app/evidence',
  '/app/delays',
]);

export function getNavItemsForRole(role) {
  if (role === 'site_engineer') {
    return APP_NAV_ITEMS.filter((item) => item.roles.includes('site_engineer'));
  }
  return APP_NAV_ITEMS;
}
