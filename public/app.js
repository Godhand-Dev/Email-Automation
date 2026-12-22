const EMAIL_REGEX = /^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/;

const state = {
  fileRecipients: [],   // [{ email, name, fields }]
  manualEmails: [],     // string[]
  generatedHtml: "",
  maxPerRequest: 50,
};

// DOM References
const el = {
  serverStatus: document.getElementById("server-status"),
  alertBanner: document.getElementById("alert-banner"),
  dropZone: document.getElementById("drop-zone"),
  fileInput: document.getElementById("file-input"),
  fileSummary: document.getElementById("file-summary"),
  manualEmails: document.getElementById("manual-emails"),
  manualStats: document.getElementById("manual-stats"),
  totalUniqueBadge: document.getElementById("total-unique-badge"),
  recipientPreviewWrapper: document.getElementById("recipient-preview-wrapper"),
  mergedCount: document.getElementById("merged-count"),
  recipientList: document.getElementById("recipient-list"),
  clearRecipientsBtn: document.getElementById("clear-recipients-btn"),
  batchWarning: document.getElementById("batch-warning"),
  maxBatchLabel: document.getElementById("max-batch-label"),
  subjectInput: document.getElementById("subject-input"),
  contentInput: document.getElementById("content-input"),
  designInput: document.getElementById("design-input"),
  presetChips: document.querySelectorAll("#preset-chips .chip"),
  generateBtn: document.getElementById("generate-btn"),
  generateSpinner: document.getElementById("generate-spinner"),
  generateBtnText: document.getElementById("generate-btn-text"),
  regenerateBtn: document.getElementById("regenerate-btn"),
  previewEmpty: document.getElementById("preview-empty"),
  previewIframe: document.getElementById("preview-iframe"),
  toggleBtns: document.querySelectorAll(".device-toggle .toggle-btn"),
  sendBtn: document.getElementById("send-btn"),
  sendSpinner: document.getElementById("send-spinner"),
  sendBtnText: document.getElementById("send-btn-text"),
  sendSummary: document.getElementById("send-summary"),
  confirmModal: document.getElementById("confirm-modal"),
  modalBody: document.getElementById("modal-body"),
  modalCancelBtn: document.getElementById("modal-cancel-btn"),
  modalConfirmBtn: document.getElementById("modal-confirm-btn"),
};

function showAlert(message, type = "error") {
  el.alertBanner.textContent = message;
  el.alertBanner.className = `alert alert-${type}`;
}

function clearAlert() {
  el.alertBanner.className = "alert hidden";
  el.alertBanner.textContent = "";
}

function getMergedRecipients() {
  const seen = new Set();
  const merged = [];

  for (const r of state.fileRecipients) {
    const email = (r.email || "").trim().toLowerCase();
    if (EMAIL_REGEX.test(email) && !seen.has(email)) {
      seen.add(email);
      merged.push({ email, name: r.name || "", fields: r.fields || {} });
    }
  }

  for (const raw of state.manualEmails) {
    const email = raw.trim().toLowerCase();
    if (EMAIL_REGEX.test(email) && !seen.has(email)) {
      seen.add(email);
      merged.push({ email, name: "", fields: {} });
    }
  }

  return merged;
}

function updateSendButtonState() {
  const merged = getMergedRecipients();
  const hasSubject = el.subjectInput.value.trim().length > 0;
  const hasTemplate = state.generatedHtml.trim().length > 0;
  const withinLimit = merged.length <= state.maxPerRequest;

  el.sendBtn.disabled = !(merged.length > 0 && hasSubject && hasTemplate && withinLimit);
  el.regenerateBtn.disabled = !hasTemplate;
}

function renderRecipients() {
  const merged = getMergedRecipients();
  el.totalUniqueBadge.textContent = `${merged.length} unique`;
  el.mergedCount.textContent = merged.length;

  if (merged.length === 0) {
    el.recipientPreviewWrapper.classList.add("hidden");
  } else {
    el.recipientPreviewWrapper.classList.remove("hidden");
    el.recipientList.innerHTML = merged
      .map(
        (r) => `
        <li>
          <span>${r.name ? `<strong>${escapeHtml(r.name)}</strong> &lt;${escapeHtml(r.email)}&gt;` : escapeHtml(r.email)}</span>
          <button type="button" class="remove-item-btn" data-email="${escapeHtml(r.email)}" title="Remove">&times;</button>
        </li>`
      )
      .join("");
  }

  if (merged.length > state.maxPerRequest) {
    el.batchWarning.textContent =
      `You have ${merged.length} recipients, exceeding the ${state.maxPerRequest}-per-request batch limit. ` +
      `Remove extras or split into smaller batches to avoid Vercel serverless timeouts.`;
    el.batchWarning.classList.remove("hidden");
  } else {
    el.batchWarning.classList.add("hidden");
  }

  updateSendButtonState();
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function parseManualInput() {
  const raw = el.manualEmails.value;
  const tokens = raw.split(/[\s,;]+/).map((t) => t.trim()).filter(Boolean);
  const valid = [];
  let invalidCount = 0;

  for (const token of tokens) {
    if (EMAIL_REGEX.test(token)) {
      valid.push(token.toLowerCase());
    } else {
      invalidCount++;
    }
  }

  state.manualEmails = valid;
  el.manualStats.textContent =
    invalidCount > 0
      ? `${valid.length} valid manual email(s), ${invalidCount} invalid ignored`
      : `${valid.length} valid manual email(s)`;

  renderRecipients();
}

async function handleFileUpload(file) {
  if (!file) return;
  clearAlert();

  const lower = file.name.toLowerCase();
  if (!lower.endsWith(".csv") && !lower.endsWith(".xlsx") && !lower.endsWith(".xls")) {
    showAlert("Invalid file type. Please upload a .csv, .xlsx, or .xls file.");
    return;
  }

  const formData = new FormData();
  formData.append("file", file);

  el.fileSummary.classList.remove("hidden");
  el.fileSummary.textContent = `Parsing ${file.name}...`;

  try {
    const res = await fetch("/api/parse-recipients", {
      method: "POST",
      body: formData,
    });
    const data = await res.json();

    if (!res.ok) {
      throw new Error(data.detail || "Failed to parse recipient file.");
    }

    state.fileRecipients = data.recipients || [];
    el.fileSummary.textContent =
      `${file.name}: ${data.valid_count} valid email(s) extracted` +
      (data.invalid_count > 0 ? `, ${data.invalid_count} invalid skipped` : "") +
      (data.merge_fields?.length ? ` (merge fields: ${data.merge_fields.join(", ")})` : "") +
      ".";

    renderRecipients();
  } catch (err) {
    state.fileRecipients = [];
    el.fileSummary.classList.add("hidden");
    showAlert(err.message);
    renderRecipients();
  }
}

async function generateTemplate() {
  clearAlert();
  const subject = el.subjectInput.value.trim();
  const content = el.contentInput.value.trim();
  const designPreferences = el.designInput.value.trim();

  if (!subject) {
    showAlert("Please enter a subject line before generating a template.");
    el.subjectInput.focus();
    return;
  }
  if (content.length < 5) {
    showAlert("Please enter your email content before generating a template.");
    el.contentInput.focus();
    return;
  }

  el.generateBtn.disabled = true;
  el.regenerateBtn.disabled = true;
  el.generateSpinner.classList.remove("hidden");
  el.generateBtnText.textContent = "Generating with Cohere AI...";

  try {
    const res = await fetch("/api/generate-template", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        subject,
        content,
        design_preferences: designPreferences,
      }),
    });
    const data = await res.json();

    if (!res.ok) {
      throw new Error(data.detail || "Cohere AI could not generate the template.");
    }

    state.generatedHtml = data.html;
    el.previewEmpty.classList.add("hidden");
    el.previewIframe.classList.remove("hidden");
    el.previewIframe.srcdoc = data.html;
    showAlert("Template generated! Preview it on the right or tweak your style and click Regenerate.", "success");
  } catch (err) {
    showAlert(`${err.message} You can adjust your prompt and retry.`);
  } finally {
    el.generateBtn.disabled = false;
    el.generateSpinner.classList.add("hidden");
    el.generateBtnText.textContent = "Generate Template with Cohere AI";
    updateSendButtonState();
  }
}

async function executeSendEmails() {
  clearAlert();
  const recipients = getMergedRecipients();
  const subject = el.subjectInput.value.trim();

  el.sendBtn.disabled = true;
  el.sendSpinner.classList.remove("hidden");
  el.sendBtnText.textContent = `Sending to ${recipients.length} recipient(s)...`;
  el.sendSummary.classList.add("hidden");

  try {
    const res = await fetch("/api/send-emails", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        subject,
        html_template: state.generatedHtml,
        recipients,
      }),
    });
    const data = await res.json();

    if (!res.ok) {
      throw new Error(data.detail || "Failed to send emails.");
    }

    let html = `<strong>Delivery Summary</strong> (SMTP port ${data.smtp_port}): `;
    html += `<span style="color:#15803d;font-weight:700;">${data.sent_count} sent</span>, `;
    html += `<span style="color:${data.failed_count ? "#dc2626" : "#64748b"};font-weight:700;">${data.failed_count} failed</span>.`;

    if (data.failed?.length) {
      html += `<ul class="summary-errors">` +
        data.failed.map((f) => `<li>${escapeHtml(f.email)} — ${escapeHtml(f.error)}</li>`).join("") +
        `</ul>`;
    }

    el.sendSummary.innerHTML = html;
    el.sendSummary.classList.remove("hidden");

    if (data.failed_count === 0) {
      showAlert(`All ${data.sent_count} email(s) sent successfully!`, "success");
    } else {
      showAlert(`Sent ${data.sent_count} email(s), ${data.failed_count} failed. See summary below.`);
    }
  } catch (err) {
    showAlert(err.message);
  } finally {
    el.sendSpinner.classList.add("hidden");
    el.sendBtnText.textContent = "Send Emails";
    updateSendButtonState();
  }
}

async function checkServerHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    state.maxPerRequest = data.max_recipients_per_request || 50;
    el.maxBatchLabel.textContent = state.maxPerRequest;

    const coherePill = data.cohere_configured
      ? `<span class="pill pill-ok">Cohere Ready</span>`
      : `<span class="pill pill-warn">Missing COHERE_API_KEY</span>`;
    const smtpPill = data.smtp_configured
      ? `<span class="pill pill-ok">SMTP Ready</span>`
      : `<span class="pill pill-warn">Missing SMTP Env</span>`;

    el.serverStatus.innerHTML = coherePill + smtpPill;
  } catch {
    el.serverStatus.innerHTML = `<span class="pill pill-warn">API Unreachable</span>`;
  }
}

// Event Listeners
el.dropZone.addEventListener("click", () => el.fileInput.click());
el.dropZone.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") el.fileInput.click();
});
el.fileInput.addEventListener("change", (e) => handleFileUpload(e.target.files[0]));

["dragenter", "dragover"].forEach((evt) => {
  el.dropZone.addEventListener(evt, (e) => {
    e.preventDefault();
    el.dropZone.classList.add("drag-over");
  });
});
["dragleave", "drop"].forEach((evt) => {
  el.dropZone.addEventListener(evt, (e) => {
    e.preventDefault();
    el.dropZone.classList.remove("drag-over");
  });
});
el.dropZone.addEventListener("drop", (e) => {
  const file = e.dataTransfer?.files?.[0];
  if (file) handleFileUpload(file);
});

el.manualEmails.addEventListener("input", parseManualInput);
el.subjectInput.addEventListener("input", updateSendButtonState);

el.recipientList.addEventListener("click", (e) => {
  const btn = e.target.closest(".remove-item-btn");
  if (!btn) return;
  const emailToRemove = btn.dataset.email;
  state.fileRecipients = state.fileRecipients.filter((r) => r.email !== emailToRemove);
  state.manualEmails = state.manualEmails.filter((m) => m !== emailToRemove);
  el.manualEmails.value = state.manualEmails.join(", ");
  renderRecipients();
});

el.clearRecipientsBtn.addEventListener("click", () => {
  state.fileRecipients = [];
  state.manualEmails = [];
  el.manualEmails.value = "";
  el.fileInput.value = "";
  el.fileSummary.classList.add("hidden");
  el.manualStats.textContent = "0 valid manual emails";
  renderRecipients();
});

el.presetChips.forEach((chip) => {
  chip.addEventListener("click", () => {
    el.presetChips.forEach((c) => c.classList.remove("active"));
    chip.classList.add("active");
    el.designInput.value = chip.dataset.preset;
  });
});

el.generateBtn.addEventListener("click", generateTemplate);
el.regenerateBtn.addEventListener("click", generateTemplate);

el.toggleBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    el.toggleBtns.forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    el.previewIframe.classList.toggle("mobile", btn.dataset.mode === "mobile");
  });
});

el.sendBtn.addEventListener("click", () => {
  const count = getMergedRecipients().length;
  const subject = el.subjectInput.value.trim();
  el.modalBody.textContent = `You are about to send "${subject}" to ${count} unique recipient(s). Continue?`;
  el.confirmModal.classList.remove("hidden");
});

el.modalCancelBtn.addEventListener("click", () => el.confirmModal.classList.add("hidden"));
el.modalConfirmBtn.addEventListener("click", () => {
  el.confirmModal.classList.add("hidden");
  executeSendEmails();
});

checkServerHealth();