import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

const integer = new Intl.NumberFormat("en-US");
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

async function readJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error ?? "Request failed");
  return data;
}

function SupplierTable({ suppliers, selected, onSelect }) {
  return (
    <section>
      <h2>Supplier risk and flag scenarios</h2>
      <p>Direct exposure covers linked toys. An order hold covers all toys from affected finishers. Supplier scenarios overlap.</p>
      <div className="table-scroll">
        <table>
          <thead><tr>
            <th>Supplier</th><th>Risk / 100</th><th>Factories scored</th>
            <th>Toys exposed</th><th>Annual units</th><th>Direct annual retail value</th>
            <th>Finishers affected</th><th>Order-hold annual retail value</th>
          </tr></thead>
          <tbody>{suppliers.map(supplier => (
            <tr key={supplier.supplier_id}>
              <th scope="row">
                <button className="link" aria-pressed={selected === supplier.supplier_id}
                  onClick={() => onSelect(supplier.supplier_id)}>
                  {supplier.supplier_name}
                </button>
                {supplier.flagged === 1 && <span className="flag"> Flagged</span>}
              </th>
              <td>{supplier.score ?? "Unknown"}</td>
              <td>{supplier.scored_factories} / {supplier.factory_count}</td>
              <td>{supplier.exposed_toys}</td>
              <td>{integer.format(supplier.annual_units_exposed)}</td>
              <td>{usd.format(supplier.annual_retail_value_cents / 100)}</td>
              <td>{supplier.exposed_finishers}</td>
              <td>{usd.format(supplier.finisher_hold_value_cents / 100)}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </section>
  );
}

function ToyTable({ toys, supplier, onClear }) {
  return (
    <section>
      <h2>{supplier ? `Highest-risk toys linked to ${supplier.supplier_name}` : "Highest-risk toys"}</h2>
      <p>Up to 25 toys ranked by score. Ties use flagged suppliers, share of suppliers scoring 70 or higher, and annual retail value.</p>
      {supplier && <button onClick={onClear}>Show all suppliers</button>}
      {toys.length === 0 ? <p>No linked toys.</p> : (
        <div className="table-scroll">
          <table>
            <thead><tr>
              <th>Toy</th><th>Finisher</th><th>Risk / 100</th><th>Unknown suppliers</th>
              <th>Flagged suppliers</th><th>Suppliers scoring 70+</th><th>Annual retail value</th>
            </tr></thead>
            <tbody>{toys.map(toy => (
              <tr key={`${toy.finisher_id}/${toy.toy_id}`}>
                <th scope="row">{toy.toy_name} <small>{toy.toy_id}</small></th>
                <td>{toy.finisher_id}</td>
                <td>{toy.score ?? "Unknown"}</td>
                <td>{toy.unknown_suppliers} / {toy.supplier_count}</td>
                <td>{toy.flagged_suppliers}</td>
                <td>{toy.elevated_suppliers} / {toy.supplier_count}</td>
                <td>{usd.format(toy.annual_retail_value_cents / 100)}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function SupplierHistory({ supplier, history }) {
  return (
    <section>
      <h2>{supplier.supplier_name} snapshot history</h2>
      <div className="table-scroll">
        <table>
          <thead><tr><th>UTC date</th><th>Risk / 100</th><th>Factories scored</th>
            <th>Flagged</th><th>Direct annual retail value</th><th>Order-hold annual retail value</th></tr></thead>
          <tbody>{history.map(row => (
            <tr key={row.snapshot_date}>
              <th scope="row">{row.snapshot_date}</th><td>{row.score ?? "Unknown"}</td>
              <td>{row.scored_factories} / {row.factory_count}</td><td>{row.flagged ? "Yes" : "No"}</td>
              <td>{usd.format(row.annual_retail_value_cents / 100)}</td>
              <td>{usd.format(row.finisher_hold_value_cents / 100)}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </section>
  );
}

function FlagControl({ suppliers, selected }) {
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState(false);

  async function submit(event) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setPending(true);
    setMessage("");
    try {
      await readJson("/api/flags", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          supplier_id: fields.get("supplier"),
          flagged: event.nativeEvent.submitter?.value !== "clear",
        }),
      });
      setMessage("Flag saved. Run the pipeline, then refresh to see the new report.");
    } catch (error) {
      setMessage(error.message);
    } finally {
      setPending(false);
    }
  }

  return (
    <details>
      <summary>Update a supplier flag</summary>
      <form onSubmit={submit}>
        <label>Supplier <select name="supplier" key={selected} defaultValue={selected || suppliers[0]?.supplier_id}>
          {suppliers.map(s => <option key={s.supplier_id} value={s.supplier_id}>{s.supplier_name}</option>)}
        </select></label>
        <button value="flag" disabled={pending}>Set flag</button>
        <button value="clear" disabled={pending}>Clear flag</button>
      </form>
      <p role="status">{message}</p>
    </details>
  );
}

function App() {
  const [day, setDay] = useState("");
  const [supplierId, setSupplier] = useState("");
  const [revision, refresh] = useState(0);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams();
    if (day) params.set("date", day);
    if (supplierId) params.set("supplier", supplierId);
    setError("");
    readJson(`/api/reports?${params}`, { signal: controller.signal })
      .then(setData)
      .catch(error => { if (!controller.signal.aborted) setError(error.message); });
    return () => controller.abort();
  }, [day, supplierId, revision]);

  const selected = data?.suppliers.find(s => s.supplier_id === supplierId);
  return (
    <main>
      <h1>FairToy Risk Reports</h1>
      <p>Sample supply-chain data with synthetic inspection and regional labour evidence.</p>
      <div className="controls">
        {data?.batch && <label>Snapshot <select value={day} onChange={event => setDay(event.target.value)}>
          <option value="">Latest</option>
          {data.dates.map(date => <option key={date}>{date}</option>)}
        </select></label>}
        {data?.batch && <label>Supplier <select value={supplierId} onChange={event => setSupplier(event.target.value)}>
          <option value="">All suppliers</option>
          {data.suppliers.map(s => <option key={s.supplier_id} value={s.supplier_id}>{s.supplier_name}</option>)}
        </select></label>}
        <button onClick={() => refresh(value => value + 1)}>Refresh reports</button>
      </div>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">Loading reports…</p>}
      {data && !data.batch && <p>Run <code>docker compose run --rm pipeline</code> to publish the first report.</p>}
      {data?.batch && <>
        <p>Snapshot <strong>{data.batch.snapshot_date} UTC</strong>. Latest inspection: {data.batch.latest_inspection_date ?? "None"}.
          {" "}Regional lookups missing addresses: {data.batch.missing_address_count}, unavailable or pending: {data.batch.labour_unavailable_count},
          {" "}unmatched: {data.batch.labour_unmatched_count}. Inspection rejects: {data.batch.inspection_reject_count}.</p>
        <FlagControl suppliers={data.suppliers} selected={supplierId} />
        <ToyTable toys={data.toys} supplier={selected} onClear={() => setSupplier("")} />
        {selected && <SupplierHistory supplier={selected} history={data.supplier_history} />}
        <SupplierTable suppliers={data.suppliers} selected={supplierId} onSelect={setSupplier} />
      </>}
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
