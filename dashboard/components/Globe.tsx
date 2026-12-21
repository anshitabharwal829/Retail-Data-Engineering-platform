import type { CountryRow } from "@/lib/types";

/**
 * Stylised globe (decorative). Not a real map: continents are hand-drawn blobs
 * and the highlight shades follow which countries are in the Top 5.
 */
const SHADES = ["#3d1478", "#6a5be0", "#8c7cf0", "#a99cf5", "#c4baf8"];

export function Globe({ countries }: { countries: CountryRow[] }) {
  const rank = (name: string) => countries.findIndex((c) => c.country === name);
  const fill = (name: string, base: string) => (rank(name) >= 0 ? SHADES[Math.min(rank(name), 4)] : base);
  const base = "#241f3d";
  const meridians = [0, 30, 60, 90, 120, 150];
  return (
    <svg className="globe" viewBox="0 0 260 260" role="img" aria-label="Stylised globe highlighting top sales countries">
      <defs>
        <radialGradient id="globe-sea" cx="35%" cy="30%" r="80%">
          <stop offset="0%" stopColor="#2a2548" />
          <stop offset="100%" stopColor="#0f0d1c" />
        </radialGradient>
        <clipPath id="globe-clip"><circle cx="130" cy="130" r="118" /></clipPath>
      </defs>
      <circle cx="130" cy="130" r="118" fill="url(#globe-sea)" />
      <g clipPath="url(#globe-clip)">
        <g fill="none" stroke="#fff" strokeOpacity="0.16" strokeWidth="0.7">
          {meridians.map((m) => (
            <ellipse key={m} cx="130" cy="130" rx={118 * Math.abs(Math.cos((m * Math.PI) / 180))} ry="118" />
          ))}
          {[-60, -30, 0, 30, 60].map((lat) => {
            const y = 130 + 118 * Math.sin((lat * Math.PI) / 180);
            const rx = 118 * Math.cos((lat * Math.PI) / 180);
            return <ellipse key={lat} cx="130" cy={y} rx={rx} ry={rx * 0.12} />;
          })}
        </g>
        {/* North America (United States highlighted) */}
        <path d="M30 70 C55 45 100 42 122 60 C128 85 118 100 108 118 C98 132 86 138 74 132 C58 124 40 108 30 92 Z" fill={fill("United States", base)} stroke="#fff" strokeOpacity="0.35" strokeWidth="0.6" />
        {/* South America (Brazil) */}
        <path d="M92 150 C108 144 124 152 126 170 C126 196 112 216 100 222 C90 206 86 176 92 150 Z" fill={fill("Brazil", base)} stroke="#fff" strokeOpacity="0.35" strokeWidth="0.6" />
        {/* UK / Europe */}
        <path d="M140 66 C150 58 164 60 168 70 C164 82 152 88 142 82 Z" fill={fill("United Kingdom", base)} stroke="#fff" strokeOpacity="0.35" strokeWidth="0.6" />
        <path d="M150 90 C162 86 176 90 178 100 C170 110 156 110 150 100 Z" fill={fill("Germany", base)} stroke="#fff" strokeOpacity="0.35" strokeWidth="0.6" />
        {/* Africa */}
        <path d="M144 116 C168 110 190 122 188 148 C184 176 168 196 156 198 C146 180 138 146 144 116 Z" fill={base} stroke="#fff" strokeOpacity="0.3" strokeWidth="0.6" />
        {/* Asia (India highlighted) */}
        <path d="M186 60 C214 54 240 74 236 100 C226 112 206 114 192 104 C182 92 180 74 186 60 Z" fill={base} stroke="#fff" strokeOpacity="0.3" strokeWidth="0.6" />
        <path d="M196 112 C210 110 220 120 214 136 C208 146 200 150 196 140 C190 130 190 120 196 112 Z" fill={fill("India", base)} stroke="#fff" strokeOpacity="0.35" strokeWidth="0.6" />
      </g>
      <circle cx="130" cy="130" r="118" fill="none" stroke="#fff" strokeOpacity="0.2" />
    </svg>
  );
}
