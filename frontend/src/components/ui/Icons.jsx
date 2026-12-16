export function BrandMark({ size = 24 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
    >
      <rect x="2" y="2" width="20" height="20" rx="2" stroke="currentColor" strokeWidth="1.6" />
      <path d="M2 9.5H22" stroke="currentColor" strokeWidth="1.4" />
      <path d="M9.5 9.5V22" stroke="currentColor" strokeWidth="1.4" />
      <rect x="13" y="13" width="5.5" height="5.5" fill="#B4532A" />
    </svg>
  );
}

export function ArrowRightIcon({ size = 15 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M3.5 8H12.5M12.5 8L8.5 4M12.5 8L8.5 12"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function PinIcon({ size = 13 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M8 14.5C8 14.5 13 10.2 13 6.2C13 3.4 10.8 1.5 8 1.5C5.2 1.5 3 3.4 3 6.2C3 10.2 8 14.5 8 14.5Z"
        stroke="currentColor"
        strokeWidth="1.4"
      />
      <circle cx="8" cy="6.2" r="1.7" fill="currentColor" />
    </svg>
  );
}

export function CheckShieldIcon({ size = 15 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M8 1.5L13.5 3.6V7.8C13.5 11.1 11.1 13.7 8 14.6C4.9 13.7 2.5 11.1 2.5 7.8V3.6L8 1.5Z"
        stroke="currentColor"
        strokeWidth="1.4"
      />
      <path
        d="M5.6 8.1L7.3 9.7L10.6 6.2"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function MenuIcon({ size = 20 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M3 5.5H17M3 10H17M3 14.5H17"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function CloseIcon({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 18 18" fill="none" aria-hidden="true">
      <path
        d="M4.5 4.5L13.5 13.5M13.5 4.5L4.5 13.5"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function SidebarToggleIcon({ size = 16, collapsed = false }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <rect x="2" y="2.5" width="12" height="11" rx="1.5" stroke="currentColor" strokeWidth="1.35" />
      <path d="M6 2.5V13.5" stroke="currentColor" strokeWidth="1.35" />
      <path
        d={collapsed ? 'M8.8 6L10.8 8L8.8 10' : 'M10.8 6L8.8 8L10.8 10'}
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function BellIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M4 6.5C4 4.3 5.8 2.5 8 2.5C10.2 2.5 12 4.3 12 6.5V10L13.5 11.5H2.5L4 10V6.5Z"
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinejoin="round"
      />
      <path d="M6.6 13.2C7 13.7 7.5 14 8 14C8.5 14 9 13.7 9.4 13.2" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" />
    </svg>
  );
}

export function UserIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <circle cx="8" cy="5.5" r="2.6" stroke="currentColor" strokeWidth="1.35" />
      <path
        d="M3 13.5C3.5 11 5.5 9.8 8 9.8C10.5 9.8 12.5 11 13 13.5"
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function PlusIcon({ size = 15 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="M8 3.2V12.8M3.2 8H12.8" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}

export function NavOverviewIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <rect x="2" y="2" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.35" />
      <rect x="9" y="2" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.35" />
      <rect x="2" y="9" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.35" />
      <rect x="9" y="9" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.35" />
    </svg>
  );
}

export function NavProjectsIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="M2 4.5C2 3.7 2.7 3 3.5 3H6.5L8 4.5H12.5C13.3 4.5 14 5.2 14 6V11.5C14 12.3 13.3 13 12.5 13H3.5C2.7 13 2 12.3 2 11.5V4.5Z" stroke="currentColor" strokeWidth="1.35" strokeLinejoin="round" />
    </svg>
  );
}

export function NavEvidenceIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <rect x="2" y="3" width="12" height="10" rx="1.2" stroke="currentColor" strokeWidth="1.35" />
      <circle cx="5.8" cy="6.5" r="1.1" stroke="currentColor" strokeWidth="1.2" />
      <path d="M3 11.5L6.5 8.5L9.2 10.8L11.2 9.2L13.5 11.5" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function NavAnalysisIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="M3 5V3H5M11 3H13V5M13 11V13H11M5 13H3V11" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" strokeLinejoin="round" />
      <rect x="5.5" y="5.5" width="5" height="5" rx="0.8" stroke="currentColor" strokeWidth="1.35" />
    </svg>
  );
}

export function NavProgressIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="M2.5 12.5H13.5" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" />
      <rect x="3.5" y="8" width="2.2" height="4.5" stroke="currentColor" strokeWidth="1.3" />
      <rect x="6.9" y="5.5" width="2.2" height="7" stroke="currentColor" strokeWidth="1.3" />
      <rect x="10.3" y="3" width="2.2" height="9.5" stroke="currentColor" strokeWidth="1.3" />
    </svg>
  );
}

export function NavDelaysIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <circle cx="8" cy="8.5" r="5.2" stroke="currentColor" strokeWidth="1.35" />
      <path d="M8 5.5V8.5L10.2 9.8" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" />
      <path d="M6.2 2H9.8" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" />
    </svg>
  );
}

export function NavReportsIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="M4 2.5H10L12.5 5V13.5H4V2.5Z" stroke="currentColor" strokeWidth="1.35" strokeLinejoin="round" />
      <path d="M6 7.5H10.5M6 10H10.5M6 5H8.5" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
    </svg>
  );
}

export function NavAssistantIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M2.5 3.5H13.5V10.8H7.2L4.2 13.3V10.8H2.5V3.5Z"
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinejoin="round"
      />
      <path d="M5.5 6.8H10.5M5.5 8.8H8.6" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
    </svg>
  );
}

export function NavScheduleIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <rect x="2.2" y="3.2" width="11.6" height="10.6" rx="1.2" stroke="currentColor" strokeWidth="1.35" />
      <path d="M2.2 6.5H13.8M5.2 1.8V4M10.8 1.8V4" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" />
      <path d="M4.8 9.2H8.5M4.8 11.4H11" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
    </svg>
  );
}

export function EyeIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M1.8 8C3.2 5.2 5.4 3.8 8 3.8C10.6 3.8 12.8 5.2 14.2 8C12.8 10.8 10.6 12.2 8 12.2C5.4 12.2 3.2 10.8 1.8 8Z"
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinejoin="round"
      />
      <circle cx="8" cy="8" r="2" stroke="currentColor" strokeWidth="1.35" />
    </svg>
  );
}

export function EyeOffIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M2.5 2.5L13.5 13.5M6.6 6.7C6.2 7 6 7.5 6 8C6 9.1 6.9 10 8 10C8.5 10 9 9.8 9.3 9.4M4.1 4.9C3.1 5.7 2.3 6.7 1.8 8C3.2 10.8 5.4 12.2 8 12.2C9.2 12.2 10.3 11.9 11.3 11.3M6.7 4C7.1 3.9 7.6 3.8 8 3.8C10.6 3.8 12.8 5.2 14.2 8C13.8 8.9 13.2 9.6 12.6 10.2"
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
