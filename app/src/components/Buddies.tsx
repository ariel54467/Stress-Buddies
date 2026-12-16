/** The two study buddies share the same silhouette in the wordmark and illustration. */
function Cat({ gold = false }: { gold?: boolean }) {
  return (
    <g stroke="#302454" strokeWidth="4" strokeLinejoin="round" strokeLinecap="round">
      <path
        fill={gold ? "#ffd578" : "#b7a4ff"}
        d="M11 56Q9 35 14 9Q16 0 25 6L48 23Q67 18 86 23L110 6Q118 1 120 10Q125 32 123 57C143 126 -9 125 11 56Z"
      />
      <path stroke="none" fill={gold ? "#f59662" : "#8d72ec"} d="M22 18 36 29 20 40ZM112 18 98 29 114 40Z" />
      <g fill="#302454" stroke="none">
        <ellipse cx="44" cy="60" rx="4.5" ry="7" />
        <ellipse cx="90" cy="60" rx="4.5" ry="7" />
        <ellipse cx="28" cy="73" rx="8" ry="4" fill="#fb939c" />
        <ellipse cx="106" cy="73" rx="8" ry="4" fill="#fb939c" />
      </g>
      <path fill="none" strokeWidth="3.4" d="M56 72q6 9 11 0 6 9 11 0" />
      {!gold && (
        <g fill="none" strokeWidth="3">
          <circle cx="43" cy="59" r="17" />
          <circle cx="91" cy="59" r="17" />
          <path d="M60 58q7-5 14 0M26 56l-14-5m96 5 14-5" />
        </g>
      )}
    </g>
  );
}

export function Wordmark() {
  return (
    <span className="inline-flex items-center gap-2 text-lg font-extrabold tracking-tight">
      <svg viewBox="0 0 138 114" className="w-10" aria-hidden>
        <Cat />
      </svg>
      Stress Buddies
    </span>
  );
}

export function Buddies({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 400 240" className={className} aria-hidden>
      <ellipse cx="204" cy="214" rx="141" ry="12" fill="#9672e8" opacity=".18" />
      <path
        d="M66 155C-16 86 51 78 89 92S274 136 335 68Q373 26 323 35"
        stroke="#aa94ee"
        strokeWidth="2"
        strokeDasharray="5 7"
        strokeLinecap="round"
        fill="none"
      />
      <g stroke="#302454" strokeWidth="3" strokeLinejoin="round">
        <path fill="#ffcc58" d="M59 32l6 16 15 6-15 5-6 17-6-17-16-5 16-6Z" />
        <path fill="#ffcc58" d="M363 91l5 13 12 5-12 4-5 14-5-14-13-4 13-5Z" />
        <path fill="#ff9eaa" d="M213 36c-21-12-9-27 0-16 11-12 22 4 0 16Z" />
        <path fill="#98ddcb" d="m296 12 38 17-21 4-7 15-3-15-15-4Z" />
        <path d="m303 33 31-4" fill="none" />
      </g>
      <g transform="translate(96 22) rotate(-7 67 60) scale(1.18)">
        <Cat />
      </g>
      <g transform="translate(226 37) rotate(9 60 60) scale(.88)">
        <Cat gold />
      </g>
      <g fill="none" stroke="#302454" strokeWidth="4" strokeLinejoin="round" strokeLinecap="round">
        <path fill="#8060ed" d="M87 109q61-4 115 26 44-28 115-26l-18 91q-43-4-87 14h-20q-45-18-87-14Z" />
        <path fill="#fff9e9" d="M95 111l5-12q51-5 102 31 46-33 101-31l5 12-106 29Z" />
        <path fill="#6743d5" d="M202 135q56-28 115-26l-18 91q-43-4-87 14h-10Z" />
        <path fill="#9375fc" d="M87 109q61-4 115 26v79h-10q-45-18-87-14Z" />
        <path d="m190 140 4 65m19-65-3 65" strokeWidth="2" stroke="#422889" />
        <path fill="#ffd578" d="M263 111v38l10-9 9 5 2-37Z" strokeWidth="3" />
        <path fill="#b7a4ff" d="M105 128c-22-10-34 19-7 25 17 4 24-17 7-25Z" />
        <path fill="#ffd578" d="M306 131c24-10 31 19 6 24-18 2-21-17-6-24Z" />
        <path stroke="#fff3cd" fill="#fff3cd" strokeWidth="2" d="m144 139 4 11 12 5-11 3-5 12-4-12-11-5 11-3Z" />
      </g>
    </svg>
  );
}
