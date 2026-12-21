import type { Year } from "@/lib/types";

interface HeaderProps {
  year: Year;
  onYear: (y: Year) => void;
  country: string;
  onCountry: (c: string) => void;
  countries: string[];
  years: Year[];
}

function Logo() {
  return (
    <svg className="logo" viewBox="0 0 48 48" role="img" aria-label="Checkout logo">
      <path d="M12 18h24l-2 20a3 3 0 0 1-3 3H17a3 3 0 0 1-3-3z" fill="#2a1250" stroke="#d946ef" strokeWidth="2" />
      <path d="M18 18v-3a6 6 0 0 1 12 0v3" fill="none" stroke="#a855f7" strokeWidth="2.4" strokeLinecap="round" />
      <path d="M19 29l4 4 7-8" fill="none" stroke="#f0abfc" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Header({ year, onYear, country, onCountry, countries, years }: HeaderProps) {
  return (
    <header className="header">
      <div className="header__brand">
        <Logo />
        <h1 className="header__title">E-Commerce Orders Dashboard</h1>
      </div>
      <div className="header__filters">
        <div className="select">
          <label htmlFor="country" className="select__label">Country</label>
          <select id="country" value={country} onChange={(e) => onCountry(e.target.value)} className="select__input">
            <option value="All">All</option>
            {countries.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </div>
        <div className="years" role="group" aria-label="Year">
          {years.map((y) => (
            <button key={y} type="button" aria-pressed={y === year} className={y === year ? "years__btn is-on" : "years__btn"} onClick={() => onYear(y)}>
              {y}
            </button>
          ))}
        </div>
      </div>
    </header>
  );
}
