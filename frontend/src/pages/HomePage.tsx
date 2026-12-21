import { useEffect, useState } from "react";
import { fetchSite, type SiteInfo } from "@/lib/api";
import { money } from "@/lib/format";
import { Link } from "@/lib/router";

const STEPS = [
  { t: "Collect", d: "Orders, payments, customers, products, stock and website events from six sources." },
  { t: "Store", d: "Untouched raw copies land in an S3 data lake (bronze)." },
  { t: "Clean", d: "Glue + PySpark validate, de-duplicate and join the data. Bad rows go to a rejected zone." },
  { t: "Analyse", d: "Partitioned Parquet queried with Athena and shown live on the analytics dashboard." },
];

export default function HomePage() {
  const [site, setSite] = useState<SiteInfo | null>(null);
  useEffect(() => { fetchSite().then(setSite).catch(() => setSite(null)); }, []);

  const stats = [
    { v: site ? site.products.toLocaleString() : "…", l: "Products" },
    { v: site ? site.orders.toLocaleString() : "…", l: "Orders analysed" },
    { v: site ? String(site.countries) : "…", l: "Countries" },
    { v: site ? money(site.total_sales) : "…", l: "Sales tracked" },
  ];

  return (
    <>
      <section className="hero">
        <span className="hero__tag">Retail · Data · Analytics</span>
        <h1>Shop smarter.<br />See every number behind it.</h1>
        <p>RetailHub is an online store whose every order, payment and click becomes data, cleaned in a cloud pipeline and explained on a live dashboard.</p>
        <div className="hero__cta">
          <a className="btn-solid btn-lg" href="/store/">Start shopping</a>
          <Link to="/dashboard" className="btn-ghost btn-lg">View analytics</Link>
        </div>
      </section>

      <section className="statrow" aria-label="Platform numbers">
        {stats.map((s) => (<div key={s.l} className="statrow__i"><b>{s.v}</b><span>{s.l}</span></div>))}
      </section>

      {site && (
        <section className="sec">
          <div className="sec__head"><h2>Shop by category</h2><a href="/store/">All products →</a></div>
          <div className="cats">
            {site.categories.map((c) => (<a key={c} className="cats__i" href={`/store/?category=${encodeURIComponent(c)}`}>{c}</a>))}
          </div>
        </section>
      )}

      {site && site.featured.length > 0 && (
        <section className="sec">
          <div className="sec__head"><h2>Featured products</h2><a href="/store/">Browse the shop →</a></div>
          <div className="prods">
            {site.featured.map((p) => (
              <a key={p.product_id} className="prod" href={`/store/product/${p.product_id}`}>
                <div className="prod__img" aria-hidden="true">{p.product_name[0]}</div>
                <small>{p.category}</small>
                <strong>{p.product_name}</strong>
                <span>₹{p.price.toFixed(2)}</span>
              </a>
            ))}
          </div>
        </section>
      )}

      <section className="sec">
        <div className="sec__head"><h2>From click to insight</h2><Link to="/how-it-works">How it works →</Link></div>
        <ol className="steps">
          {STEPS.map((s, i) => (<li key={s.t}><i>{i + 1}</i><strong>{s.t}</strong><p>{s.d}</p></li>))}
        </ol>
      </section>

      <section className="band">
        <h2>Ready to look around?</h2>
        <p>Buy something in the store, then watch it show up in the data.</p>
        <div className="hero__cta"><a className="btn-solid btn-lg" href="/store/">Open the shop</a><a className="btn-ghost btn-lg" href="/docs">Explore the API</a></div>
      </section>
    </>
  );
}
