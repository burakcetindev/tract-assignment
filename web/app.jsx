import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Activity, CalendarDays, Database, RefreshCw } from "lucide-react";
import "@fontsource-variable/inter";
import "./style.css";
import { reportUrl, useResource } from "./api.js";
import { Blank, NAV, Overview, Panel, Sidebar, utcDate } from "./ui.jsx";
import { History, Quality, ResourceState, Scenario, SupplierDetail, SupplierList, Toys } from "./views.jsx";

const TITLES = {
  overview: ["Portfolio overview", "Monitor supplier risk, toy exposure, and the evidence behind every score."],
  suppliers: ["Suppliers", "Prioritize supplier reviews and compare the potential scope of a flag."],
  toys: ["Toy exposure", "Trace the toy variants and annual retail value linked to candidate suppliers."],
  scenario: ["Flag scenarios", "Compare the toy and finisher exposure from flagging one or more suppliers."],
  history: ["Snapshot history", "Compare published risk and evidence coverage across observed days."],
  quality: ["Data quality", "Check regional lookup coverage and inspection delivery for the selected snapshot."],
};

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

  function openSupplier(id) {
    setSupplier(id);
    navigate("supplier");
  }

  function renderPage() {
    if (!data) {
      return <Panel title={result.error ? "Reports unavailable" : "Loading snapshot"}>
        <ResourceState result={result} />
      </Panel>;
    }
    if (!data.batch) {
      return <Panel title="No snapshot published">
        <Blank>
          <Database size={26} />
          <p>Publish the first report from your terminal.</p>
          <code>docker compose run --rm pipeline</code>
        </Blank>
      </Panel>;
    }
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
          {renderPage()}
        </main>
      </div>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App />);
