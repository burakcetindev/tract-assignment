import { useState } from "react";
import {
  Activity, ArrowLeft, ArrowRight, ArrowUpRight, Boxes, Building2, ChartNoAxesCombined,
  ChevronLeft, ChevronRight, Database, LayoutDashboard, Package, Search, ShieldAlert, ShieldCheck, SlidersHorizontal,
} from "lucide-react";

const number = new Intl.NumberFormat("en-US");
const compact = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", notation: "compact", maximumFractionDigits: 2 });
const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const shortDate = new Intl.DateTimeFormat("en", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
const dayLabel = new Intl.DateTimeFormat("en", { month: "short", day: "numeric", timeZone: "UTC" });

export const count = value => number.format(value);
export const utcDate = day => day ? shortDate.format(new Date(day)) : "No inspections received";
export const percent = (part, total) => total ? Math.round(part / total * 100) : 0;
const usd = cents => dollars.format(cents / 100);
const rank = value => (
  value == null ? "unknown" : value === 100 ? "critical" : value >= 70 ? "elevated" : value >= 40 ? "watch" : "low"
);

export const NAV = [
  ["overview", "Overview", LayoutDashboard],
  ["suppliers", "Suppliers", Building2],
  ["toys", "Toy exposure", Package],
  ["scenario", "Flag scenarios", SlidersHorizontal],
  ["history", "Snapshot history", ChartNoAxesCombined],
  ["quality", "Data quality", Database],
];

export function Brand() {
  return <div className="brand"><div className="brand-mark"><Boxes size={22} strokeWidth={2} /></div><div>FairToy<span>Risk workspace</span></div></div>;
}

export function Sidebar({ active, onNavigate }) {
  return (
    <aside className="sidebar">
      <div className="sidebar-brand"><Brand /><span className="mobile-demo">Supplied data</span></div>
      <nav aria-label="Workspace">
        {NAV.map(([id, label, Icon]) => (
          <button key={id} type="button" className="nav-item" aria-current={active === id ? "page" : undefined} onClick={() => onNavigate(id)}>
            <Icon size={18} /><span>{label}</span>
          </button>
        ))}
      </nav>
      <div className="workspace-note"><span className="sample-dot" /><div>Demo workspace<small>TRACT catalog</small></div></div>
    </aside>
  );
}

export function Panel({ title, description, action, children, className = "" }) {
  return (
    <section className={`panel ${className}`}>
      <header className="panel-heading">
        <div><h2>{title}</h2>{description && <p>{description}</p>}</div>
        {action}
      </header>
      {children}
    </section>
  );
}

export function Blank({ children }) {
  return <div className="blank">{children}</div>;
}

export function Risk({ score }) {
  return <span className={`risk risk-${rank(score)}`}><i />{score ?? "Unknown"}</span>;
}

export function Money({ cents, short = false }) {
  return <span className="money" title={short ? usd(cents) : undefined}>{short ? compact.format(cents / 100) : usd(cents)}</span>;
}

export function Metrics({ data }) {
  const { summary, batch } = data;
  return (
    <div className="metrics">
      <Metric icon={Building2} caption="Suppliers tracked" value={count(summary.suppliers)} detail={`${count(data.suppliers.filter(s => s.score == null).length)} with unknown risk`} tone="blue" />
      <Metric icon={ShieldAlert} caption="Elevated suppliers" value={count(summary.elevated_suppliers)} detail={`${count(summary.flagged_suppliers)} with active flags in this snapshot`} tone="orange" />
      <Metric icon={Package} caption="Toys linked to flags" value={count(summary.flagged_toys)} detail={`Of ${count(summary.toys)} toy variants`} tone="violet" />
      <Metric icon={ShieldCheck} caption="Factory evidence coverage" value={`${percent(summary.scored_factories, batch.factory_count)}%`} detail={`${count(summary.scored_factories)} of ${count(batch.factory_count)} factories scored`} tone="mint" />
    </div>
  );
}

export function Metric({ icon: Icon, caption, value, detail, tone }) {
  return (
    <div className="metric">
      {Icon && <span className={`metric-icon tone-${tone}`}><Icon size={19} /></span>}
      <span className="metric-label">{caption}</span>
      <strong>{value}</strong>
      {detail && <span className="metric-detail">{detail}</span>}
    </div>
  );
}

const RISK_BANDS = [
    ["Critical", "100", "critical"], ["Elevated", "70–99", "elevated"],
    ["Watch", "40–69", "watch"], ["Low", "0–39", "low"], ["Unknown", "—", "unknown"],
  ];

export function RiskDistribution({ suppliers, selectedBand, onBand }) {
  const totals = suppliers.reduce((result, supplier) => {
    const band = rank(supplier.score);
    result[band] = (result[band] ?? 0) + 1;
    return result;
  }, {});
  return (
    <div className="distribution">
      {RISK_BANDS.map(([label, range, tone]) => {
        const size = totals[tone] ?? 0;
        return (
          <button type="button" className="bar-row" key={label} aria-pressed={selectedBand === tone} onClick={() => onBand(selectedBand === tone ? "" : tone)}>
            <span>{label} <small>{range}</small></span>
            <span className="bar-track" aria-hidden="true"><span className={`bar bar-${tone}`} style={{ width: `${percent(size, suppliers.length)}%` }} /></span>
            <strong>{count(size)}</strong>
          </button>
        );
      })}
    </div>
  );
}

export function QualitySummary({ data, detailed = false }) {
  const { batch, summary } = data;
  const items = detailed ? [
    ["Factories with a score", summary.scored_factories, "At least one usable regional signal or adverse inspection"],
    ["Usable regional evidence", summary.regional_factories, "Regional observation within the 450-day window"],
    ["Missing factory addresses", batch.missing_address_count, "Street, city, or country unavailable"],
    ["Unmatched addresses", batch.labour_configured ? batch.labour_unmatched_count : "—", "Provider returned no address match"],
    ["Unavailable or pending lookups", batch.labour_configured ? batch.labour_unavailable_count : "—", "Lookup was deferred or the latest attempt failed"],
    ["Inspection files received", batch.inspection_file_count, "Distinct file content accepted or quarantined"],
    ["Inspection rejects", batch.inspection_reject_count, "Rejected rows and malformed files"],
  ] : [
    ["Usable regional evidence", `${count(summary.regional_factories)} / ${count(batch.factory_count)}`],
    ["Addresses missing or unmatched", count(batch.missing_address_count + batch.labour_unmatched_count)],
    ["Regional labour source", batch.labour_configured ? `${count(batch.labour_unavailable_count)} pending or unavailable` : "Unavailable"],
    ["Inspection rejects", count(batch.inspection_reject_count)],
  ];
  return (
    <dl className={`quality-list ${detailed ? "detailed" : ""}`}>
      {items.map(([label, value, explanation]) => (
        <div key={label}>
          <div><dt>{label}</dt>{explanation && <dd className="quality-note">{explanation}</dd>}</div>
          <dd className="quality-value">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Overview({ data, onNavigate, onSupplier }) {
  const [band, setBand] = useState("");
  const displayed = band ? data.suppliers.filter(supplier => rank(supplier.score) === band) : data.suppliers;
  const label = RISK_BANDS.find(([, , key]) => key === band)?.[0];
  return (
    <>
      <Metrics data={data} />
      <div className="paired">
        <Panel title="Supplier risk distribution" description="Select a risk band to filter the suppliers below.">
          <RiskDistribution suppliers={data.suppliers} selectedBand={band} onBand={setBand} />
        </Panel>
        <Panel title="Evidence health" description={`Latest inspection · ${utcDate(data.batch.latest_inspection_date)}`}
          action={<button className="text-button icon-button" aria-label="Open data quality" onClick={() => onNavigate("quality")}><ArrowUpRight size={18} /></button>}>
          <QualitySummary data={data} />
        </Panel>
      </div>
      <Panel title={label ? `${label} suppliers` : "Priority suppliers"}
        description={label ? `Showing up to five of ${count(displayed.length)} suppliers in this band.` : "Highest published risk scores, ordered by direct exposure within each score."}
        action={label ? <button className="text-button" onClick={() => setBand("")}>Clear risk filter</button> :
          <button className="text-button" onClick={() => onNavigate("suppliers")}>All suppliers <ArrowRight size={16} /></button>}>
        <SupplierTable suppliers={displayed.slice(0, 5)} onSupplier={onSupplier} compactView />
      </Panel>
    </>
  );
}

export function SupplierTable({ suppliers, onSupplier, compactView }) {
  if (!suppliers.length) return <Blank>No suppliers match your filters.</Blank>;
  return (
    <div className="table-scroll">
      <table>
        <thead><tr>
          <th>Supplier</th><th>Risk / 100</th><th>Factories scored</th>
          <th className="numeric">Linked toys</th><th className="numeric">Direct exposure</th>
          {!compactView && <th className="numeric">Order hold</th>}<th aria-label="Details" />
        </tr></thead>
        <tbody>{suppliers.map(supplier => (
          <tr key={supplier.supplier_id}>
            <th scope="row"><button className="entity" onClick={() => onSupplier(supplier.supplier_id)}>
              <span className="entity-icon"><Building2 size={16} /></span>
              <span>{supplier.supplier_name}<small>{supplier.supplier_id}{supplier.flagged === 1 && <span className="flag-text"> · Flagged</span>}</small></span>
            </button></th>
            <td><Risk score={supplier.score} /></td>
            <td><span className="coverage"><i aria-hidden="true"><b style={{ width: `${percent(supplier.scored_factories, supplier.factory_count)}%` }} /></i>{supplier.scored_factories}/{supplier.factory_count}</span></td>
            <td className="numeric">{count(supplier.exposed_toys)}</td>
            <td className="numeric"><Money cents={supplier.annual_retail_value_cents} short={compactView} /></td>
            {!compactView && <td className="numeric"><Money cents={supplier.finisher_hold_value_cents} /></td>}
            <td className="open-cell"><button className="icon-button row-open" aria-label={`Open ${supplier.supplier_name}`} onClick={() => onSupplier(supplier.supplier_id)}><ArrowUpRight size={16} /></button></td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

export function ToyTable({ toys, onToy }) {
  if (!toys.length) return <Blank>No toys match your filters.</Blank>;
  return (
    <div className="table-scroll">
      <table>
        <thead><tr>
          <th>Toy variant</th><th>Risk / 100</th><th>Flagged</th><th>Elevated</th>
          <th>Unknown</th><th className="numeric">Annual retail value</th>
        </tr></thead>
        <tbody>{toys.map(toy => (
          <tr key={`${toy.finisher_id}/${toy.toy_id}`}>
            <th scope="row"><button className="entity" onClick={() => onToy(toy)}>
              <span className="entity-icon"><Package size={16} /></span>
              <span>{toy.toy_name}<small>{toy.toy_id} · {toy.finisher_id}</small></span>
            </button></th>
            <td><Risk score={toy.score} /></td>
            <td>{toy.flagged_suppliers}</td>
            <td>{toy.elevated_suppliers}/{toy.supplier_count}</td>
            <td>{toy.unknown_suppliers}/{toy.supplier_count}</td>
            <td className="numeric"><Money cents={toy.annual_retail_value_cents} /></td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

export function SearchField({ value, onChange, label, placeholder }) {
  return <label className="search-field"><Search size={17} aria-hidden="true" /><input value={value} onChange={event => onChange(event.target.value)} aria-label={label} placeholder={placeholder} /></label>;
}

export function Pagination({ total, size, page, onPage }) {
  const pages = Math.ceil(total / size);
  if (!total) return null;
  return (
    <div className="pagination">
      <span>{count((page - 1) * size + 1)}–{count(Math.min(total, page * size))} of {count(total)}</span>
      <div>
        <button className="icon-button secondary" aria-label="Previous page" disabled={page === 1} onClick={() => onPage(page - 1)}><ChevronLeft size={17} /></button>
        <span>Page {page} of {pages}</span>
        <button className="icon-button secondary" aria-label="Next page" disabled={page >= pages} onClick={() => onPage(page + 1)}><ChevronRight size={17} /></button>
      </div>
    </div>
  );
}

export function BackButton({ children, onClick }) {
  return <button className="text-button back-button" onClick={onClick}><ArrowLeft size={17} />{children}</button>;
}

const historyColumns = {
  supplier: [
    ["Risk / 100", row => <Risk score={row.score} />], ["Factories scored", row => `${row.scored_factories}/${row.factory_count}`],
    ["Flag", row => row.flagged ? "Flagged" : "Clear"], ["Direct exposure", row => <Money cents={row.annual_retail_value_cents} />],
    ["Order hold", row => <Money cents={row.finisher_hold_value_cents} />],
  ],
  toy: [
    ["Risk / 100", row => <Risk score={row.score} />], ["Flagged suppliers", row => row.flagged_suppliers],
    ["Unknown suppliers", row => `${row.unknown_suppliers}/${row.supplier_count}`], ["Annual retail value", row => <Money cents={row.annual_retail_value_cents} />],
  ],
  portfolio: [
    ["Elevated suppliers", row => `${row.elevated_suppliers}/${row.suppliers}`], ["Flagged suppliers", row => row.flagged_suppliers],
    ["Toys linked to flags", row => `${row.flagged_toys}/${row.toys}`],
    ["Factories scored", row => `${row.scored_factories}/${row.factory_count}`],
  ],
};

export function HistoryTable({ rows, type }) {
  if (!rows.length) return <Blank>No snapshots have been published for this selection.</Blank>;
  const columns = historyColumns[type];
  return (
    <div className="table-scroll">
      <table>
        <thead><tr><th>Snapshot date</th>{columns.map(([label]) => <th key={label}>{label}</th>)}</tr></thead>
        <tbody>{rows.map(row => (
          <tr key={row.snapshot_date}>
            <th scope="row">{utcDate(row.snapshot_date)}</th>
            {columns.map(([label, render]) => <td key={label}>{render(row)}</td>)}
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

export function ChoiceGroup({ label, value, options, onChange }) {
  return (
    <div className="choice-group" role="group" aria-label={label}>
      {options.map(([key, text]) => <button key={key} type="button" aria-pressed={key === value} onClick={() => onChange(key)}>{text}</button>)}
    </div>
  );
}

const HISTORY_MEASURES = {
  coverage: { label: "Factory coverage", value: row => percent(row.scored_factories, row.factory_count), format: n => `${n}%` },
  risk: { label: "Elevated suppliers", value: row => row.elevated_suppliers, format: count },
  flags: { label: "Toys linked to flags", value: row => row.flagged_toys, format: count },
};

export function HistoryChart({ rows }) {
  const [metric, setMetric] = useState("coverage");
  if (rows.length === 0) return null;
  const recent = rows.slice(0, 12).reverse();
  const measure = HISTORY_MEASURES[metric];
  const max = metric === "coverage" ? 100 : Math.max(1, ...recent.map(measure.value));
  return (
    <div className="history-summary">
      <div className="history-toolbar">
        <div className="chart-label"><Activity size={17} />{measure.label}</div>
        <ChoiceGroup label="History metric" value={metric} onChange={setMetric} options={Object.entries(HISTORY_MEASURES).map(([id, item]) => [id, item.label])} />
      </div>
      <div className="date-chart">
        {recent.map(row => {
          const value = measure.value(row);
          return (
            <div key={row.snapshot_date} className="date-bar">
              <strong>{measure.format(value)}</strong>
              <span className="date-track" aria-hidden="true"><i style={{ height: `${value / max * 100}%` }} /></span>
              <small>{dayLabel.format(new Date(row.snapshot_date))}</small>
            </div>
          );
        })}
      </div>
      {rows.length === 1 && <p>A second published day is needed to compare this metric over time.</p>}
    </div>
  );
}
