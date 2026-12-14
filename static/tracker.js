const token = () => localStorage.getItem("token");
const $ = id => document.getElementById(id);
const LABEL = {not_started: "Not started", in_progress: "In progress", completed: "Completed"};
const badge = s => `<span class="badge ${s}">${LABEL[s]}</span>`;
const esc = s => String(s ?? "").replace(/[&<>"']/g,
  c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

function logout() {
  localStorage.clear();
  location.href = "/static/login.html";
}

function guard(role) {
  if (!token() || localStorage.getItem("role") !== role) logout();
}

function note(el, text, bad) {
  el.textContent = text;
  el.className = "note" + (bad ? " bad" : "");
}
async function reject(id) {
  const reason = prompt("Why is this certificate being rejected? The student will see this reason.");
  if (reason === null) return;
  if (reason.trim().length < 3) return alert("Please enter a reason so the student knows what to fix.");
  try {
    await api(`/assignments/${id}/reject`, {method: "PATCH", json: {reason: reason.trim()}});
  } catch (err) { alert(err.message); }
  loadDash();
}
async function api(path, opts = {}) {
  const headers = {};
  if (token()) headers.Authorization = "Bearer " + token();
  if (opts.json) {
    headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(opts.json);
  }
  const res = await fetch(path, {method: opts.method || "GET", headers, body: opts.body});
  if (res.status === 401) { logout(); throw new Error("Session expired."); }
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(typeof err.detail === "string" ? err.detail : "Something went wrong. Check the details and try again.");
  }
  return res.json();
}