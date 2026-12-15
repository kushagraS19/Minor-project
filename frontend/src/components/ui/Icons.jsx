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
