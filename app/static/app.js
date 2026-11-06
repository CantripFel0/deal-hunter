// Listing actions (watch / seen / dismiss / bought) without a page reload.
document.addEventListener("click", async (e) => {
  const btn = e.target.closest(".act");
  if (!btn) return;
  const row = btn.closest(".listing");
  let status = btn.dataset.status;
  // clicking the active state again toggles back to "seen"
  if (row.classList.contains("status-" + status) && status !== "seen") status = "seen";
  const body = new FormData();
  body.set("status", status);
  const r = await fetch(`/listings/${row.dataset.id}/status`, { method: "POST", body });
  if (!r.ok) return;
  row.className = row.className.replace(/status-\S+/, "status-" + status);
  row.querySelectorAll(".badge.inline").forEach((b) => b.remove());
  if (status === "dismissed" && !location.search.includes("dismissed")) {
    row.style.transition = "opacity .25s"; row.style.opacity = "0";
    setTimeout(() => row.remove(), 250);
  }
});

// Photo picker preview + drag & drop.
const drop = document.getElementById("photo-drop");
if (drop) {
  const input = document.getElementById("photo-input");
  const img = document.getElementById("photo-preview");
  const hint = document.getElementById("photo-hint");
  const show = (file) => {
    if (!file) return;
    img.src = URL.createObjectURL(file); img.hidden = false; hint.hidden = true;
  };
  input.addEventListener("change", () => show(input.files[0]));
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, () => drop.classList.remove("drag")));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    if (e.dataTransfer.files.length) { input.files = e.dataTransfer.files; show(input.files[0]); }
  });
}

// While a check is running, poll and refresh when it finishes.
const st = document.getElementById("run-status");
if (st && st.dataset.running === "1") {
  const poll = setInterval(async () => {
    try {
      const s = await (await fetch("/api/status")).json();
      if (!s.running) { clearInterval(poll); location.reload(); }
    } catch { /* ignore */ }
  }, 2500);
}
