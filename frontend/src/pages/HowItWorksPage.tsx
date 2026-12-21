import { Link } from "@/lib/router";

const ZONES = [
  ["raw/", "Bronze", "Untouched source copies, exactly as received."],
  ["processed/", "Silver", "Cleaned, validated and de-duplicated data."],
  ["analytics/", "Gold", "Joined, partitioned Parquet ready for Athena."],
  ["rejected/", "Quarantine", "Invalid records with the reason they failed."],
];
const SOURCES = [
  ["Customers", "CSV file"], ["Products", "JSON API"], ["Orders", "MySQL database"],
  ["Payments", "CSV file"], ["Inventory", "SFTP file"], ["Website events", "JSON stream"],
];

export default function HowItWorksPage() {
  return (
    <div className="doc">
      <h1>How RetailHub works</h1>
      <p className="lead">The store you can click through is the first link of a data pipeline. Everything shown on the analytics page is computed from the same data.</p>

      <h2>Six data sources</h2>
      <div className="chips">{SOURCES.map(([n, k]) => (<div key={n} className="chipbox"><strong>{n}</strong><span>{k}</span></div>))}</div>

      <h2>A four-zone data lake</h2>
      <div className="zones">{ZONES.map(([p, n, d]) => (<div key={p} className="zone"><code>{p}</code><strong>{n}</strong><p>{d}</p></div>))}</div>

      <h2>Revenue rules</h2>
      <ul className="rules">
        <li>Only PLACED, SHIPPED and DELIVERED orders count as revenue.</li>
        <li>Duplicate order IDs keep the first row.</li>
        <li>Bad timestamps, negative amounts and unknown customers or products are dropped and counted.</li>
        <li>Customers are grouped by lifetime spend: Low, Mid and High value.</li>
      </ul>

      <div className="hero__cta">
        <Link to="/dashboard" className="btn-solid btn-lg">See the analytics</Link>
        <a className="btn-ghost btn-lg" href="/store/">Visit the store</a>
      </div>
    </div>
  );
}
