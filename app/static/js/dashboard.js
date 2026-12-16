(() => {
  const $ = (id) => document.getElementById(id);
  const state = { user: null, resumes: [], adminResumes: [], register: false, polling: false };
  const mutating = new Set(["POST", "PUT", "PATCH", "DELETE"]);
  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
  const toast = (message, error = false) => {
    const node = $("toast"); node.textContent = message; node.className = `toast${error ? " error" : ""}`;
    clearTimeout(toast.timer); toast.timer = setTimeout(() => node.classList.add("hidden"), 3500);
  };
  const csrf = async () => {
    const response = await fetch("/api/auth/csrf", { credentials: "same-origin" });
    const data = await response.json(); return data.csrf_token || "";
  };
  async function api(path, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = new Headers(options.headers || {});
    if (mutating.has(method) && !path.endsWith("/login") && !path.endsWith("/register")) {
      const token = await csrf(); if (token) headers.set("X-CSRF-TOKEN", token);
    }
    if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    const response = await fetch(path, { ...options, method, headers, credentials: "same-origin" });
    if (response.status === 204) return null;
    const contentType = response.headers.get("content-type") || "";
    if (!response.ok) {
      const payload = contentType.includes("json") ? await response.json().catch(() => ({})) : {};
      if (response.status === 401 && state.user) showAuth();
      throw new Error(payload.error || `Request failed (${response.status})`);
    }
    return contentType.includes("json") ? response.json() : response;
  }
  function showAuth() {
    state.user = null; $("app-view").classList.add("hidden"); $("auth-view").classList.remove("hidden");
  }
  function showApp(user) {
    state.user = user; $("auth-view").classList.add("hidden"); $("app-view").classList.remove("hidden");
    $("header-email").textContent = user.email; $("header-role").textContent = user.role === "HR_ADMIN" ? "HR administrator" : "Candidate workspace";
    if (user.role === "HR_ADMIN") { $("admin-view").classList.remove("hidden"); $("candidate-view").classList.add("hidden"); loadAdmin(); }
    else { $("candidate-view").classList.remove("hidden"); $("admin-view").classList.add("hidden"); loadResumes(); }
  }
  function setAuthMode(register) {
    state.register = register; $("auth-title").textContent = register ? "Create your account" : "Welcome back";
    $("auth-subtitle").textContent = register ? "Start with a private candidate workspace." : "Sign in to review your resume insights.";
    $("auth-submit").textContent = register ? "Create account" : "Sign in";
    $("auth-toggle-label").textContent = register ? "Already have an account?" : "New to TalentAI?";
    $("auth-toggle").textContent = register ? "Sign in" : "Create an account";
    $("auth-password").autocomplete = register ? "new-password" : "current-password";
  }
  $("auth-toggle").addEventListener("click", () => setAuthMode(!state.register));
  $("auth-form").addEventListener("submit", async (event) => {
    event.preventDefault(); const button = $("auth-submit"); button.disabled = true;
    try {
      const payload = { email: $("auth-email").value.trim(), password: $("auth-password").value };
      const data = await api(state.register ? "/api/auth/register" : "/api/auth/login", { method: "POST", body: JSON.stringify(payload) });
      $("auth-password").value = ""; showApp(data.user); toast(state.register ? "Account created" : "Signed in");
    } catch (error) { toast(error.message, true); } finally { button.disabled = false; }
  });
  $("logout-button").addEventListener("click", async () => { try { await api("/api/auth/logout", { method: "POST" }); } catch (_) {} showAuth(); });

  function scoreBar(label, value) {
    if (value === null || value === undefined) return "";
    const n = Math.max(0, Math.min(100, Number(value)));
    return `<div class="score-card"><div class="mb-2 flex items-center justify-between gap-2"><span class="text-xs font-medium text-slate-600">${esc(label)}</span><span class="text-sm font-bold">${n.toFixed(0)}</span></div><div class="score-track"><div class="score-fill" style="width:${n}%"></div></div></div>`;
  }
  function statusBadge(status) { const value = String(status || "PENDING").toLowerCase(); return `<span class="status-badge status-${esc(value)}">${esc(value)}</span>`; }
  const skillVocabulary = ["Python", "Java", "JavaScript", "TypeScript", "C++", "SQL", "PostgreSQL", "MongoDB", "Flask", "Django", "React", "Node.js", "AWS", "Docker", "Kubernetes", "Git", "Linux", "Machine Learning", "TensorFlow", "PyTorch", "NLP", "REST API", "GraphQL", "CI/CD"];
  function skillsMarkup(skills) { return (skills || []).length ? skills.map((skill) => `<span class="skill-badge">${esc(skill)}</span>`).join("") : '<span class="text-xs text-slate-400">No skills detected yet</span>'; }
  function notDetectedMarkup(skills) { const present = new Set(skills || []); return skillVocabulary.filter((skill) => !present.has(skill)).map((skill) => `<span class="skill-badge !border-slate-200 !bg-slate-50 !text-slate-500">${esc(skill)}</span>`).join(""); }
  function renderResumeCard(resume) {
    const complete = resume.status === "COMPLETED";
    const feedback = Array.isArray(resume.improvement_feedback) ? resume.improvement_feedback : [];
    return `<article class="p-5"><div class="flex flex-wrap items-start justify-between gap-3"><div><h3 class="font-semibold">${esc(resume.full_name || resume.original_filename)}</h3><p class="mt-1 text-xs text-slate-500">${esc(resume.email || "Processing candidate profile")} · ${new Date(resume.created_at).toLocaleString()}</p></div><div class="flex items-center gap-2">${statusBadge(resume.status)}${complete ? `<a class="button-secondary !px-3 !py-2 text-xs" href="/api/resumes/${encodeURIComponent(resume.id)}/download">Download</a>` : ""}</div></div>
      ${complete ? `<div class="mt-5 grid grid-cols-2 gap-2 sm:grid-cols-5">${scoreBar("Impact", resume.impact_score)}${scoreBar("Brevity", resume.brevity_score)}${scoreBar("Style", resume.style_score)}${scoreBar("Soft skills", resume.soft_skills_score)}<div class="rounded-xl bg-indigo-50 p-3"><p class="text-xs text-indigo-700">Overall</p><p class="mt-1 text-2xl font-bold text-indigo-950">${Number(resume.overall_score || 0).toFixed(0)}</p></div></div><div class="mt-4"><p class="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Detected skills in this resume</p>${skillsMarkup(resume.technical_skills)}</div><div class="mt-4"><p class="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Not detected in this resume (not an assessment of ability)</p>${notDetectedMarkup(resume.technical_skills)}</div><div class="mt-4 rounded-lg bg-amber-50 p-3"><p class="text-xs font-semibold text-amber-900">Improvement recommendations</p><ul class="mt-2 list-disc space-y-1 pl-4 text-sm text-amber-950">${feedback.map((tip) => `<li>${esc(tip)}</li>`).join("") || '<li>Review the resume details for recommendations.</li>'}</ul></div>` : `<p class="mt-4 text-sm text-slate-500">${resume.status === "FAILED" ? esc(resume.processing_error || "Processing failed") : "Your resume is queued for extraction and scoring. This panel refreshes automatically."}</p>`}
      </article>`;
  }
  async function loadResumes() {
    try {
      const data = await api("/api/resumes?limit=100"); state.resumes = data.resumes || [];
      $("candidate-resumes").innerHTML = state.resumes.length ? state.resumes.map(renderResumeCard).join("") : '<p class="p-6 text-sm text-slate-500">No resumes yet. Upload a PDF, DOCX, or TXT file to begin.</p>';
      if (!state.polling && state.resumes.some((row) => ["PENDING", "PROCESSING"].includes(row.status))) {
        state.polling = true; setTimeout(async () => { state.polling = false; if (state.user && state.user.role !== "HR_ADMIN") await loadResumes(); }, 5000);
      }
    } catch (error) { $("candidate-resumes").innerHTML = `<p class="p-6 text-sm text-red-700">${esc(error.message)}</p>`; }
  }
  $("refresh-resumes").addEventListener("click", loadResumes);
  const fileInput = $("resume-file");
  $("choose-file").addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => { const file = fileInput.files[0]; if (file) uploadFile(file); });
  const zone = $("dropzone");
  zone.addEventListener("dragover", (event) => { event.preventDefault(); zone.classList.add("dragover"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("dragover"));
  zone.addEventListener("drop", (event) => { event.preventDefault(); zone.classList.remove("dragover"); const file = event.dataTransfer.files[0]; if (file) uploadFile(file); });
  async function uploadFile(file) {
    if (file.size > 20 * 1024 * 1024) { toast("File exceeds the 20 MiB upload limit", true); return; }
    $("selected-file").textContent = `Uploading ${file.name}…`;
    const form = new FormData(); form.append("file", file);
    try { const result = await api("/api/resumes/upload", { method: "POST", body: form }); toast("Resume queued for processing"); $("selected-file").textContent = `${file.name} · ${result.status}`; await loadResumes(); }
    catch (error) { $("selected-file").textContent = ""; toast(error.message, true); }
  }

  function renderRag(node, data) {
    const intro = `<p class="mb-3 text-sm text-slate-600">${esc(data.answer || "Matching passages")}</p>`;
    const results = (data.results || []).map((row) => `<article class="citation"><div class="flex flex-wrap items-center justify-between gap-2"><p class="text-sm font-semibold">${esc(row.candidate_name || "Candidate")} <span class="font-normal text-slate-500">· ${esc(row.section)}</span></p><span class="text-xs text-slate-500">Match ${Math.round(Number(row.confidence) * 100)}%</span></div><p class="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-700">“${esc(row.snippet)}”</p><p class="mt-2 text-xs text-indigo-700">Citation: ${esc(row.candidate_id)} · ${esc(row.section)}</p></article>`).join("");
    node.innerHTML = intro + (results || '<p class="text-sm text-slate-500">No matching passages found.</p>');
  }
  async function runRag(query, target) { target.innerHTML = '<p class="text-sm text-slate-500">Searching resume passages…</p>'; try { const data = await api("/api/rag/search", { method: "POST", body: JSON.stringify({ query, limit: 10 }) }); renderRag(target, data); } catch (error) { target.innerHTML = `<p class="text-sm text-red-700">${esc(error.message)}</p>`; } }
  $("candidate-rag-form").addEventListener("submit", (event) => { event.preventDefault(); runRag($("candidate-rag-query").value.trim(), $("candidate-rag-results")); });
  $("admin-rag-form").addEventListener("submit", (event) => { event.preventDefault(); runRag($("admin-rag-query").value.trim(), $("admin-rag-results")); });

  function renderKpis(payload) {
    const kpis = payload.kpis || {};
    const entries = [["Total applicants", kpis.total ?? 0], ["Average talent score", kpis.average_score ?? "—"], ["In queue", Number(kpis.pending || 0) + Number(kpis.processing || 0)], ["Top skills", (payload.top_skills || []).slice(0, 3).map((item) => item.skill).join(", ") || "—"]];
    $("admin-kpis").innerHTML = entries.map(([label, value]) => `<article class="kpi-card"><p class="kpi-label">${esc(label)}</p><p class="kpi-value">${esc(value)}</p>${label === "In queue" ? `<p class="mt-1 text-xs text-slate-400">${esc(kpis.failed || 0)} failed</p>` : ""}</article>`).join("");
    const skills = payload.top_skills || []; $("admin-skill").innerHTML = '<option value="">All skills</option>' + skills.map((item) => `<option value="${esc(item.skill)}">${esc(item.skill)} (${esc(item.count)})</option>`).join("");
  }
  function renderAdminRows(rows) {
    state.adminResumes = rows;
    if (!rows.length) { $("admin-candidates").innerHTML = '<tr><td colspan="8" class="p-6 text-center text-slate-500">No candidates match those filters.</td></tr>'; return; }
    $("admin-candidates").innerHTML = rows.map((row, index) => `<tr class="candidate-row" data-index="${index}"><td><p class="font-semibold">${esc(row.full_name || row.original_filename)}</p><p class="mt-1 text-xs text-slate-500">${esc(row.email || "No email detected")}</p></td><td class="max-w-52">${(row.technical_skills || []).slice(0, 4).map((skill) => `<span class="skill-badge">${esc(skill)}</span>`).join("") || '<span class="text-xs text-slate-400">—</span>'}</td><td>${esc(row.impact_score ?? "—")}</td><td>${esc(row.brevity_score ?? "—")}</td><td>${esc(row.style_score ?? "—")}</td><td>${esc(row.soft_skills_score ?? "—")}</td><td class="font-bold">${esc(row.overall_score ?? "—")}</td><td>${statusBadge(row.status)}</td></tr>`).join("");
    $("admin-candidates").querySelectorAll(".candidate-row").forEach((tr) => tr.addEventListener("click", () => openDrawer(state.adminResumes[Number(tr.dataset.index)])));
  }
  async function loadAdmin() {
    try {
      const [overview] = await Promise.all([api("/api/admin/overview")]); renderKpis(overview); await filterAdmin();
    } catch (error) { toast(error.message, true); }
  }
  async function filterAdmin() {
    const params = new URLSearchParams(); const q = $("admin-search").value.trim(); const skill = $("admin-skill").value;
    if (q) params.set("q", q); if (skill) params.set("skill", skill);
    try { const data = await api(`/api/resumes?limit=250&${params}`); renderAdminRows(data.resumes || []); }
    catch (error) { toast(error.message, true); }
  }
  $("admin-filter").addEventListener("click", filterAdmin);
  $("admin-search").addEventListener("keydown", (event) => { if (event.key === "Enter") filterAdmin(); });
  $("export-button").addEventListener("click", (event) => { event.preventDefault(); const params = new URLSearchParams(); if ($("admin-search").value.trim()) params.set("q", $("admin-search").value.trim()); if ($("admin-skill").value) params.set("skill", $("admin-skill").value); window.location.href = `/api/admin/export-csv?${params}`; });

  function openDrawer(row) {
    $("drawer-name").textContent = row.full_name || row.original_filename; $("drawer-contact").textContent = [row.email, row.phone].filter(Boolean).join(" · ") || "Contact details not detected";
    const feedback = Array.isArray(row.improvement_feedback) ? row.improvement_feedback : [];
    $("drawer-content").innerHTML = `<div class="grid grid-cols-2 gap-2">${scoreBar("Impact", row.impact_score)}${scoreBar("Brevity", row.brevity_score)}${scoreBar("Style", row.style_score)}${scoreBar("Soft skills", row.soft_skills_score)}</div><div class="rounded-xl bg-indigo-50 p-4"><p class="text-xs font-medium text-indigo-700">Overall talent score</p><p class="mt-1 text-3xl font-bold text-indigo-950">${esc(row.overall_score ?? "—")}</p></div><div><h3 class="text-sm font-semibold">Detected skills</h3><div class="mt-2">${skillsMarkup(row.technical_skills)}</div></div><div><h3 class="text-sm font-semibold">Improvement recommendations</h3><ul class="mt-2 list-disc space-y-2 pl-5 text-sm text-slate-600">${feedback.map((tip) => `<li>${esc(tip)}</li>`).join("") || "<li>Recommendations appear after processing completes.</li>"}</ul></div><div class="rounded-lg bg-slate-50 p-3 text-sm"><p><span class="font-medium">File:</span> ${esc(row.original_filename)}</p><p class="mt-1"><span class="font-medium">Status:</span> ${esc(row.status)}</p><p class="mt-1"><span class="font-medium">Uploaded:</span> ${esc(new Date(row.created_at).toLocaleString())}</p></div><a class="button-primary inline-flex" href="/api/resumes/${encodeURIComponent(row.id)}/download">Download original resume</a>`;
    $("candidate-drawer").classList.add("open"); $("candidate-drawer").setAttribute("aria-hidden", "false"); $("drawer-backdrop").classList.remove("hidden");
  }
  function closeDrawer() { $("candidate-drawer").classList.remove("open"); $("candidate-drawer").setAttribute("aria-hidden", "true"); $("drawer-backdrop").classList.add("hidden"); }
  $("drawer-close").addEventListener("click", closeDrawer); $("drawer-backdrop").addEventListener("click", closeDrawer);

  (async () => {
    try { const data = await api("/api/auth/me"); showApp(data.user); }
    catch (_) { showAuth(); }
  })();
})();
