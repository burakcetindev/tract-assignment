import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Activity, ArrowRight, CalendarDays, Database, RefreshCw, ShieldAlert, ShieldCheck } from "lucide-react";
import "@fontsource-variable/inter";
import "./style.css";
import { FactoryEvidence, ScenarioControls, ScenarioResults } from "./exploration.jsx";
import {
  BackButton, Blank, HistoryChart, HistoryTable, Metric, Money, NAV, Overview, Pagination, Panel,
  QualitySummary, Risk, SearchField, Sidebar, SupplierTable, ToyTable, count, utcDate,
} from "./ui.jsx";

const TITLES = {
  overview: ["Portfolio overview", "Monitor supplier risk, toy exposure, and the evidence behind every score."],
  suppliers: ["Suppliers", "Prioritize supplier reviews and compare the potential scope of a flag."],
  toys: ["Toy exposure", "Trace the toy variants and annual retail value linked to candidate suppliers."],
  scenario: ["Flag scenarios", "Compare the toy and finisher exposure from flagging one or more suppliers."],
  history: ["Snapshot history", "Compare published risk and evidence coverage across observed days."],
  quality: ["Data quality", "Check regional lookup coverage and inspection delivery for the selected snapshot."],
};

async function readJson(url, options) {
  const response = await fetch(url, { cache: "no-store", ...options });
  if (!response.headers.get("content-type")?.includes("application/json")) {
    throw new Error("The report service is unavailable. Try refreshing.");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error ?? "Request failed");
  return data;
}

function reportUrl(params) {
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value));
  return `/api/reports?${query}`;
}

function useResource(url, revision = 0) {
  const key = `${url}:${revision}`;
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!url) return;
    const controller = new AbortController();
    readJson(url, { signal: controller.signal }).then(
      data => { if (!controller.signal.aborted) setResult({ key, url, data }); },
      error => { if (!controller.signal.aborted) setResult({ key, error: error.message }); },
    );
    return () => controller.abort();
  }, [url, key]);
  if (result?.key === key) return result;
  return { pending: Boolean(url), data: result?.url === url ? result.data : undefined };
}

function ResourceState({ result, title = "Loading report…" }) {
  if (result.error) return <div className="notice error" role="alert">{result.error}</div>;
  if (result.pending) return <Blank><span role="status">{title}</span></Blank>;
  return null;
}

function SupplierList({ suppliers, onSupplier }) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const [page, setPage] = useState(1);
  const size = 10;
  const needle = search.trim().toLowerCase();
  const matches = suppliers.filter(s => {
    const matchesText = `${s.supplier_name} ${s.supplier_id}`.toLowerCase().includes(needle);
    const matchesRisk = filter === "all" || (filter === "elevated" && s.score >= 70)
      || (filter === "flagged" && s.flagged === 1) || (filter === "unknown" && s.score == null);
    return matchesText && matchesRisk;
  });
  const activePage = Math.min(page, Math.max(1, Math.ceil(matches.length / size)));
  return (
    <Panel title="Supplier directory" description="Direct exposure covers linked toys. An order hold covers all toys from affected finishers.">
      <div className="filter-bar">
        <SearchField value={search} onChange={value => { setSearch(value); setPage(1); }} label="Search suppliers" placeholder="Search supplier name or ID" />
        <label className="control"><span>Risk filter</span><select value={filter} onChange={event => { setFilter(event.target.value); setPage(1); }}>
          <option value="all">All risk levels</option><option value="elevated">Elevated · 70+</option>
          <option value="flagged">Flagged</option><option value="unknown">Unknown</option>
        </select></label>
      </div>
      <SupplierTable suppliers={matches.slice((activePage - 1) * size, activePage * size)} onSupplier={onSupplier} />
      <Pagination total={matches.length} size={size} page={activePage} onPage={setPage} />
    </Panel>
  );
}

function FlagControl({ supplier, revision }) {
  const [write, setWrite] = useState({});
  const current = useResource(`/api/flags?supplier=${encodeURIComponent(supplier.supplier_id)}`, revision);
  const savedFlag = write.revision === revision ? write : {};
  const flagged = savedFlag.flagged ?? current.data?.flagged;
  const queued = typeof flagged === "boolean" && flagged !== Boolean(supplier.flagged);

  async function toggle() {
    setWrite({ ...savedFlag, revision, busy: true, error: "" });
    try {
      const result = await readJson("/api/flags", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ supplier_id: supplier.supplier_id, flagged: !flagged }),
      });
      setWrite({ revision, flagged: result.flagged, saved: true });
    } catch (error) {
      setWrite({ ...savedFlag, revision, error: error.message });
    }
  }

  return (
    <Panel title="Operational flag" description="The report reflects the flag recorded in its published snapshot.">
      <div className="flag-control">
        <div><small>Live status</small><strong>{flagged === undefined ? current.error ? "Unavailable" : "Checking…" : flagged ? "Flagged" : "Clear"}</strong></div>
        <div><small>Published status</small><strong>{supplier.flagged === 1 ? "Flagged" : "Clear"}</strong></div>
        <button className={flagged ? "secondary" : "danger-button"} disabled={flagged === undefined || current.pending || savedFlag.busy} onClick={toggle}>
          <ShieldAlert size={16} />{savedFlag.busy ? "Saving…" : flagged ? "Clear flag" : "Set flag"}
        </button>
      </div>
      {queued && <div className="notice warning" role="status">Live flag differs from this snapshot. Run <code>./scripts/demo.sh pipeline</code> and refresh the latest report.</div>}
      {savedFlag.saved && !queued && <div className="notice success" role="status">Flag saved. Live and published status agree.</div>}
      {(current.error || savedFlag.error) && <div className="notice error" role="alert">{savedFlag.error || current.error}</div>}
    </Panel>
  );
}

function SupplierDetail({ supplier, day, revision, onBack, onToys, onToy, onScenario }) {
  const result = useResource(reportUrl({ date: day, supplier: supplier.supplier_id }), revision);
  return (
    <>
      <div className="details-toolbar">
        <BackButton onClick={onBack}>Back to suppliers</BackButton>
        <button className="secondary" onClick={() => onScenario(supplier.supplier_id)}>Model a flag <ArrowRight size={15} /></button>
      </div>
      <div className="metrics">
        <Metric caption="Risk score" value={<Risk score={supplier.score} />} detail={`${supplier.scored_factories} of ${supplier.factory_count} factories scored`} />
        <Metric caption="Direct exposure" value={<Money cents={supplier.annual_retail_value_cents} short />} detail={`${supplier.exposed_toys} linked toy variants`} />
        <Metric caption="Order-hold exposure" value={<Money cents={supplier.finisher_hold_value_cents} short />} detail={`${supplier.exposed_finishers} affected finishers`} />
        <Metric caption="Annual units exposed" value={count(supplier.annual_units_exposed)} detail="Across directly linked toys" />
      </div>
      {day ? <div className="notice">You’re viewing a fixed snapshot. Select Latest snapshot to manage this supplier’s live flag.</div>
        : <FlagControl key={supplier.supplier_id} supplier={supplier} revision={revision} />}
      {result.data && <FactoryEvidence key={supplier.supplier_id} rows={result.data.factory_evidence} />}
      <Panel title="Top linked toys" description="Ranked by risk, flag count, elevated share, and annual retail value."
        action={<button className="text-button" onClick={() => onToys(supplier.supplier_id)}>All linked toys <ArrowRight size={16} /></button>}>
        {result.data ? <ToyTable toys={result.data.toys.slice(0, 5)} onToy={onToy} /> : <ResourceState result={result} />}
      </Panel>
      <Panel title="Supplier snapshot history" description="Recent observed scores and retail value under each scenario.">
        {result.data ? <HistoryTable rows={result.data.supplier_history} type="supplier" /> : <ResourceState result={result} />}
      </Panel>
    </>
  );
}

function Toys({ suppliers, day, supplier, onSupplier, revision, onToy }) {
  const [search, setSearch] = useState("");
  const [submitted, setSubmitted] = useState("");
  const [page, setPage] = useState(1);
  const result = useResource(reportUrl({ date: day, supplier, q: submitted, page }), revision);
  function searchToys(event) {
    event.preventDefault();
    setSubmitted(search.trim());
    setPage(1);
  }
  return (
    <Panel title="Ranked toy variants" description="Select a toy to see its history. Elevated suppliers score 70 or higher.">
      <div className="filter-bar">
        <form className="search-form" onSubmit={searchToys} role="search">
          <SearchField value={search} onChange={setSearch} label="Search toys" placeholder="Search toy, toy ID, or finisher" />
          <button type="submit" className="secondary">Search</button>
          {submitted && <button type="button" className="text-button" onClick={() => { setSearch(""); setSubmitted(""); setPage(1); }}>Clear search</button>}
        </form>
        <label className="control"><span>Supplier</span><select value={supplier} onChange={event => { onSupplier(event.target.value); setPage(1); }}>
          <option value="">All suppliers</option>
          {[...suppliers].sort((a, b) => a.supplier_name.localeCompare(b.supplier_name)).map(s => (
            <option key={s.supplier_id} value={s.supplier_id}>{s.supplier_name}</option>
          ))}
        </select></label>
      </div>
      {result.data ? <>
        <ToyTable toys={result.data.toys} onToy={onToy} />
        <Pagination total={result.data.toy_total} size={result.data.toy_page_size} page={result.data.toy_page} onPage={setPage} />
      </> : <ResourceState result={result} />}
    </Panel>
  );
}

function Scenario({ suppliers, day, filters, onFilters, revision, onToy }) {
  const { finisher, measure } = filters;
  const ids = filters.ids ?? [suppliers[0].supplier_id];
  const active = ids.filter(id => suppliers.some(row => row.supplier_id === id));
  const query = new URLSearchParams({ date: day, suppliers: active.join(",") });
  if (finisher) query.set("finisher", finisher);
  const result = useResource(active.length ? `/api/scenario?${query}` : null, revision);
  const [previous, setPrevious] = useState(null);
  const selectionKey = `${day}/${active.join(",")}`;
  useEffect(() => {
    if (result.data) setPrevious({ key: selectionKey, data: result.data });
  }, [selectionKey, result.data]);
  const data = result.data ?? (result.pending && previous?.key === selectionKey ? previous.data : null);

  function changeSuppliers(next) {
    onFilters({ ...filters, ids: next, finisher: "" });
  }
  return (
    <>
      <ScenarioControls suppliers={suppliers} selected={active} onChange={changeSuppliers} />
      {!active.length ? <Panel title="Start a flag scenario"><Blank>Add a supplier to estimate the exposure.</Blank></Panel>
        : data ? <ScenarioResults data={data} finisher={finisher} measure={measure} onToy={onToy}
            onFinisher={value => onFilters({ ...filters, finisher: value })}
            onMeasure={value => onFilters({ ...filters, measure: value })} pending={result.pending && !result.data} />
          : <Panel title="Scenario results"><ResourceState result={result} title="Calculating exposure…" /></Panel>}
    </>
  );
}

function History({ toy, revision, onClear, returnLabel }) {
  const params = new URLSearchParams(toy ? { finisher: toy.finisher_id, toy: toy.toy_id } : {});
  const result = useResource(`/api/history?${params}`, revision);
  return (
    <>
      {toy && <>
        <BackButton onClick={onClear}>{returnLabel}</BackButton>
        <Panel title={toy.toy_name} description={`${toy.toy_id} · ${toy.finisher_id} · Observed toy risk and annual retail value`}>
          {result.data ? <HistoryTable rows={result.data.toy} type="toy" /> : <ResourceState result={result} />}
        </Panel>
      </>}
      <Panel title="Portfolio over time" description="Compare risk with the evidence available on each published day.">
        {result.data ? <>
          <HistoryChart rows={result.data.portfolio} />
          <HistoryTable rows={result.data.portfolio} type="portfolio" />
        </> : !toy && <ResourceState result={result} />}
      </Panel>
    </>
  );
}

function Quality({ data }) {
  return (
    <>
      <Panel title="Source health" description={`Latest inspection · ${utcDate(data.batch.latest_inspection_date)}`}>
        <QualitySummary data={data} detailed />
      </Panel>
      <Panel title="Publication checks" description="The batch must pass these checks before the report changes.">
        <div className="check-list">
          {["Operational catalog and bill of materials reconcile", "Supplier and toy totals match the source snapshot", "At least one factory has usable evidence"].map(label => (
            <div key={label}><ShieldCheck size={18} /><span>{label}</span></div>
          ))}
        </div>
      </Panel>
    </>
  );
}

function PageContent({ view, data, day, revision, supplierId, setSupplier, toySupplier, setToySupplier, toy, selectToy, navigate, scenarioFilters, setScenarioFilters, toyOrigin }) {
  if (!data.batch) return <Panel title="No snapshot published">
    <Blank><Database size={26} /><p>Publish the first report from your terminal.</p><code>docker compose run --rm pipeline</code></Blank>
  </Panel>;
  const supplier = data.suppliers.find(row => row.supplier_id === supplierId);
  function openSupplier(id) { setSupplier(id); navigate("supplier"); }
  if (view === "overview") return <Overview data={data} onNavigate={navigate} onSupplier={openSupplier} />;
  if (view === "supplier" && supplier) {
    return <SupplierDetail supplier={supplier} day={day} revision={revision} onBack={() => navigate("suppliers")} onToy={selectToy}
      onToys={id => { setToySupplier(id); navigate("toys"); }}
      onScenario={id => { setScenarioFilters({ ...scenarioFilters, ids: [id], finisher: "" }); navigate("scenario"); }} />;
  }
  if (view === "suppliers" || view === "supplier") return <SupplierList suppliers={data.suppliers} onSupplier={openSupplier} />;
  if (view === "toys") return <Toys key={day} suppliers={data.suppliers} day={day} supplier={toySupplier} onSupplier={setToySupplier} revision={revision} onToy={selectToy} />;
  if (view === "scenario") return <Scenario suppliers={data.suppliers} day={data.batch.snapshot_date}
    filters={scenarioFilters} onFilters={setScenarioFilters} revision={revision} onToy={selectToy} />;
  if (view === "history") {
    const returnLabel = { scenario: "Back to flag scenarios", supplier: "Back to supplier", toys: "Back to toy exposure" }[toyOrigin];
    return <History toy={toy} revision={revision} onClear={() => navigate(toyOrigin)} returnLabel={returnLabel} />;
  }
  return <Quality data={data} />;
}

function App() {
  const [view, setView] = useState("overview");
  const [day, setDay] = useState("");
  const [revision, setRevision] = useState(0);
  const [supplierId, setSupplier] = useState("");
  const [toySupplier, setToySupplier] = useState("");
  const [toy, setToy] = useState(null);
  const [toyOrigin, setToyOrigin] = useState("toys");
  const [scenarioFilters, setScenarioFilters] = useState({ ids: null, finisher: "", measure: "value" });
  const result = useResource(reportUrl({ date: day }), revision);
  const [knownDates, setKnownDates] = useState([]);
  const data = result.data;
  useEffect(() => { if (data) setKnownDates(data.dates); }, [data]);

  const section = view === "supplier" ? "suppliers" : view;
  const supplier = data?.suppliers.find(row => row.supplier_id === supplierId);
  const [title, description] = view === "supplier" && supplier
    ? [supplier.supplier_name, `${supplier.supplier_id} · Supplier risk and exposure`]
    : TITLES[section];

  function navigate(next) {
    setView(next);
    if (next === "history") setToy(null);
    window.scrollTo(0, 0);
  }
  function selectToy(selected) {
    navigate("history");
    setToy(selected);
    setToyOrigin(view);
  }

  return (
    <div className="shell">
      <Sidebar active={section} onNavigate={navigate} />
      <div className="workspace">
        <header className="topbar">
          <div className="breadcrumb"><span>Risk workspace</span><i>/</i><strong>{NAV.find(([id]) => id === section)[1]}</strong></div>
          <div className="toolbar">
            {view !== "history" && knownDates.length > 0 && <label className="date-picker">
              <CalendarDays size={16} /><span className="sr-only">Snapshot</span>
              <select value={day} onChange={event => {
                setDay(event.target.value);
                setScenarioFilters(previous => ({ ...previous, finisher: "" }));
              }}>
                <option value="">Latest snapshot</option>
                {knownDates.map(date => <option value={date} key={date}>{utcDate(date)}</option>)}
              </select>
            </label>}
            <button className="secondary refresh" disabled={result.pending} onClick={() => setRevision(value => value + 1)}><RefreshCw size={15} /> Refresh</button>
          </div>
        </header>
        <main className="content">
          <div className="page-heading">
            <div><h1>{title}</h1><p>{description}</p></div>
            {data?.batch && view !== "history" && <div className="snapshot-stamp"><Activity size={15} /><span>Published snapshot</span><strong>{utcDate(data.batch.snapshot_date)} UTC</strong></div>}
          </div>
          {data
            ? <PageContent {...{ view, data, day, revision, supplierId, setSupplier, toySupplier, setToySupplier, toy, selectToy, navigate, scenarioFilters, setScenarioFilters, toyOrigin }} />
            : <Panel title={result.error ? "Reports unavailable" : "Loading snapshot"}><ResourceState result={result} /></Panel>}
        </main>
      </div>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App />);
