const state = { sourceKind: "url", document: null, spec: null, validation: null, seedToken: null };
const $ = (id) => document.getElementById(id);

function showResult(id, message, kind = "") {
  const el = $(id);
  el.textContent = message;
  el.className = `result ${kind}`.trim();
}

function errorMessage(error) {
  if (error instanceof Error) return error.message;
  return String(error);
}

function clearNode(node) {
  node.replaceChildren();
}

function appendTextElement(parent, tag, text, className = "") {
  const element = document.createElement(tag);
  element.textContent = String(text ?? "");
  if (className) element.className = className;
  parent.appendChild(element);
  return element;
}

function appendFinding(container, item) {
  const severity = String(item.severity || "info");
  const node = document.createElement("div");
  node.className = `finding ${severity}`;
  appendTextElement(node, "strong", severity.toUpperCase());
  node.appendChild(document.createTextNode(" "));
  appendTextElement(node, "code", item.code || "UNKNOWN");
  appendTextElement(node, "div", item.message || "");
  if (item.path) appendTextElement(node, "small", item.path);
  container.appendChild(node);
}

function safeArtifactUrl(value) {
  const parsed = new URL(String(value), window.location.origin);
  if (parsed.origin !== window.location.origin || !parsed.pathname.startsWith("/api/artifacts/")) {
    throw new Error("서버가 안전하지 않은 다운로드 주소를 반환했습니다.");
  }
  return `${parsed.pathname}${parsed.search}`;
}

function appendDownload(container, item) {
  const link = document.createElement("a");
  link.className = "download";
  link.href = safeArtifactUrl(item.url);
  appendTextElement(link, "strong", `${item.kind}${item.verified ? " · VERIFIED" : ""}`);
  appendTextElement(link, "span", item.filename);
  appendTextElement(link, "small", `SHA-256 ${item.sha256}`);
  if (item.note) appendTextElement(link, "small", item.note);
  container.appendChild(link);
}

async function request(url, options = {}) {
  const response = await fetch(url, options);
  const contentType = response.headers.get("content-type") || "";
  const value = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    const detail = typeof value === "object" ? (value.detail || JSON.stringify(value)) : value;
    throw new Error(detail || `${response.status} ${response.statusText}`);
  }
  return value;
}

function parseSpec() {
  const text = $("spec-json").value.trim();
  if (!text) throw new Error("JournalStyleSpec JSON이 없습니다.");
  return JSON.parse(text);
}

function llmConfig() {
  return {
    provider: $("llm-provider").value,
    base_url: $("llm-base").value.trim(),
    model: $("llm-model").value.trim(),
    api_key: $("llm-key").value || null,
    timeout_seconds: Number($("llm-timeout").value),
    temperature: 0,
    max_context_chars: Number($("llm-context").value),
    verify_tls: true,
    allow_remote_endpoint: $("llm-allow-remote").checked
  };
}

function setProviderDefaults() {
  const provider = $("llm-provider").value;
  if (provider === "ollama") $("llm-base").value = "http://127.0.0.1:11434";
  if (provider === "openai_compatible") $("llm-base").value = "http://127.0.0.1:1234";
  if (provider === "mock") {
    $("llm-base").value = "http://127.0.0.1";
    $("llm-model").placeholder = "내장 예시는 자동 설정됩니다";
  } else {
    $("llm-model").placeholder = "예: qwen3:8b";
  }
}

for (const tab of document.querySelectorAll(".tab")) {
  tab.addEventListener("click", () => {
    state.sourceKind = tab.dataset.source;
    document.querySelectorAll(".tab").forEach((item) => item.classList.toggle("active", item === tab));
    document.querySelectorAll(".source-panel").forEach((panel) => panel.classList.toggle("hidden", panel.dataset.panel !== state.sourceKind));
  });
}

$("llm-provider").addEventListener("change", setProviderDefaults);

$("load-example").addEventListener("click", async () => {
  try {
    const [source, spec] = await Promise.all([
      request("/static/example-guidelines.txt"),
      request("/static/example-style-spec.json")
    ]);
    state.sourceKind = "text";
    document.querySelector('[data-source="text"]').click();
    $("source-text").value = source;
    state.spec = spec;
    $("spec-json").value = JSON.stringify(spec, null, 2);
    $("llm-provider").value = "mock";
    setProviderDefaults();
    $("llm-model").value = JSON.stringify(spec);
    $("validate").disabled = false;
    showResult("source-result", "내장 회귀시험 예시를 불러왔습니다. '소스 읽기' 후 추출하거나 바로 검증할 수 있습니다.", "good");
  } catch (error) {
    showResult("source-result", errorMessage(error), "error");
  }
});

$("ingest").addEventListener("click", async () => {
  try {
    showResult("source-result", "소스를 읽는 중입니다.");
    let documentValue;
    if (state.sourceKind === "file") {
      const file = $("source-file").files[0];
      if (!file) throw new Error("소스 파일을 선택하십시오.");
      const form = new FormData();
      form.append("file", file);
      documentValue = await request("/api/ingest/file", { method: "POST", body: form });
    } else {
      const payload = { kind: state.sourceKind, url: null, text: null, title: null };
      if (state.sourceKind === "url") payload.url = $("source-url").value.trim();
      if (state.sourceKind === "text") payload.text = $("source-text").value;
      if (state.sourceKind === "html") payload.text = $("source-html").value;
      documentValue = await request("/api/ingest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
    }
    state.document = documentValue;
    $("extract").disabled = false;
    showResult("source-result", `${documentValue.title || "제목 없음"}\n${documentValue.lines.length}개 줄 · SHA-256 ${documentValue.sha256}`, "good");
  } catch (error) {
    showResult("source-result", errorMessage(error), "error");
  }
});

$("models").addEventListener("click", async () => {
  try {
    showResult("llm-result", "로컬 서버에 연결 중입니다.");
    const value = await request("/api/llm/models", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(llmConfig())
    });
    const list = $("model-list");
    clearNode(list);
    for (const model of value.models) {
      const option = document.createElement("option");
      option.value = model;
      list.appendChild(option);
    }
    if (value.models.length === 1) $("llm-model").value = value.models[0];
    showResult("llm-result", `${value.models.length}개 모델: ${value.models.join(", ") || "없음"}`, value.models.length ? "good" : "");
  } catch (error) {
    showResult("llm-result", errorMessage(error), "error");
  }
});

$("extract").addEventListener("click", async () => {
  try {
    if (!state.document) throw new Error("먼저 소스를 읽으십시오.");
    showResult("llm-result", "근거 줄을 유지하면서 참고문헌 규칙을 추출하고 있습니다.");
    const value = await request("/api/extract", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ document: state.document, llm: llmConfig(), strict: true, journal_hint: null })
    });
    state.spec = value;
    $("spec-json").value = JSON.stringify(value, null, 2);
    $("validate").disabled = false;
    showResult("llm-result", `추출 완료: ${value.templates.length}개 reference type, 미해결 ${value.unresolved.length}건`, value.unresolved.length ? "" : "good");
  } catch (error) {
    showResult("llm-result", errorMessage(error), "error");
  }
});

$("format-json").addEventListener("click", () => {
  try {
    $("spec-json").value = JSON.stringify(parseSpec(), null, 2);
  } catch (error) {
    showResult("llm-result", errorMessage(error), "error");
  }
});

$("spec-json").addEventListener("input", () => {
  $("validate").disabled = !$("spec-json").value.trim();
  $("compile").disabled = true;
});

$("validate").addEventListener("click", async () => {
  const findings = $("findings");
  try {
    const spec = parseSpec();
    const strict = $("strict-validation").checked;
    const report = await request("/api/validate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ spec, strict })
    });
    state.spec = spec;
    state.validation = report;
    $("score-row").classList.remove("hidden");
    $("score").textContent = (report.score * 100).toFixed(1);
    const badge = $("pass-badge");
    badge.textContent = report.passed ? "검증 통과" : "생성 차단";
    badge.className = `status ${report.passed ? "good" : "bad"}`;
    clearNode(findings);
    if (!report.findings.length) {
      appendFinding(findings, { severity: "info", code: "OK", message: "검증 지적사항이 없습니다." });
    }
    for (const item of report.findings) appendFinding(findings, item);
    const html = await request("/api/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ spec, records: [] })
    });
    const frame = $("preview-frame");
    frame.srcdoc = html;
    frame.classList.remove("hidden");
    $("compile").disabled = false;
  } catch (error) {
    clearNode(findings);
    appendFinding(findings, { severity: "blocker", code: "REQUEST_FAILED", message: errorMessage(error) });
  }
});

$("upload-seed").addEventListener("click", async () => {
  try {
    const file = $("seed-file").files[0];
    if (!file) throw new Error("시드 .ens 파일을 선택하십시오.");
    showResult("seed-result", "시드 구조와 무손실 round-trip을 검사 중입니다.");
    const form = new FormData();
    form.append("file", file);
    const value = await request("/api/seeds/upload", { method: "POST", body: form });
    state.seedToken = value.token;
    const i = value.inspection;
    showResult("seed-result", `${value.filename}\n서명 ${i.signature} · ${i.citation_mode} · ${i.reference_types.length}개 템플릿 · 무손실 round-trip ${i.roundtrip_exact}`, "good");
  } catch (error) {
    state.seedToken = null;
    showResult("seed-result", errorMessage(error), "error");
  }
});

$("compile-mode").addEventListener("change", () => {
  const blueprint = $("compile-mode").value === "blueprint_only";
  $("seed-file").disabled = blueprint;
  $("upload-seed").disabled = blueprint;
});

$("compile").addEventListener("click", async () => {
  try {
    const spec = parseSpec();
    const mode = $("compile-mode").value;
    if (mode !== "blueprint_only" && !state.seedToken) {
      throw new Error("먼저 유효한 시드 .ens를 검사·업로드하십시오.");
    }
    showResult("compile-result", "검증 보고서와 스타일 패키지를 생성 중입니다.");
    clearNode($("downloads"));
    const value = await request("/api/compile", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        spec,
        mode,
        seed_token: state.seedToken,
        finalize_with_endnote: mode === "strict_native",
        endnote_executable: $("endnote-executable").value.trim() || null
      })
    });
    showResult("compile-result", `${value.success ? "성공" : "차단"}: ${value.message}`, value.success ? "good" : "error");
    const container = $("downloads");
    for (const item of value.downloads) appendDownload(container, item);
  } catch (error) {
    showResult("compile-result", errorMessage(error), "error");
  }
});

(async () => {
  try {
    const value = await request("/api/health");
    const el = $("health");
    el.textContent = `로컬 서버 ${value.version}`;
    el.className = "status good";
  } catch (error) {
    const el = $("health");
    el.textContent = "서버 연결 실패";
    el.className = "status bad";
  }
})();
