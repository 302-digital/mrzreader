// Demo page: <mrz-scanner> does the capturing; this file only renders its results.

const LABELS = [
  ["document_code", "Document type"],
  ["issuing_country", "Issuing country"],
  ["document_number", "Document number", "document_number"],
  ["surname", "Surname"],
  ["given_names", "Given names"],
  ["nationality", "Nationality"],
  ["birth_date", "Date of birth", "birth_date"],
  ["sex", "Sex"],
  ["expiry_date", "Date of expiry", "expiry_date"],
  ["personal_number", "Personal number", "personal_number"],
  ["optional_data", "Optional data"],
  ["optional_data_1", "Optional data 1"],
  ["optional_data_2", "Optional data 2"],
];

const $ = (id) => document.getElementById(id);
const scanner = $("scanner");
let last = null;

function row(label, value, check) {
  const tr = document.createElement("tr");
  const th = document.createElement("th");
  th.textContent = label;
  const td = document.createElement("td");
  if (value !== undefined) td.textContent = value === null || value === "" ? "—" : value;
  if (typeof check === "boolean") {
    const mark = document.createElement("span");
    mark.className = "check " + (check ? "ok" : "bad");
    mark.textContent = check ? "✓" : "✗ check digit";
    td.append(mark);
  }
  tr.append(th, td);
  return tr;
}

function show(data) {
  last = data;
  $("result").hidden = false;
  $("badge").textContent = data.valid ? "VALID" : "CHECK FAILED";
  $("badge").className = "badge " + (data.valid ? "ok" : "warn");
  $("format").textContent = data.format;
  $("time").textContent = data.meta ? `${data.meta.elapsed_ms} ms` : "";

  const rows = [];
  for (const [key, label, check] of LABELS) {
    if (!(key in data.fields)) continue;
    if (data.fields[key] === "" && !check) continue;
    rows.push(row(label, data.fields[key], check ? data.checks[check] ?? undefined : undefined));
  }
  if (typeof data.checks.composite === "boolean") rows.push(row("Composite check", undefined, data.checks.composite));
  $("fields").replaceChildren(...rows);

  $("lines").textContent = data.lines.join("\n");
  const fixes = data.corrections.map((c) => `${c.field} ${c.original} → ${c.corrected}`);
  $("corrections").hidden = !fixes.length;
  $("corrections").textContent = fixes.length ? "Corrected OCR errors: " + fixes.join(", ") : "";
}

scanner.addEventListener("mrz-result", (e) => show(e.detail));

$("copy").addEventListener("click", () => {
  if (last) navigator.clipboard.writeText(JSON.stringify(last, null, 2)).catch(() => {});
});

$("clear").addEventListener("click", () => {
  last = null;
  $("result").hidden = true;
  $("fields").replaceChildren();
  $("lines").textContent = "";
  scanner.reset();
});
