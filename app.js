"use strict";

const days = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const entryForm = document.querySelector("#entry-form");
const summaryForm = document.querySelector("#summary-form");
const message = document.querySelector("#message");
let lookups = {};

function localDate() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

function formatMinutes(minutes) {
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, "0")}m`;
}

async function request(path, options) {
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Request failed.");
  return result;
}

function showError(error) {
  message.textContent = error.message;
  message.className = "error";
}

function showSuccess(text) {
  message.textContent = text;
  message.className = "success";
}

function fillSelect(select, items, placeholder) {
  const previous = select.value;
  select.replaceChildren(new Option(placeholder, ""));
  for (const item of items) select.add(new Option(item.name, item.id));
  if ([...select.options].some(option => option.value === previous)) select.value = previous;
}

function updateCategory() {
  const project = lookups.projects?.find(item => String(item.id) === entryForm.elements.project_id.value);
  document.querySelector("#project-category").textContent = project?.category || "—";
}

async function loadLookups() {
  lookups = await request("/api/lookups");
  fillSelect(entryForm.elements.user_id, lookups.users, "Select a user");
  fillSelect(entryForm.elements.project_id, lookups.projects, "Select a project");
  fillSelect(entryForm.elements.activity_id, lookups.activities, "Select an activity");
  fillSelect(summaryForm.elements.user_id, lookups.users, "All users");
  for (const kind of ["users", "projects", "activities"]) {
    const list = document.querySelector(`#${kind}-list`);
    list.replaceChildren();
    for (const item of lookups[kind]) {
      const li = document.createElement("li");
      li.textContent = item.category ? `${item.name} (${item.category})` : item.name;
      list.append(li);
    }
  }
  updateCategory();
}

function updateDay() {
  const value = entryForm.elements.date.value;
  if (value) {
    const [year, month, day] = value.split("-").map(Number);
    const date = new Date(0);
    date.setFullYear(year, month - 1, day);
    entryForm.elements.day_of_week.value = days[date.getDay()];
  }
}

function updateDuration() {
  const start = entryForm.elements.start_time.value;
  const end = entryForm.elements.end_time.value;
  let text = "—";
  if (start && end) {
    const minutes = value => {
      const [hours, mins] = value.split(":").map(Number);
      return hours * 60 + mins;
    };
    text = formatMinutes((minutes(end) - minutes(start) + 1440) % 1440);
  }
  document.querySelector("#duration").textContent = text;
}

function renderRows(selector, data, fields) {
  const body = document.querySelector(selector);
  body.replaceChildren();
  for (const item of data) {
    const tr = document.createElement("tr");
    for (const field of fields) {
      const td = document.createElement("td");
      td.textContent = field === "minutes" ? formatMinutes(item[field]) : item[field];
      tr.append(td);
    }
    body.append(tr);
  }
  if (!data.length) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = fields.length;
    td.textContent = "No entries found.";
    tr.append(td);
    body.append(tr);
  }
}

function showPage() {
  const page = ["entry", "summary", "settings"].includes(location.hash.slice(1))
    ? location.hash.slice(1) : "entry";
  for (const section of document.querySelectorAll("main > section")) {
    section.hidden = section.id !== page;
  }
  for (const link of document.querySelectorAll("nav a")) {
    if (link.hash === `#${page}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}

async function loadEntries() {
  const data = await request("/api/entries");
  renderRows("#entries", data, ["entry_date", "day_of_week", "user", "start_time", "end_time",
    "minutes", "project", "category", "activity", "notes"]);
}

async function loadSummary() {
  const params = new URLSearchParams({week: summaryForm.elements.week.value});
  if (summaryForm.elements.user_id.value) params.set("user_id", summaryForm.elements.user_id.value);
  const data = await request(`/api/summary?${params}`);
  document.querySelector("#week-range").textContent = `Week: ${data.start} to ${data.end}`;
  renderRows("#summary-rows", data.items, ["entry_date", "day_of_week", "project", "category", "activity", "minutes"]);
  document.querySelector("#week-total").textContent = `Week total: ${formatMinutes(data.items.reduce((sum, item) => sum + item.minutes, 0))}`;
}

entryForm.elements.day_of_week.replaceChildren(...days.slice(1).concat(days[0]).map(day => new Option(day, day)));
entryForm.elements.date.value = localDate();
summaryForm.elements.week.value = localDate();
showPage();
window.addEventListener("hashchange", showPage);
updateDay();
entryForm.elements.date.addEventListener("change", updateDay);
entryForm.elements.start_time.addEventListener("input", updateDuration);
entryForm.elements.end_time.addEventListener("input", updateDuration);
entryForm.elements.project_id.addEventListener("change", updateCategory);

entryForm.addEventListener("submit", async event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(entryForm));
  for (const key of ["user_id", "project_id", "activity_id"]) data[key] = Number(data[key]);
  try {
    await request("/api/entries", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)});
    entryForm.elements.notes.value = "";
    await Promise.all([loadEntries(), loadSummary()]);
    showSuccess("Time entry saved.");
  } catch (error) {
    showError(error);
  }
});

summaryForm.addEventListener("submit", async event => {
  event.preventDefault();
  try {
    await loadSummary();
    message.textContent = "";
  } catch (error) {
    showError(error);
  }
});

for (const form of document.querySelectorAll(".lookup-form")) {
  form.addEventListener("submit", async event => {
    event.preventDefault();
    try {
      await request(`/api/lookups/${form.dataset.kind}`, {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify(Object.fromEntries(new FormData(form)))
      });
      form.reset();
      await loadLookups();
      showSuccess("List updated.");
    } catch (error) {
      showError(error);
    }
  });
}

Promise.all([loadLookups(), loadEntries(), loadSummary()]).catch(showError);
