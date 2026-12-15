import {
  NavAnalysisIcon,
  NavDelaysIcon,
  NavEvidenceIcon,
  NavOverviewIcon,
  NavProgressIcon,
  NavProjectsIcon,
  NavReportsIcon,
} from '../components/ui/Icons';

export const APP_NAV_ITEMS = [
  {
    path: '/app',
    label: 'Overview',
    shortLabel: 'Overview',
    end: true,
    icon: NavOverviewIcon,
    description: 'Workspace status and connected module summary.',
  },
  {
    path: '/app/projects',
    label: 'Projects',
    shortLabel: 'Projects',
    end: false,
    icon: NavProjectsIcon,
    description: 'Construction projects, schedules, geofences, and engineer assignments.',
  },
  {
    path: '/app/evidence',
    label: 'Evidence',
    shortLabel: 'Evidence',
    end: false,
    icon: NavEvidenceIcon,
    description: 'Site photo and video submissions with GPS geofence verification.',
  },
  {
    path: '/app/analysis',
    label: 'AI Analysis',
    shortLabel: 'Analysis',
    end: false,
    icon: NavAnalysisIcon,
    description: 'Vision analysis jobs and structured component inspection outputs.',
  },
  {
    path: '/app/progress',
    label: 'Progress',
    shortLabel: 'Progress',
    end: false,
    icon: NavProgressIcon,
    description: 'Deterministic progress records and manager progress confirmations.',
  },
  {
    path: '/app/delays',
    label: 'Delay Analysis',
    shortLabel: 'Delays',
    end: false,
    icon: NavDelaysIcon,
    description: 'Rule-based schedule variance assessments and grounded explanations.',
  },
  {
    path: '/app/reports',
    label: 'Reports',
    shortLabel: 'Reports',
    end: false,
    icon: NavReportsIcon,
    description: 'Consolidated project summaries and exportable audit snapshots.',
  },
];

export const MOBILE_PRIMARY_PATHS = new Set([
  '/app',
  '/app/projects',
  '/app/evidence',
  '/app/delays',
]);
