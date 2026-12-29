const EMAIL_REGEX = /^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/;
const EMAIL_HEADER_CANDIDATES = [
  "email",
  "e-mail",
  "email address",
  "mail",
  "recipient",
  "recipient email",
  "work email",
  "user email",
];
const NAME_HEADER_CANDIDATES = [
  "name",
  "full name",
  "fullname",
  "first name",
  "firstname",
  "recipient name",
  "contact name",
  "display name",
];
const MAX_PREVIEW_ROWS = 8;
const MAX_ATTACHMENT_FILES = 5;
const MAX_ATTACHMENT_BYTES = 3 * 1024 * 1024;
const MAX_DESIGN_IMAGES_PER_SECTION = 5;
const MAX_DESIGN_IMAGE_BYTES = 3 * 1024 * 1024;
const ATTACHMENT_TYPES = {
  ".pdf": "application/pdf",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".png": "image/png",
  ".gif": "image/gif",
  ".webp": "image/webp",
};

const state = {
  fileName: "",
  parsedColumns: [],      // string[]
  parsedRows: [],         // Array<Record<string, string>>
  selectedEmailCol: "",
  selectedNameCol: "",
  fileRecipients: [],     // [{ email, name, fields }]
  manualEmails: [],       // [{ email, name }]
  manualInvalidCount: 0,
  editingEmail: null,     // string | null
  generatedHtml: "",
  templates: [],          // [{ id, name, description, html }]
  selectedTemplateIndex: -1,
  includeRecipientName: false,
  maxPerRequest: 50,
  lastTriggerEl: null,
  authUser: null,         // { email, name, picture, app_password? } | null
  failedRecipients: [],   // [{ email, name, fields, error }]
  deliveredEmails: [],    // string[]
  isSending: false,
  attachments: [],
  designImages: { body: [], footer: [] },
  lastSectionPrompt: "",
  designPreset: "",
};

// DOM References
const el = {
  serverStatus: document.getElementById("server-status"),
  alertBanner: document.getElementById("alert-banner"),
  alertIcon: document.getElementById("alert-icon"),
  alertMessage: document.getElementById("alert-message"),
  alertDismissBtn: document.getElementById("alert-dismiss-btn"),
  dropZone: document.getElementById("drop-zone"),
  fileInput: document.getElementById("file-input"),
  fileSummary: document.getElementById("file-summary"),
  fileSummaryContent: document.getElementById("file-summary-content"),
  fileMappingPanel: document.getElementById("file-mapping-panel"),
  mappingRowCount: document.getElementById("mapping-row-count"),
  emailColumnSelect: document.getElementById("email-column-select"),
  nameColumnSelect: document.getElementById("name-column-select"),
  filePreviewTable: document.getElementById("file-preview-table"),
  bulkPasteToggle: document.getElementById("bulk-paste-toggle"),
  bulkPastePanel: document.getElementById("bulk-paste-panel"),
  manualEmailInput: document.getElementById("manual-email-input"),
  manualNameInput: document.getElementById("manual-name-input"),
  addManualBtn: document.getElementById("add-manual-btn"),
  manualEmails: document.getElementById("manual-emails"),
  importBulkBtn: document.getElementById("import-bulk-btn"),
  manualStats: document.getElementById("manual-stats"),
  totalUniqueBadge: document.getElementById("total-unique-badge"),
  recipientPreviewWrapper: document.getElementById("recipient-preview-wrapper"),
  mergedCount: document.getElementById("merged-count"),
  recipientList: document.getElementById("recipient-list"),
  clearRecipientsBtn: document.getElementById("clear-recipients-btn"),
  batchWarning: document.getElementById("batch-warning"),
  batchWarningContent: document.getElementById("batch-warning-content"),
  subjectInput: document.getElementById("subject-input"),
  contentInput: document.getElementById("content-input"),
  contentNameHint: document.getElementById("content-name-hint"),
  includeNameCheckbox: document.getElementById("include-name-checkbox"),
  designChatInput: document.getElementById("design-chat-input"),
  buildDesignPromptBtn: document.getElementById("build-design-prompt-btn"),
  bodyImageList: document.getElementById("body-image-list"),
  footerImageList: document.getElementById("footer-image-list"),
  bodyImageAboveCheckbox: document.getElementById("body-image-above-checkbox"),
  bodyImageAlignment: document.getElementById("body-image-alignment"),
  footerImageAlignment: document.getElementById("footer-image-alignment"),
  designSections: {
    body: {
      input: document.getElementById("body-design-input"),
      imageButton: document.getElementById("body-image-btn"),
      imageInput: document.getElementById("body-image-input"),
      imageList: document.getElementById("body-image-list"),
    },
    footer: {
      imageButton: document.getElementById("footer-image-btn"),
      imageInput: document.getElementById("footer-image-input"),
      imageList: document.getElementById("footer-image-list"),
    },
  },
  presetChips: document.querySelectorAll("#preset-chips .chip"),
  generateBtn: document.getElementById("generate-btn"),
  generateSpinner: document.getElementById("generate-spinner"),
  generateBtnText: document.getElementById("generate-btn-text"),
  regenerateBtn: document.getElementById("regenerate-btn"),
  templateSelectorWrapper: document.getElementById("template-selector-wrapper"),
  templateSelectorMeta: document.getElementById("template-selector-meta"),
  templateSelector: document.getElementById("template-selector"),
  deviceToggle: document.querySelector(".device-toggle"),
  toggleIndicator: document.querySelector(".toggle-indicator"),
  toggleBtns: document.querySelectorAll(".device-toggle .toggle-btn"),
  previewCard: document.querySelector(".preview-card"),
  previewFullscreenBtn: document.getElementById("preview-fullscreen-btn"),
  deviceFrame: document.getElementById("device-frame"),
  iframeStage: document.getElementById("iframe-stage"),
  previewAddressLabel: document.getElementById("preview-address-label"),
  viewportTag: document.getElementById("viewport-tag"),
  previewEmpty: document.getElementById("preview-empty"),
  previewIframe: document.getElementById("preview-iframe"),
  accountSenderStatus: document.getElementById("account-sender-status"),
  loggedInEmail: document.getElementById("logged-in-email"),
  logoutBtn: document.getElementById("logout-btn"),
  senderAccountBox: document.getElementById("sender-account-box"),
  manualSenderFields: document.getElementById("manual-sender-fields"),
  senderEmailInput: document.getElementById("sender-email-input"),
  senderNameInput: document.getElementById("sender-name-input"),
  senderPasswordInput: document.getElementById("sender-password-input"),
  attachmentAddBtn: document.getElementById("attachment-add-btn"),
  attachmentInput: document.getElementById("attachment-input"),
  attachmentList: document.getElementById("attachment-list"),
  sendProgressWrapper: document.getElementById("send-progress-wrapper"),
  sendProgressLabel: document.getElementById("send-progress-label"),
  sendProgressPct: document.getElementById("send-progress-pct"),
  sendProgressBar: document.getElementById("send-progress-bar"),
  sendBtn: document.getElementById("send-btn"),
  sendSpinner: document.getElementById("send-spinner"),
  sendBtnText: document.getElementById("send-btn-text"),
  retryFailedBtn: document.getElementById("retry-failed-btn"),
  sendSummary: document.getElementById("send-summary"),
  sendSummaryContent: document.getElementById("send-summary-content"),
  confirmModal: document.getElementById("confirm-modal"),
  modalBody: document.getElementById("modal-body"),
  modalCancelBtn: document.getElementById("modal-cancel-btn"),
  modalConfirmBtn: document.getElementById("modal-confirm-btn"),
  appSidebar: document.getElementById("app-sidebar"),
  sidebarToggleBtn: document.getElementById("sidebar-toggle-btn"),
  themeToggleBtn: document.getElementById("theme-toggle-btn"),
  themeToggleLabel: document.getElementById("theme-toggle-label"),
};

const ALERT_ICONS = {
  error: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><circle cx="8" cy="8" r="6.2"/><path d="M8 5v3.4M8 11.1v.1"/></svg>`,
  success: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3.2 8.4l3 3 6.6-6.8"/></svg>`,
};

const ROW_ICONS = {
  edit: `<svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M11.3 2.5l2.2 2.2L5.2 13l-2.8.6.6-2.8 8.3-8.3z"/></svg>`,
  save: `<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M3.2 8.4l3 3 6.6-6.8"/></svg>`,
  cancel: `<svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 4l8 8M12 4l-8 8"/></svg>`,
};

function setCollapsible(wrapper, open) {
  if (!wrapper) return;
  wrapper.classList.toggle("is-open", open);
  wrapper.setAttribute("aria-hidden", String(!open));
}

function showAlert(message, type = "error") {
  el.alertMessage.textContent = message;
  el.alertIcon.innerHTML = ALERT_ICONS[type] || ALERT_ICONS.error;
  el.alertBanner.classList.remove("alert-error", "alert-success");
  el.alertBanner.classList.add(`alert-${type}`, "is-open");
  el.alertBanner.setAttribute("aria-hidden", "false");
}

function clearAlert() {
  el.alertBanner.classList.remove("is-open");
  el.alertBanner.setAttribute("aria-hidden", "true");
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatFileSize(bytes) {
  return bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function renderAttachments() {
  el.attachmentList.innerHTML = state.attachments
    .map(
      ({ file }, index) =>
        `<li class="attachment-item">
          <span class="attachment-item-name">${escapeHtml(file.name)} · ${formatFileSize(file.size)}</span>
          <button type="button" class="attachment-remove-btn" data-attachment-index="${index}"
            aria-label="Remove ${escapeHtml(file.name)}">&times;</button>
        </li>`,
    )
    .join("");
}

function buildSectionPrompt() {
  const sections = Object.entries(el.designSections)
    .map(([sectionName, section]) => {
      const details = [];
      const instructions = section.input?.value.trim() || "";
      if (instructions) details.push(`- Content or instructions: ${instructions}`);

      return details.length
        ? `${sectionName[0].toUpperCase()}${sectionName.slice(1)}:\n${details.join("\n")}`
        : "";
    })
    .filter(Boolean)
    .join("\n\n");
  const preset = state.designPreset
    ? `Overall design preset:\n- ${state.designPreset}`
    : "";
  return [preset, sections].filter(Boolean).join("\n\n");
}

function composeDesignPrompt() {
  const sectionPrompt = buildSectionPrompt();
  const chatPrompt = el.designChatInput.value.trim();
  const freeformPrompt = state.lastSectionPrompt && chatPrompt.includes(state.lastSectionPrompt)
    ? chatPrompt.replace(state.lastSectionPrompt, "").trim()
    : chatPrompt;

  return [freeformPrompt, sectionPrompt].filter(Boolean).join("\n\n");
}

function syncDesignPromptToChat() {
  const sectionPrompt = buildSectionPrompt();
  const chatPrompt = el.designChatInput.value.trim();
  const freeformPrompt = state.lastSectionPrompt && chatPrompt.includes(state.lastSectionPrompt)
    ? chatPrompt.replace(state.lastSectionPrompt, "").trim()
    : chatPrompt;
  el.designChatInput.value = [freeformPrompt, sectionPrompt].filter(Boolean).join("\n\n");
  state.lastSectionPrompt = sectionPrompt;
}

function renderDesignImages(sectionName) {
  const section = el.designSections[sectionName];
  section.imageList.innerHTML = state.designImages[sectionName]
    .map(
      ({ file }, index) => `
        <li class="attachment-item">
          <span class="attachment-item-name">${escapeHtml(file.name)} · ${formatFileSize(file.size)}</span>
          <button type="button" class="attachment-remove-btn"
            data-design-image-section="${sectionName}" data-design-image-index="${index}"
            aria-label="Remove ${escapeHtml(file.name)}">&times;</button>
        </li>`,
    )
    .join("");
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.addEventListener("load", () => {
      if (typeof reader.result !== "string") {
        reject(new Error(`Could not read ${file.name}.`));
        return;
      }
      const base64 = reader.result.split(",")[1];
      if (!base64) {
        reject(new Error(`Could not encode ${file.name}.`));
        return;
      }
      resolve(base64);
    });
    reader.addEventListener("error", () => {
      reject(reader.error || new Error(`Could not read ${file.name}.`));
    });
    reader.readAsDataURL(file);
  });
}

function fileToDataUrl(file, contentType = file.type) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.addEventListener("load", () => {
      if (typeof reader.result !== "string" || !reader.result.startsWith("data:")) {
        reject(new Error(`Could not encode ${file.name}.`));
        return;
      }
      resolve(reader.result);
    });
    reader.addEventListener("error", () => {
      reject(reader.error || new Error(`Could not read ${file.name}.`));
    });
    reader.readAsDataURL(new Blob([file], { type: contentType }));
  });
}

function createDesignAssetBlock(document, asset, alignment) {
  const table = document.createElement("table");
  table.setAttribute("role", "presentation");
  table.setAttribute("width", "100%");
  table.setAttribute("cellpadding", "0");
  table.setAttribute("cellspacing", "0");
  table.setAttribute("border", "0");

  const row = table.insertRow();
  const cell = row.insertCell();
  cell.setAttribute("align", alignment);
  cell.style.cssText = "padding:12px 20px;text-align:" + alignment + ";";

  if (asset.contentType === "application/pdf") {
    const card = document.createElement("table");
    card.setAttribute("role", "presentation");
    card.setAttribute("cellpadding", "0");
    card.setAttribute("cellspacing", "0");
    card.setAttribute("border", "0");
    const cardCell = card.insertRow().insertCell();
    cardCell.textContent = `PDF attachment · ${asset.file.name}`;
    cardCell.style.cssText =
      "padding:12px 16px;border:1px solid #d1d5db;border-radius:8px;background:#f8fafc;" +
      "color:#334155;font:14px Arial,sans-serif;";
    cell.appendChild(card);
  } else {
    const image = document.createElement("img");
    image.src = asset.dataUrl;
    image.alt = asset.file.name;
    image.style.cssText = "display:inline-block;max-width:100%;height:auto;border:0;";
    cell.appendChild(image);
  }

  return table;
}

function createPreviewHtml(html) {
  const bodyImages = state.designImages.body;
  const footerImages = state.designImages.footer;
  if (!bodyImages.length && !footerImages.length) return html;

  const parsed = new DOMParser().parseFromString(html, "text/html");
  const body = parsed.body;
  if (el.bodyImageAboveCheckbox.checked && bodyImages.length) {
    let contentStart = body.firstElementChild;
    while (contentStart) {
      const style = contentStart.getAttribute("style") || "";
      const className = typeof contentStart.className === "string" ? contentStart.className : "";
      if (!/display\s*:\s*none|max-height\s*:\s*0/i.test(style) && !/preheader/i.test(className)) break;
      contentStart = contentStart.nextElementSibling;
    }

    bodyImages.forEach((asset) => {
      body.insertBefore(
        createDesignAssetBlock(parsed, asset, el.bodyImageAlignment.value),
        contentStart,
      );
    });
  }

  if (!el.bodyImageAboveCheckbox.checked) {
    bodyImages.forEach((asset) => {
      body.appendChild(createDesignAssetBlock(parsed, asset, el.bodyImageAlignment.value));
    });
  }
  footerImages.forEach((asset) => {
    body.appendChild(createDesignAssetBlock(parsed, asset, el.footerImageAlignment.value));
  });

  return `<!DOCTYPE html>${parsed.documentElement.outerHTML}`;
}

function updatePreviewAddress() {
  const subject = el.subjectInput.value.trim();
  el.previewAddressLabel.textContent = subject
    ? subject.slice(0, 38) + (subject.length > 38 ? "…" : "")
    : "campaign-preview.html";
}

function selectTemplate(index) {
  const chosen = state.templates[index];
  if (!chosen) return;

  state.selectedTemplateIndex = index;
  state.generatedHtml = createPreviewHtml(chosen.html);
  el.previewIframe.srcdoc = state.generatedHtml;
  el.previewEmpty.classList.add("is-hidden");
  el.previewIframe.classList.add("is-visible");

  el.templateSelector?.querySelectorAll(".template-option").forEach((btn, idx) => {
    const active = idx === index;
    btn.classList.toggle("is-selected", active);
    btn.setAttribute("aria-checked", String(active));
  });

  updateSendButtonState();
}

function refreshSelectedTemplatePreview() {
  if (state.selectedTemplateIndex >= 0) {
    selectTemplate(state.selectedTemplateIndex);
  }
}

function renderTemplateSelector() {
  if (!el.templateSelector) return;
  if (!state.templates.length) {
    el.templateSelector.innerHTML = "";
    setCollapsible(el.templateSelectorWrapper, false);
    return;
  }

  if (el.templateSelectorMeta) {
    el.templateSelectorMeta.textContent =
      `${state.templates.length} template${state.templates.length === 1 ? "" : "s"}`;
  }

  el.templateSelector.innerHTML = state.templates
    .map(
      (_, idx) => `
        <button
          type="button"
          class="template-option${idx === state.selectedTemplateIndex ? " is-selected" : ""}"
          role="radio"
          aria-checked="${idx === state.selectedTemplateIndex}"
          data-template-index="${idx}"
          title="Template ${idx + 1}"
        >
          <span class="template-option-name">Template ${idx + 1}</span>
        </button>`
    )
    .join("");

  setCollapsible(el.templateSelectorWrapper, true);
}

function positionToggleIndicator() {
  const activeBtn = el.deviceToggle?.querySelector(".toggle-btn.active");
  if (!activeBtn || !el.toggleIndicator) return;
  const x = activeBtn.offsetLeft - 3;
  el.toggleIndicator.style.width = `${activeBtn.offsetWidth}px`;
  el.toggleIndicator.style.transform = `translate3d(${x}px, 0, 0)`;
}

function openModal() {
  state.lastTriggerEl = document.activeElement;
  const count = getMergedRecipients().length;
  const subject = el.subjectInput.value.trim();
  const senderLabel = state.authUser?.email || el.senderEmailInput?.value.trim() || "your configured sender email";
  const attachmentLabel = state.attachments.length
    ? ` with ${state.attachments.length} attachment(s)`
    : "";
  el.modalBody.textContent =
    `You are about to send "${subject}" from ${senderLabel} to ${count} unique recipient(s)${attachmentLabel}. Continue?`;
  el.confirmModal.classList.add("is-open");
  el.confirmModal.setAttribute("aria-hidden", "false");
  requestAnimationFrame(() => el.modalConfirmBtn.focus({ preventScroll: true }));
}

function closeModal() {
  el.confirmModal.classList.remove("is-open");
  el.confirmModal.setAttribute("aria-hidden", "true");
  if (state.lastTriggerEl && typeof state.lastTriggerEl.focus === "function") {
    state.lastTriggerEl.focus({ preventScroll: true });
    state.lastTriggerEl = null;
  }
}

/* =========================================================
   Auth State & Sender Mode
   ========================================================= */
function redirectToLogin() {
  window.location.replace("./login.html");
}

async function loadAuthState() {
  try {
    const res = await fetch("/api/auth/me", { credentials: "include" });
    if (!res.ok) {
      redirectToLogin();
      return false;
    }
    const data = await res.json();
    if (data.authenticated && data.user?.email) {
      state.authUser = data.user;
      el.loggedInEmail.textContent = data.user.email;
      el.accountSenderStatus.classList.remove("hidden");
      el.senderAccountBox.classList.add("hidden");
      el.manualSenderFields.classList.add("hidden");

      // Auto-populate sender inputs so App Password never has to be re-typed
      if (el.senderEmailInput) el.senderEmailInput.value = data.user.email;
      if (el.senderNameInput && !el.senderNameInput.value) {
        el.senderNameInput.value = data.user.name || "";
      }
      if (el.senderPasswordInput && data.user.app_password) {
        el.senderPasswordInput.value = data.user.app_password;
      }

      document.body.classList.remove("auth-pending");
      return true;
    } else {
      redirectToLogin();
      return false;
    }
  } catch {
    redirectToLogin();
    return false;
  }
}

/* =========================================================
   Smart Column Auto-Detection & Dynamic File Mapping
   ========================================================= */
function detectColumn(columns, candidates, exclude = "") {
  for (const col of columns) {
    if (col === exclude) continue;
    if (candidates.includes(col.trim().toLowerCase())) return col;
  }
  for (const col of columns) {
    if (col === exclude) continue;
    const lower = col.trim().toLowerCase();
    if (candidates.some((c) => lower.includes(c))) return col;
  }
  return "";
}

function detectEmailColumnBySample(columns, rows) {
  let bestCol = "";
  let bestHits = 0;
  const sample = rows.slice(0, 20);
  for (const col of columns) {
    let hits = 0;
    for (const row of sample) {
      if (EMAIL_REGEX.test(String(row?.[col] || "").trim())) hits++;
    }
    if (hits > bestHits) {
      bestHits = hits;
      bestCol = col;
    }
  }
  return bestHits > 0 ? bestCol : "";
}

function populateMappingDropdowns() {
  const emailOptions = [`<option value="">Select email column...</option>`]
    .concat(
      state.parsedColumns.map(
        (col) => `<option value="${escapeHtml(col)}">${escapeHtml(col)}</option>`
      )
    )
    .join("");
  el.emailColumnSelect.innerHTML = emailOptions;
  el.emailColumnSelect.value = state.selectedEmailCol;

  const nameOptions = [`<option value="">None (leave blank)</option>`]
    .concat(
      state.parsedColumns.map(
        (col) => `<option value="${escapeHtml(col)}">${escapeHtml(col)}</option>`
      )
    )
    .join("");
  el.nameColumnSelect.innerHTML = nameOptions;
  el.nameColumnSelect.value = state.selectedNameCol;
}

function renderFilePreviewTable() {
  if (!state.parsedColumns.length) {
    el.filePreviewTable.innerHTML = "";
    return;
  }

  const totalRows = state.parsedRows.length;
  const sampleRows = state.parsedRows.slice(0, MAX_PREVIEW_ROWS);
  el.mappingRowCount.textContent =
    totalRows > MAX_PREVIEW_ROWS
      ? `Showing ${MAX_PREVIEW_ROWS} of ${totalRows} rows`
      : `${totalRows} row${totalRows === 1 ? "" : "s"}`;

  const headCells = [`<th class="row-num-col">#</th>`]
    .concat(
      state.parsedColumns.map((col) => {
        const isEmail = col === state.selectedEmailCol;
        const isName = col === state.selectedNameCol && col !== state.selectedEmailCol;
        const cls = isEmail ? "col-email" : isName ? "col-name" : "";
        const badge = isEmail
          ? `<span class="th-badge th-badge-email">Email</span>`
          : isName
          ? `<span class="th-badge th-badge-name">Name</span>`
          : "";
        return `<th class="${cls}"><span class="th-inner">${escapeHtml(col)}${badge}</span></th>`;
      })
    )
    .join("");

  const bodyRows = sampleRows.length
    ? sampleRows
        .map((row, idx) => {
          const cells = [`<td class="row-num-col">${idx + 1}</td>`]
            .concat(
              state.parsedColumns.map((col) => {
                const rawVal = String(row?.[col] ?? "").trim();
                const isEmail = col === state.selectedEmailCol;
                const isName = col === state.selectedNameCol && col !== state.selectedEmailCol;
                const invalidEmail = isEmail && rawVal && !EMAIL_REGEX.test(rawVal);
                const cls = [
                  isEmail ? "col-email" : "",
                  isName ? "col-name" : "",
                  invalidEmail ? "cell-invalid" : "",
                ]
                  .filter(Boolean)
                  .join(" ");
                return `<td class="${cls}" title="${escapeHtml(rawVal)}">${rawVal ? escapeHtml(rawVal) : `<span style="opacity:0.35">—</span>`}</td>`;
              })
            )
            .join("");
          return `<tr>${cells}</tr>`;
        })
        .join("")
    : `<tr><td colspan="${state.parsedColumns.length + 1}" style="text-align:center;color:#64748b;padding:14px;">No data rows found in file.</td></tr>`;

  el.filePreviewTable.innerHTML = `<thead><tr>${headCells}</tr></thead><tbody>${bodyRows}</tbody>`;
}

function extractRecipientsFromMapping() {
  const emailCol = state.selectedEmailCol;
  const nameCol = state.selectedNameCol && state.selectedNameCol !== emailCol
    ? state.selectedNameCol
    : "";

  if (!emailCol) {
    state.fileRecipients = [];
    el.fileSummary.classList.add("is-warn");
    el.fileSummaryContent.textContent =
      `${state.fileName}: Please select an Email Column below to extract recipients.`;
    setCollapsible(el.fileSummary, true);
    renderFilePreviewTable();
    renderRecipients();
    return;
  }

  const mergeFields = state.parsedColumns.filter((c) => c !== emailCol && c !== nameCol);
  const seen = new Set();
  const extracted = [];
  let invalidCount = 0;

  for (const row of state.parsedRows) {
    const email = String(row?.[emailCol] ?? "").trim().toLowerCase();
    const name = nameCol ? String(row?.[nameCol] ?? "").trim() : "";

    if (!email || !EMAIL_REGEX.test(email)) {
      invalidCount++;
      continue;
    }
    if (seen.has(email)) continue;
    seen.add(email);

    const fields = {};
    for (const key of mergeFields) {
      const val = String(row?.[key] ?? "").trim();
      if (val) fields[key] = val;
    }

    extracted.push({ email, name, fields });
  }

  state.fileRecipients = extracted;
  el.fileSummary.classList.toggle("is-warn", extracted.length === 0);
  el.fileSummaryContent.textContent =
    `${state.fileName}: ${extracted.length} valid email(s) extracted` +
    (invalidCount > 0 ? `, ${invalidCount} invalid skipped` : "") +
    (nameCol ? ` (name: ${nameCol})` : " (name: none)") +
    (mergeFields.length ? ` • merge fields: ${mergeFields.join(", ")}` : "") +
    ".";
  setCollapsible(el.fileSummary, true);

  renderFilePreviewTable();
  renderRecipients();
}

/* =========================================================
   Merged Recipients, Deduplication & Inline Editing
   ========================================================= */
function getMergedRecipients(includeSources = false) {
  const byEmail = new Map();

  for (const r of state.fileRecipients) {
    const email = (r.email || "").trim().toLowerCase();
    const name = (r.name || "").trim();
    if (!EMAIL_REGEX.test(email)) continue;

    if (!byEmail.has(email)) {
      byEmail.set(email, {
        email,
        name,
        fields: r.fields || {},
        sources: new Set(["file"]),
      });
    } else {
      const existing = byEmail.get(email);
      if (!existing.name && name) existing.name = name;
      existing.fields = { ...existing.fields, ...(r.fields || {}) };
    }
  }

  for (const m of state.manualEmails) {
    const email = (m.email || "").trim().toLowerCase();
    const name = (m.name || "").trim();
    if (!EMAIL_REGEX.test(email)) continue;

    if (!byEmail.has(email)) {
      byEmail.set(email, {
        email,
        name,
        fields: {},
        sources: new Set(["manual"]),
      });
    } else {
      const existing = byEmail.get(email);
      if (!existing.name && name) existing.name = name;
      existing.sources.add("manual");
    }
  }

  const result = [];
  for (const item of byEmail.values()) {
    if (includeSources) {
      result.push({
        email: item.email,
        name: item.name,
        fields: item.fields,
        source: item.sources.has("file") ? "file" : "manual",
      });
    } else {
      result.push({
        email: item.email,
        name: item.name,
        fields: item.fields,
      });
    }
  }
  return result;
}

function updateManualStats() {
  const validCount = state.manualEmails.length;
  el.manualStats.textContent =
    state.manualInvalidCount > 0
      ? `${validCount} valid manual email(s), ${state.manualInvalidCount} invalid ignored`
      : `${validCount} valid manual email(s)`;
}

function updateSendButtonState() {
  const merged = getMergedRecipients();
  const hasSubject = el.subjectInput.value.trim().length > 0;
  const hasTemplate = state.generatedHtml.trim().length > 0;
  el.sendBtn.disabled = state.isSending || !(merged.length > 0 && hasSubject && hasTemplate);
  el.regenerateBtn.disabled = state.isSending || !hasTemplate;
}

function renderRecipients() {
  const merged = getMergedRecipients(true);
  const nextText = `${merged.length} unique`;
  el.totalUniqueBadge.textContent = nextText;

  el.mergedCount.textContent = merged.length;

  if (merged.length === 0) {
    state.editingEmail = null;
    setCollapsible(el.recipientPreviewWrapper, false);
  } else {
    el.recipientList.innerHTML = merged
      .map((r) => {
        if (state.editingEmail === r.email) {
          return `
            <li class="is-editing" data-original-email="${escapeHtml(r.email)}">
              <div class="inline-edit-fields">
                <input type="text" class="inline-edit-name" value="${escapeHtml(r.name)}" placeholder="Name (optional)" aria-label="Edit name" />
                <input type="email" class="inline-edit-email" value="${escapeHtml(r.email)}" placeholder="name@example.com" aria-label="Edit email" />
              </div>
              <div class="recipient-actions">
                <button type="button" class="save-item-btn" data-email="${escapeHtml(r.email)}" title="Save" aria-label="Save changes">${ROW_ICONS.save}</button>
                <button type="button" class="cancel-edit-btn" title="Cancel" aria-label="Cancel editing">${ROW_ICONS.cancel}</button>
              </div>
            </li>`;
        }

        const display = r.name
          ? `<strong>${escapeHtml(r.name)}</strong> &lt;${escapeHtml(r.email)}&gt;`
          : escapeHtml(r.email);
        const sourceClass = r.source === "file" ? "source-file" : "source-manual";
        const sourceLabel = r.source === "file" ? "File" : "Manual";

        return `
          <li>
            <span class="recipient-info" title="${escapeHtml(r.name ? `${r.name} <${r.email}>` : r.email)}">${display}</span>
            <div class="recipient-actions">
              <span class="source-pill ${sourceClass}">${sourceLabel}</span>
              <button type="button" class="edit-item-btn" data-email="${escapeHtml(r.email)}" title="Edit" aria-label="Edit ${escapeHtml(r.email)}">${ROW_ICONS.edit}</button>
              <button type="button" class="remove-item-btn" data-email="${escapeHtml(r.email)}" title="Remove" aria-label="Remove ${escapeHtml(r.email)}">&times;</button>
            </div>
          </li>`;
      })
      .join("");
    setCollapsible(el.recipientPreviewWrapper, true);
  }

  const chunkSize = state.maxPerRequest || 50;
  if (merged.length > chunkSize) {
    const batchCount = Math.ceil(merged.length / chunkSize);
    el.batchWarningContent.textContent =
      `You have ${merged.length} recipients. They will be sent automatically in ${batchCount} sequential batches of up to ${chunkSize}.`;
    setCollapsible(el.batchWarning, true);
  } else {
    setCollapsible(el.batchWarning, false);
  }

  updateManualStats();
  updateSendButtonState();
}

/* =========================================================
   Manual Email + Name Entry & Bulk Paste Helpers
   ========================================================= */
function upsertManualRecipient(email, name) {
  const cleanEmail = (email || "").trim().toLowerCase();
  const cleanName = (name || "").trim();
  if (!EMAIL_REGEX.test(cleanEmail)) return false;

  const existing = state.manualEmails.find((m) => m.email === cleanEmail);
  if (existing) {
    if (cleanName) existing.name = cleanName;
  } else {
    state.manualEmails.push({ email: cleanEmail, name: cleanName });
  }
  return true;
}

function parseBulkTextEntries(rawText) {
  const added = [];
  let invalid = 0;

  const anglePattern = /([^,;\n<>]+?)\s*<\s*([^>\s]+)\s*>/g;
  const remainder = rawText.replace(anglePattern, (_, rawName, rawEmail) => {
    const email = rawEmail.trim().toLowerCase();
    const name = rawName.trim().replace(/^["']|["']$/g, "");
    if (EMAIL_REGEX.test(email)) {
      added.push({ email, name });
    } else {
      invalid++;
    }
    return " ";
  });

  const tokens = remainder
    .split(/[\s,;]+/)
    .map((t) => t.trim())
    .filter(Boolean);

  for (const token of tokens) {
    const email = token.toLowerCase();
    if (EMAIL_REGEX.test(email)) {
      added.push({ email, name: "" });
    } else {
      invalid++;
    }
  }

  return { added, invalid };
}

function addManualFromPairInputs() {
  clearAlert();
  const rawEmail = el.manualEmailInput.value.trim();
  const rawName = el.manualNameInput.value.trim();

  if (!rawEmail) {
    showAlert("Please enter an email address before adding a recipient.");
    el.manualEmailInput.focus();
    return;
  }

  if (/[\s,;<]/.test(rawEmail)) {
    const { added, invalid } = parseBulkTextEntries(rawEmail);
    state.manualInvalidCount += invalid;

    if (added.length === 0) {
      updateManualStats();
      showAlert("No valid email addresses found in what you entered.");
      el.manualEmailInput.focus();
      return;
    }

    for (const item of added) {
      const nameToUse = added.length === 1 && !item.name ? rawName : item.name;
      upsertManualRecipient(item.email, nameToUse);
    }

    el.manualEmailInput.value = "";
    el.manualNameInput.value = "";
    renderRecipients();
    el.manualEmailInput.focus();
    return;
  }

  if (!EMAIL_REGEX.test(rawEmail)) {
    state.manualInvalidCount++;
    updateManualStats();
    showAlert(`"${rawEmail}" is not a valid email address.`);
    el.manualEmailInput.focus();
    return;
  }

  upsertManualRecipient(rawEmail, rawName);
  el.manualEmailInput.value = "";
  el.manualNameInput.value = "";
  renderRecipients();
  el.manualEmailInput.focus();
}

function importBulkManualEmails() {
  clearAlert();
  const raw = el.manualEmails.value;
  if (!raw.trim()) {
    showAlert("Paste one or more email addresses to import.");
    el.manualEmails.focus();
    return;
  }

  const { added, invalid } = parseBulkTextEntries(raw);
  state.manualInvalidCount += invalid;

  if (added.length === 0) {
    updateManualStats();
    showAlert("No valid email addresses were found in the pasted text.");
    return;
  }

  for (const item of added) {
    upsertManualRecipient(item.email, item.name);
  }

  el.manualEmails.value = "";
  renderRecipients();
}

function saveInlineEdit(li) {
  const originalEmail = li.dataset.originalEmail;
  const nameInput = li.querySelector(".inline-edit-name");
  const emailInput = li.querySelector(".inline-edit-email");
  const newName = nameInput.value.trim();
  const newEmail = emailInput.value.trim().toLowerCase();

  if (!EMAIL_REGEX.test(newEmail)) {
    showAlert(`"${emailInput.value.trim()}" is not a valid email address.`);
    emailInput.focus();
    return;
  }

  clearAlert();

  let updated = false;
  for (const r of state.fileRecipients) {
    if ((r.email || "").toLowerCase() === originalEmail) {
      r.email = newEmail;
      r.name = newName;
      updated = true;
    }
  }
  for (const m of state.manualEmails) {
    if ((m.email || "").toLowerCase() === originalEmail) {
      m.email = newEmail;
      m.name = newName;
      updated = true;
    }
  }
  if (!updated) {
    upsertManualRecipient(newEmail, newName);
  }

  state.editingEmail = null;
  renderRecipients();
}

/* =========================================================
   Chunking & Progress Helpers
   ========================================================= */
function chunkArray(items, chunkSize) {
  const chunks = [];
  for (let i = 0; i < items.length; i += chunkSize) {
    chunks.push(items.slice(i, i + chunkSize));
  }
  return chunks;
}

function updateProgressUI(processed, total) {
  const pct = total > 0 ? Math.min(100, Math.round((processed / total) * 100)) : 0;
  el.sendProgressLabel.textContent = `Sending ${processed} / ${total}…`;
  el.sendProgressPct.textContent = `${pct}%`;
  el.sendProgressBar.style.width = `${pct}%`;
  setCollapsible(el.sendProgressWrapper, true);
}

function renderDeliverySummary(sentCount, failedList) {
  const failedClass = failedList.length ? "summary-failed" : "summary-zero";
  let html = `<strong>Delivery Summary</strong>: `;
  html += `<span class="summary-sent">${sentCount} sent</span>, `;
  html += `<span class="${failedClass}">${failedList.length} failed</span>.`;

  if (failedList.length) {
    html += `<ul class="summary-errors">` +
      failedList.map((f) => `<li>${escapeHtml(f.email)} — ${escapeHtml(f.error)}</li>`).join("") +
      `</ul>`;
  }
  el.sendSummaryContent.innerHTML = html;
  setCollapsible(el.sendSummary, true);
  el.retryFailedBtn.classList.toggle("hidden", failedList.length === 0);
}

/* =========================================================
   Backend API Actions
   ========================================================= */
async function handleFileUpload(file) {
  if (!file) return;
  clearAlert();

  const lower = file.name.toLowerCase();
  if (!lower.endsWith(".csv") && !lower.endsWith(".xlsx") && !lower.endsWith(".xls")) {
    showAlert("Invalid file type. Please upload a .csv, .xlsx, or .xls file.");
    return;
  }

  if (file.size > 5 * 1024 * 1024) {
    showAlert("File too large. Maximum size is 5 MB.");
    return;
  }

  const formData = new FormData();
  formData.append("file", file);

  el.fileSummary.classList.remove("is-warn");
  el.fileSummaryContent.textContent = `Parsing ${file.name}...`;
  setCollapsible(el.fileSummary, true);
  setCollapsible(el.fileMappingPanel, false);

  try {
    const res = await fetch("/api/parse-recipients", {
      method: "POST",
      body: formData,
    });
    const data = await res.json();

    if (!res.ok) {
      throw new Error(data.detail || "Failed to parse recipient file.");
    }

    state.fileName = file.name;
    state.parsedColumns = Array.isArray(data.columns) ? data.columns : [];
    state.parsedRows = Array.isArray(data.rows) ? data.rows : [];

    if (!state.parsedColumns.length && Array.isArray(data.recipients)) {
      state.fileRecipients = data.recipients;
      el.fileSummaryContent.textContent =
        `${file.name}: ${data.valid_count} valid email(s) extracted` +
        (data.invalid_count > 0 ? `, ${data.invalid_count} invalid skipped` : "") +
        (data.merge_fields?.length ? ` (merge fields: ${data.merge_fields.join(", ")})` : "") +
        ".";
      renderRecipients();
      return;
    }

    let emailCol = data.detected_email_column || "";
    if (!emailCol || !state.parsedColumns.includes(emailCol)) {
      emailCol = detectColumn(state.parsedColumns, EMAIL_HEADER_CANDIDATES)
        || detectEmailColumnBySample(state.parsedColumns, state.parsedRows);
    }

    let nameCol = data.detected_name_column || "";
    if (!nameCol || !state.parsedColumns.includes(nameCol) || nameCol === emailCol) {
      nameCol = detectColumn(state.parsedColumns, NAME_HEADER_CANDIDATES, emailCol);
    }

    state.selectedEmailCol = emailCol;
    state.selectedNameCol = nameCol;

    populateMappingDropdowns();
    setCollapsible(el.fileMappingPanel, true);
    extractRecipientsFromMapping();
  } catch (err) {
    state.fileName = "";
    state.parsedColumns = [];
    state.parsedRows = [];
    state.selectedEmailCol = "";
    state.selectedNameCol = "";
    state.fileRecipients = [];
    setCollapsible(el.fileSummary, false);
    setCollapsible(el.fileMappingPanel, false);
    showAlert(err.message);
    renderRecipients();
  }
}

async function generateTemplate() {
  clearAlert();
  const subject = el.subjectInput.value.trim() || "Email design";
  const emailContent = el.contentInput.value.trim();
  const bodyContent = el.designSections.body.input.value.trim();
  const chatboxPrompt = el.designChatInput.value.trim();
  const designPrompt = composeDesignPrompt();
  const content = emailContent.length >= 5
    ? emailContent
    : bodyContent.length >= 5
      ? bodyContent
      : chatboxPrompt.length >= 5
        ? chatboxPrompt
        : designPrompt.length >= 5
          ? designPrompt
          : "Create an email using the design brief.";
  const designPreferences = designPrompt;
  const includeRecipientName = Boolean(el.includeNameCheckbox?.checked);

  if (
    emailContent.length < 5 &&
    bodyContent.length < 5 &&
    chatboxPrompt.length < 5 &&
    designPrompt.length < 5
  ) {
    showAlert("Add email content, a Body section, a design preset, or a prompt in the design chatbox.");
    el.designChatInput.focus();
    return;
  }

  el.designChatInput.value = designPrompt;
  state.lastSectionPrompt = buildSectionPrompt();
  el.generateBtn.disabled = true;
  el.generateBtn.classList.add("is-loading");
  el.regenerateBtn.disabled = true;
  el.generateSpinner.classList.remove("hidden");
  el.generateBtnText.textContent = "Generating 5 Templates with Cohere AI...";

  try {
    const res = await fetch("/api/generate-templates", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        subject,
        content,
        design_preferences: designPreferences,
        include_recipient_name: includeRecipientName,
        count: 5,
      }),
    });
    const data = await res.json();

    if (!res.ok) {
      throw new Error(data.detail || "Cohere AI could not generate the templates.");
    }

    const list = Array.isArray(data.templates) ? data.templates : [];
    const uniqueDesigns = new Set(list.map((template) => template.id));
    if (list.length !== 5 || uniqueDesigns.size !== 5) {
      throw new Error("The generator must return five distinct templates. Please try again.");
    }

    state.templates = list;
    state.selectedTemplateIndex = 0;
    renderTemplateSelector();
    selectTemplate(0);

    showAlert(
      `Generated ${list.length} template${list.length === 1 ? "" : "s"}. Select one in Live Preview before sending.`,
      "success"
    );
  } catch (err) {
    showAlert(`${err.message} You can adjust your prompt and retry.`);
  } finally {
    el.generateBtn.disabled = false;
    el.generateBtn.classList.remove("is-loading");
    el.generateSpinner.classList.add("hidden");
    el.generateBtnText.textContent = "Generate 5 Templates with Cohere AI";
    updateSendButtonState();
  }
}

async function executeSendEmails(overrideRecipients = null) {
  clearAlert();
  const isRetry = Array.isArray(overrideRecipients);
  const targets = isRetry ? overrideRecipients : getMergedRecipients(false);
  const subject = el.subjectInput.value.trim();

  if (!targets.length) {
    showAlert("No recipients to send.");
    return;
  }

  const bodyPdfAttachments = state.designImages.body.filter(
    (asset) => asset.contentType === "application/pdf",
  );
  const emailAttachments = [...state.attachments, ...bodyPdfAttachments];
  const attachmentBytes = emailAttachments.reduce((sum, item) => sum + item.file.size, 0);
  if (emailAttachments.length > MAX_ATTACHMENT_FILES || attachmentBytes > MAX_ATTACHMENT_BYTES) {
    showAlert(
      `Email attachments, including Body PDFs, must stay within ${MAX_ATTACHMENT_FILES} files and 3 MB total.`,
    );
    return;
  }

  let attachments;
  try {
    attachments = await Promise.all(
      emailAttachments.map(async ({ file, contentType }) => ({
        filename: file.name,
        content_type: contentType,
        data: await fileToBase64(file),
      })),
    );
  } catch (err) {
    showAlert(`Could not prepare attachments: ${err.message}`);
    return;
  }

  const chunks = chunkArray(targets, state.maxPerRequest || 50);
  if (!isRetry) {
    state.deliveredEmails = [];
    state.failedRecipients = [];
  } else {
    state.failedRecipients = [];
  }

  state.isSending = true;
  el.sendBtn.disabled = true;
  el.retryFailedBtn.disabled = true;
  el.sendBtn.classList.add("is-loading");
  el.sendSpinner.classList.remove("hidden");

  let processed = 0;
  const total = targets.length;
  updateProgressUI(0, total);
  renderDeliverySummary(state.deliveredEmails.length, state.failedRecipients);

  try {
    for (let i = 0; i < chunks.length; i++) {
      const chunk = chunks[i];
      el.sendBtnText.textContent = `Batch ${i + 1}/${chunks.length}…`;

      try {
        const res = await fetch("/api/send-emails", {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            subject,
            html_template: state.generatedHtml,
            recipients: chunk,
            sender_mail: el.senderEmailInput?.value.trim() || state.authUser?.email || "",
            sender_name: el.senderNameInput?.value.trim() || state.authUser?.name || "",
            sender_password: el.senderPasswordInput?.value || state.authUser?.app_password || "",
            include_recipient_name: Boolean(el.includeNameCheckbox?.checked),
            attachments,
          }),
        });
        const data = await res.json();

        if (!res.ok) {
          throw new Error(data.detail || `Batch ${i + 1} failed.`);
        }

        if (Array.isArray(data.sent)) {
          state.deliveredEmails.push(...data.sent);
        }

        if (Array.isArray(data.failed) && data.failed.length) {
          const chunkByEmail = new Map(chunk.map((r) => [r.email.toLowerCase(), r]));
          for (const f of data.failed) {
            const orig = chunkByEmail.get(f.email.toLowerCase()) || { email: f.email, name: "", fields: {} };
            state.failedRecipients.push({ ...orig, error: f.error });
          }
        }
      } catch (chunkErr) {
        // Preserve already-delivered chunks; mark only this chunk as failed
        for (const r of chunk) {
          state.failedRecipients.push({ ...r, error: chunkErr.message });
        }
      }

      processed += chunk.length;
      updateProgressUI(processed, total);
      renderDeliverySummary(state.deliveredEmails.length, state.failedRecipients);
    }

    if (state.failedRecipients.length === 0) {
      showAlert(`All ${state.deliveredEmails.length} email(s) sent successfully!`, "success");
    } else {
      showAlert(
        `${state.deliveredEmails.length} sent, ${state.failedRecipients.length} failed. Click "Retry Failed" to resend only the failed recipients.`
      );
    }
  } finally {
    state.isSending = false;
    el.sendBtn.classList.remove("is-loading");
    el.sendSpinner.classList.add("hidden");
    el.sendBtnText.textContent = "Send Emails";
    el.retryFailedBtn.disabled = false;
    updateSendButtonState();
  }
}

// Optional helper if switching to Async Queue Mode (POST /api/campaigns + polling):
async function pollCampaignStatus(jobId) {
  const interval = setInterval(async () => {
    try {
      const res = await fetch(`/api/campaigns/${jobId}`, { credentials: "include" });
      if (!res.ok) return;
      const data = await res.json();
      const processed = (data.sent_count || 0) + (data.failed_count || 0);
      updateProgressUI(processed, data.total_recipients || processed);
      renderDeliverySummary(
        data.sent_count || 0,
        (data.failed || []).map((f) => ({
          email: f.email,
          name: f.name || "",
          fields: {},
          error: f.error_message || "Failed",
        }))
      );
      if (["completed", "completed_with_errors", "failed"].includes(data.status)) {
        clearInterval(interval);
      }
    } catch {
      clearInterval(interval);
    }
  }, 2000);
}

async function checkServerHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    state.maxPerRequest = data.max_recipients_per_request || 50;

    const warnings = [];
    if (!data.cohere_configured) {
      warnings.push(`<span class="pill pill-warn">Missing COHERE_API_KEY</span>`);
    }
    if (!data.smtp_configured && !data.google_oauth_configured) {
      warnings.push(`<span class="pill pill-warn">No Default Sender Configured</span>`);
    }
    el.serverStatus.innerHTML = warnings.join("");
  } catch {
    el.serverStatus.innerHTML = `<span class="pill pill-warn">API Unreachable</span>`;
  }
}

// Event Listeners
el.alertDismissBtn.addEventListener("click", clearAlert);

el.sidebarToggleBtn.addEventListener("click", () => {
  const isCollapsed = !el.appSidebar.classList.contains("is-collapsed");
  el.appSidebar.classList.toggle("is-collapsed", isCollapsed);
  document.body.classList.toggle("sidebar-collapsed", isCollapsed);
  el.sidebarToggleBtn.setAttribute("aria-expanded", String(!isCollapsed));
  el.sidebarToggleBtn.setAttribute("aria-label", isCollapsed ? "Expand sidebar" : "Collapse sidebar");
});

el.themeToggleBtn.addEventListener("click", () => {
  const isLight = document.documentElement.dataset.theme !== "light";
  document.documentElement.dataset.theme = isLight ? "light" : "dark";
  el.themeToggleBtn.setAttribute("aria-pressed", String(isLight));
  el.themeToggleBtn.setAttribute("aria-label", `Switch to ${isLight ? "dark" : "light"} mode`);
  el.themeToggleLabel.textContent = isLight ? "Dark Mode" : "Light Mode";
});

el.logoutBtn?.addEventListener("click", async () => {
  try {
    await fetch("/api/auth/logout", { method: "POST", credentials: "include" });
  } finally {
    state.authUser = null;
    redirectToLogin();
  }
});

el.retryFailedBtn?.addEventListener("click", () => {
  if (state.failedRecipients.length > 0) {
    executeSendEmails([...state.failedRecipients]);
  }
});

el.dropZone.addEventListener("click", () => el.fileInput.click());
el.dropZone.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    el.fileInput.click();
  }
});
el.fileInput.addEventListener("change", (e) => handleFileUpload(e.target.files[0]));

el.attachmentAddBtn.addEventListener("click", () => el.attachmentInput.click());

el.attachmentInput.addEventListener("change", (e) => {
  const selectedFiles = Array.from(e.target.files || []);
  e.target.value = "";
  if (!selectedFiles.length) return;

  const additions = [];
  const errors = [];
  let totalBytes = state.attachments.reduce((sum, item) => sum + item.file.size, 0);
  let fileCount = state.attachments.length;

  for (const file of selectedFiles) {
    const extension = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
    const contentType = ATTACHMENT_TYPES[extension];
    if (!contentType || (file.type && file.type !== contentType)) {
      errors.push(`${file.name}: unsupported file type.`);
      continue;
    }
    if (fileCount >= MAX_ATTACHMENT_FILES) {
      errors.push(`${file.name}: the limit is ${MAX_ATTACHMENT_FILES} files.`);
      continue;
    }
    if (file.size === 0) {
      errors.push(`${file.name}: the file is empty.`);
      continue;
    }
    if (totalBytes + file.size > MAX_ATTACHMENT_BYTES) {
      errors.push(`${file.name}: attachments cannot exceed 3 MB total.`);
      continue;
    }

    additions.push({ file, contentType });
    totalBytes += file.size;
    fileCount += 1;
  }

  state.attachments.push(...additions);
  renderAttachments();
  if (errors.length) showAlert(errors.join(" "));
  else clearAlert();
});

el.attachmentList.addEventListener("click", (e) => {
  const removeButton = e.target.closest("[data-attachment-index]");
  if (!removeButton) return;
  state.attachments.splice(Number(removeButton.dataset.attachmentIndex), 1);
  renderAttachments();
});

Object.entries(el.designSections).forEach(([sectionName, section]) => {
  if (!section.imageInput) return;
  section.imageButton.addEventListener("click", () => section.imageInput.click());
  section.imageInput.addEventListener("change", async (e) => {
    const selectedFiles = Array.from(e.target.files || []);
    e.target.value = "";
    if (!selectedFiles.length) return;

    const existingImages = state.designImages[sectionName];
    const additions = [];
    const errors = [];
    let totalBytes = existingImages.reduce((sum, item) => sum + item.file.size, 0);

    for (const file of selectedFiles) {
      const extension = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
      const contentType = ATTACHMENT_TYPES[extension];
      if (
        !contentType ||
        (sectionName === "footer" && contentType === "application/pdf") ||
        (file.type && file.type !== contentType)
      ) {
        errors.push(`${file.name}: unsupported file type for the ${sectionName} section.`);
        continue;
      }
      if (existingImages.length + additions.length >= MAX_DESIGN_IMAGES_PER_SECTION) {
        errors.push(`${file.name}: the limit is ${MAX_DESIGN_IMAGES_PER_SECTION} images per section.`);
        continue;
      }
      if (file.size === 0) {
        errors.push(`${file.name}: the file is empty.`);
        continue;
      }
      if (totalBytes + file.size > MAX_DESIGN_IMAGE_BYTES) {
        errors.push(`${file.name}: images cannot exceed 3 MB per section.`);
        continue;
      }

      additions.push({ file, contentType });
      totalBytes += file.size;
    }

    try {
      const readyImages = await Promise.all(
        additions.map(async (asset) => ({
          ...asset,
          dataUrl: asset.contentType.startsWith("image/")
            ? await fileToDataUrl(asset.file, asset.contentType)
            : "",
        })),
      );
      existingImages.push(...readyImages);
    } catch (err) {
      showAlert(`Could not prepare design attachments: ${err.message}`);
      return;
    }

    renderDesignImages(sectionName);
    refreshSelectedTemplatePreview();
    if (errors.length) showAlert(errors.join(" "));
    else clearAlert();
  });
});

el.bodyImageList.addEventListener("click", (e) => {
  const removeButton = e.target.closest("[data-design-image-index]");
  if (!removeButton) return;
  const sectionName = removeButton.dataset.designImageSection;
  const imageIndex = Number(removeButton.dataset.designImageIndex);
  if (!state.designImages[sectionName] || Number.isNaN(imageIndex)) return;
  state.designImages[sectionName].splice(imageIndex, 1);
  renderDesignImages(sectionName);
  refreshSelectedTemplatePreview();
});

el.footerImageList.addEventListener("click", (e) => {
  const removeButton = e.target.closest("[data-design-image-index]");
  if (!removeButton) return;
  const sectionName = removeButton.dataset.designImageSection;
  const imageIndex = Number(removeButton.dataset.designImageIndex);
  if (!state.designImages[sectionName] || Number.isNaN(imageIndex)) return;
  state.designImages[sectionName].splice(imageIndex, 1);
  renderDesignImages(sectionName);
  refreshSelectedTemplatePreview();
});

el.buildDesignPromptBtn.addEventListener("click", syncDesignPromptToChat);
el.bodyImageAboveCheckbox.addEventListener("change", refreshSelectedTemplatePreview);
el.bodyImageAlignment.addEventListener("change", refreshSelectedTemplatePreview);
el.footerImageAlignment.addEventListener("change", refreshSelectedTemplatePreview);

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

// Column Mapping Dropdown Changes
el.emailColumnSelect.addEventListener("change", () => {
  state.selectedEmailCol = el.emailColumnSelect.value;
  if (state.selectedNameCol === state.selectedEmailCol) {
    state.selectedNameCol = "";
    el.nameColumnSelect.value = "";
  }
  extractRecipientsFromMapping();
});

el.nameColumnSelect.addEventListener("change", () => {
  state.selectedNameCol = el.nameColumnSelect.value;
  extractRecipientsFromMapping();
});

// Manual Email + Name Paired Input
el.addManualBtn.addEventListener("click", addManualFromPairInputs);

[el.manualEmailInput, el.manualNameInput].forEach((input) => {
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      addManualFromPairInputs();
    }
  });
});

// Automatically handle multi-email paste directly into #manual-email-input
el.manualEmailInput.addEventListener("paste", (e) => {
  const pasted = e.clipboardData?.getData("text") || "";
  if (/[\n,;<]/.test(pasted)) {
    e.preventDefault();
    clearAlert();
    const { added, invalid } = parseBulkTextEntries(pasted);
    state.manualInvalidCount += invalid;

    if (added.length === 0) {
      updateManualStats();
      showAlert("No valid email addresses found in the pasted text.");
      return;
    }

    for (const item of added) {
      upsertManualRecipient(item.email, item.name);
    }
    renderRecipients();
  }
});

// Bulk Paste Drawer Toggle & Import
el.bulkPasteToggle.addEventListener("click", () => {
  const willOpen = !el.bulkPastePanel.classList.contains("is-open");
  setCollapsible(el.bulkPastePanel, willOpen);
  el.bulkPasteToggle.setAttribute("aria-expanded", String(willOpen));
  if (willOpen) {
    setTimeout(() => el.manualEmails.focus({ preventScroll: true }), 120);
  }
});

el.importBulkBtn.addEventListener("click", importBulkManualEmails);

el.subjectInput.addEventListener("input", () => {
  updateSendButtonState();
  updatePreviewAddress();
});

// Include Receiver Name Checkbox
el.includeNameCheckbox?.addEventListener("change", () => {
  state.includeRecipientName = el.includeNameCheckbox.checked;
  if (el.contentNameHint) {
    el.contentNameHint.textContent = state.includeRecipientName
      ? "(each recipient's name will be added automatically)"
      : "(recipient names are excluded unless checked below)";
  }
});

// 5-Template Selector Click
el.templateSelector?.addEventListener("click", (e) => {
  const btn = e.target.closest(".template-option");
  if (!btn) return;
  const idx = Number(btn.dataset.templateIndex);
  if (!Number.isNaN(idx)) {
    selectTemplate(idx);
  }
});

// Merged Recipient List: Inline Edit, Save, Cancel, Remove
el.recipientList.addEventListener("click", (e) => {
  const removeBtn = e.target.closest(".remove-item-btn");
  if (removeBtn) {
    const emailToRemove = removeBtn.dataset.email;
    state.fileRecipients = state.fileRecipients.filter((r) => (r.email || "").toLowerCase() !== emailToRemove);
    state.manualEmails = state.manualEmails.filter((m) => (m.email || "").toLowerCase() !== emailToRemove);
    if (state.editingEmail === emailToRemove) state.editingEmail = null;
    renderRecipients();
    return;
  }

  const editBtn = e.target.closest(".edit-item-btn");
  if (editBtn) {
    state.editingEmail = editBtn.dataset.email;
    renderRecipients();
    const nameInput = el.recipientList.querySelector(".inline-edit-name");
    if (nameInput) nameInput.focus();
    return;
  }

  const saveBtn = e.target.closest(".save-item-btn");
  if (saveBtn) {
    saveInlineEdit(saveBtn.closest("li"));
    return;
  }

  if (e.target.closest(".cancel-edit-btn")) {
    state.editingEmail = null;
    clearAlert();
    renderRecipients();
  }
});

el.recipientList.addEventListener("keydown", (e) => {
  const li = e.target.closest("li.is-editing");
  if (!li) return;
  if (e.key === "Enter") {
    e.preventDefault();
    saveInlineEdit(li);
  } else if (e.key === "Escape") {
    e.preventDefault();
    state.editingEmail = null;
    clearAlert();
    renderRecipients();
  }
});

// Clear All Recipients & Mapping Preview
el.clearRecipientsBtn.addEventListener("click", () => {
  state.fileName = "";
  state.parsedColumns = [];
  state.parsedRows = [];
  state.selectedEmailCol = "";
  state.selectedNameCol = "";
  state.fileRecipients = [];
  state.manualEmails = [];
  state.manualInvalidCount = 0;
  state.editingEmail = null;

  el.fileInput.value = "";
  el.manualEmailInput.value = "";
  el.manualNameInput.value = "";
  el.manualEmails.value = "";
  el.emailColumnSelect.innerHTML = `<option value="">Select email column...</option>`;
  el.nameColumnSelect.innerHTML = `<option value="">None (leave blank)</option>`;
  el.filePreviewTable.innerHTML = "";
  el.fileSummary.classList.remove("is-warn");

  setCollapsible(el.fileSummary, false);
  setCollapsible(el.fileMappingPanel, false);
  setCollapsible(el.bulkPastePanel, false);
  el.bulkPasteToggle.setAttribute("aria-expanded", "false");

  renderRecipients();
});

el.presetChips.forEach((chip) => {
  chip.addEventListener("click", () => {
    el.presetChips.forEach((c) => c.classList.remove("active"));
    chip.classList.add("active");
    state.designPreset = chip.dataset.preset;
  });
});

el.generateBtn.addEventListener("click", generateTemplate);
el.regenerateBtn.addEventListener("click", generateTemplate);

el.toggleBtns.forEach((btn) => {
  btn.addEventListener("click", async () => {
    const mode = btn.dataset.mode;
    const isMobile = mode === "mobile";

    if (isMobile && document.fullscreenElement === el.previewCard) {
      try {
        await document.exitFullscreen();
      } catch (err) {
        showAlert(`Could not exit fullscreen preview: ${err.message}`);
        return;
      }
    }

    el.toggleBtns.forEach((b) => {
      const active = b === btn;
      b.classList.toggle("active", active);
      b.setAttribute("aria-pressed", String(active));
    });
    el.deviceToggle.dataset.activeMode = mode;
    positionToggleIndicator();

    el.deviceFrame.dataset.mode = mode;
    el.deviceFrame.classList.toggle("mobile", isMobile);
    el.previewIframe.classList.toggle("mobile", isMobile);
    el.iframeStage.classList.toggle("is-mobile", isMobile);
    el.previewFullscreenBtn.disabled = isMobile;
    el.previewFullscreenBtn.setAttribute(
      "aria-label",
      isMobile ? "Fullscreen is available in desktop mode" : "Enter fullscreen preview",
    );
    el.viewportTag.textContent = isMobile ? "393 x 852" : "100%";

  });
});

el.previewFullscreenBtn.addEventListener("click", async () => {
  try {
    if (document.fullscreenElement === el.previewCard) {
      await document.exitFullscreen();
    } else {
      await el.previewCard.requestFullscreen();
    }
  } catch (err) {
    showAlert(`Could not toggle fullscreen preview: ${err.message}`);
  }
});

document.addEventListener("fullscreenchange", () => {
  const isFullscreen = document.fullscreenElement === el.previewCard;
  el.previewFullscreenBtn.setAttribute("aria-pressed", String(isFullscreen));
  el.previewFullscreenBtn.setAttribute(
    "aria-label",
    isFullscreen ? "Exit fullscreen preview" : "Enter fullscreen preview",
  );
  el.previewFullscreenBtn.textContent = isFullscreen ? "Exit fullscreen" : "Fullscreen";
});

el.sendBtn.addEventListener("click", openModal);
el.modalCancelBtn.addEventListener("click", closeModal);
el.modalConfirmBtn.addEventListener("click", () => {
  closeModal();
  executeSendEmails();
});
el.confirmModal.addEventListener("click", (e) => {
  if (e.target === el.confirmModal) closeModal();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && el.confirmModal.classList.contains("is-open")) {
    closeModal();
  }
});

// Initialize sliding toggle indicator cleanly across load & resize
window.addEventListener("resize", positionToggleIndicator);

(async () => {
  const isAuthenticated = await loadAuthState();
  if (!isAuthenticated) return;

  positionToggleIndicator();
  if (document.fonts?.ready) {
    document.fonts.ready.then(positionToggleIndicator);
  }
  updatePreviewAddress();
  updateManualStats();
  checkServerHealth();
})();
