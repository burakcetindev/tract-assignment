import { useState } from "react";
import { ArrowUpRight, Building2, CircleHelp, Layers3, Package, Plus, Wallet, X } from "lucide-react";
import { Blank, ChoiceGroup, Metric, Money, Panel, Risk, count, utcDate } from "./ui.jsx";

const SCENARIO_LIMIT = 8;
const MEASURES = {
  value: { label: "Retail value", direct: "direct_value_cents", hold: "order_hold_value_cents", format: value => <Money cents={value} short /> },
  units: { label: "Annual units", direct: "direct_units", hold: "order_hold_units", format: count },
  toys: { label: "Toy variants", direct: "direct_toys", hold: "order_hold_toys", format: count },
};

export function ScenarioControls({ suppliers, selected, onChange }) {
  const [candidate, setCandidate] = useState("");
  const available = suppliers.filter(row => !selected.includes(row.supplier_id))
    .sort((a, b) => a.supplier_name.localeCompare(b.supplier_name));
  const capped = selected.length >= SCENARIO_LIMIT;

  function addSupplier(event) {
    event.preventDefault();
    if (candidate && !capped && available.some(row => row.supplier_id === candidate)) {
      onChange([...selected, candidate]);
      setCandidate("");
    }
  }

  return (
    <Panel title="Suppliers in this scenario" description="Select up to eight suppliers to model a simultaneous flag. This leaves live flags unchanged.">
      <form className="scenario-form" onSubmit={addSupplier}>
        <label className="control"><span>Supplier to add</span>
          <select value={candidate} disabled={capped} onChange={event => setCandidate(event.target.value)}>
            <option value="">Choose a supplier</option>
            {available.map(row => <option key={row.supplier_id} value={row.supplier_id}>{row.supplier_name}</option>)}
          </select>
        </label>
        <button className="secondary" disabled={!candidate || capped}><Plus size={16} /> Add supplier</button>
        {selected.length > 0 && <button className="text-button" type="button" onClick={() => onChange([])}>Clear selection</button>}
      </form>
      {selected.length > 0 && <ul className="selection-chips" aria-label="Selected suppliers">
        {selected.map(id => {
          const label = suppliers.find(row => row.supplier_id === id)?.supplier_name ?? id;
          return <li key={id}><span>{label}</span><button aria-label={`Remove ${label}`} onClick={() => onChange(selected.filter(value => value !== id))}><X size={15} /></button></li>;
        })}
      </ul>}
    </Panel>
  );
}

function ScenarioMetrics({ finishers }) {
  const sum = key => finishers.reduce((total, row) => total + row[key], 0);
  return (
    <div className="metrics scenario-metrics">
      <Metric icon={Package} tone="violet" caption="Directly linked toys" value={count(sum("direct_toys"))} detail={`${count(sum("shared_toys"))} linked to multiple selected suppliers`} />
      <Metric icon={Building2} tone="blue" caption="Finishers affected" value={count(finishers.length)} detail={`${count(sum("order_hold_toys"))} variants in their assortments`} />
      <Metric icon={Wallet} tone="orange" caption="Direct exposure" value={<Money cents={sum("direct_value_cents")} short />} detail="Annual retail value of linked toys" />
      <Metric icon={Layers3} tone="mint" caption="Order-hold exposure" value={<Money cents={sum("order_hold_value_cents")} short />} detail="Annual retail value of affected assortments" />
    </div>
  );
}

function FinisherComparison({ finishers, selected, measure, onSelect, onMeasure }) {
  const { direct, hold, format } = MEASURES[measure];
  const sorted = [...finishers].sort((a, b) => b[direct] - a[direct] || a.finisher_id.localeCompare(b.finisher_id));
  const max = Math.max(1, ...sorted.map(row => row[hold]));
  return (
    <Panel title="Exposure by finisher" description="Select a finisher to filter the linked-toy preview."
      action={<ChoiceGroup label="Scenario measure" value={measure} options={Object.entries(MEASURES).map(([key, item]) => [key, item.label])} onChange={onMeasure} />}>
      <div className="scenario-chart">
        <div className="scenario-legend"><span><i /> Directly linked</span><span><i /> Full order hold</span>
          {selected && <button className="text-button" onClick={() => onSelect("")}>Show all finishers</button>}
        </div>
        {sorted.map(row => (
          <button key={row.finisher_id} className="scenario-row" type="button" aria-pressed={row.finisher_id === selected}
            onClick={() => onSelect(row.finisher_id === selected ? "" : row.finisher_id)}>
            <strong>{row.finisher_id}</strong>
            <span className="scenario-track" aria-hidden="true">
              <i className="scenario-hold" style={{ width: `${row[hold] / max * 100}%` }} />
              <i className="scenario-direct" style={{ width: `${row[direct] / max * 100}%` }} />
            </span>
            <span className="scenario-values"><span><span className="sr-only">Directly linked </span>{format(row[direct])}</span>
              <span><span className="sr-only">Full order hold </span>{format(row[hold])}</span></span>
          </button>
        ))}
      </div>
    </Panel>
  );
}

export function ScenarioResults({ data, finisher, measure, onFinisher, onMeasure, onToy, pending }) {
  if (!data.finishers.length) return <Panel title="No linked toys"><Blank>The selected suppliers have no toy links in this snapshot.</Blank></Panel>;
  return (
    <>
      <ScenarioMetrics finishers={data.finishers} />
      <FinisherComparison finishers={data.finishers} selected={finisher} measure={measure} onSelect={onFinisher} onMeasure={onMeasure} />
      <Panel title={finisher ? `Linked toys · ${finisher}` : "Highest-value linked toys"}
        description="Up to eight toy variants by annual retail value. Select a toy to open its published history.">
        {pending ? <Blank><span role="status">Loading linked toys…</span></Blank> : !data.toys.length ? <Blank>No linked toys for this finisher.</Blank> : <div className="table-scroll"><table>
          <thead><tr><th>Toy variant</th><th className="numeric">Selected suppliers</th><th className="numeric">Annual retail value</th></tr></thead>
          <tbody>{data.toys.map(toy => <tr key={`${toy.finisher_id}/${toy.toy_id}`}>
            <th scope="row"><button className="entity" onClick={() => onToy(toy)}>
              <span className="entity-icon"><Package size={16} /></span>
              <span>{toy.toy_name}<small>{toy.toy_id} · {toy.finisher_id}</small></span><ArrowUpRight size={13} />
            </button></th>
            <td className="numeric">{toy.selected_links}</td>
            <td className="numeric"><Money cents={toy.annual_retail_value_cents} /></td>
          </tr>)}</tbody>
        </table></div>}
      </Panel>
      <div className="scenario-note"><CircleHelp size={17} /> Exposure is annual shelf value. It estimates the scope of a hold using candidate sourcing links and counts each toy variant once per scope.</div>
    </>
  );
}

export function FactoryEvidence({ rows }) {
  const [filter, setFilter] = useState("all");
  const visible = rows.filter(row => filter === "all" || (filter === "unknown" && row.score == null)
    || (filter === "inspected" && row.inspection_id));
  const unknown = rows.filter(row => row.score == null).length;
  return (
    <Panel title="Factory evidence" description="Regional scores provide area context. The inspection column shows the visit selected for this publication."
      action={<ChoiceGroup label="Factory evidence filter" value={filter} onChange={setFilter}
        options={[["all", `All · ${rows.length}`], ["unknown", `Unknown · ${unknown}`], ["inspected", "Inspected"]]} />}>
      {!visible.length ? <Blank>{rows.length ? "No factories match this evidence filter." : "No factories are linked to this supplier."}</Blank> :
        <div className="table-scroll"><table>
          <thead><tr><th>Factory</th><th>Factory score</th><th>Regional score</th><th>Regional refresh</th><th>Selected inspection</th></tr></thead>
          <tbody>{visible.map(row => <tr key={row.factory_id}>
            <th scope="row">{row.factory_id}</th><td><Risk score={row.score} /></td><td><Risk score={row.labour_score} /></td>
            <td>{row.labour_refreshed_on ? utcDate(row.labour_refreshed_on) : "—"}</td>
            <td>{row.outcome ? <><span className="inspection-outcome">{row.outcome}</span><small className="inspection-date">{utcDate(row.inspected_on)} · {row.inspection_id}</small></> : "—"}</td>
          </tr>)}</tbody>
        </table></div>}
    </Panel>
  );
}
