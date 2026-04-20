function requestJson(url, options) {
  return fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(options && options.headers ? options.headers : {}),
    },
    ...options,
  }).then(async (response) => {
    if (!response.ok) {
      const text = await response.text();
      throw new Error(text || "Request failed");
    }
    return response.json();
  });
}

function showToast(message, tone = "success") {
  const region = document.querySelector("[data-toast-region]");
  if (!region) return;
  const toast = document.createElement("div");
  toast.className = `toast toast-${tone}`;
  toast.textContent = message;
  region.appendChild(toast);
  window.setTimeout(() => {
    toast.classList.add("leaving");
    window.setTimeout(() => toast.remove(), 220);
  }, 2600);
}

function setSubmitting(form, isSubmitting, busyText) {
  const button = form.querySelector("button[type='submit']");
  if (!button) return;
  if (!button.dataset.originalText) {
    button.dataset.originalText = button.textContent;
  }
  button.disabled = isSubmitting;
  button.textContent = isSubmitting ? busyText : button.dataset.originalText;
}

function updateActionItemCard(form, payload) {
  const statusChip = form.querySelector(".status-chip");
  const priorityChip = form.querySelector(".priority");
  const statusLabels = {
    open: "Ochiq",
    in_progress: "Jarayonda",
    blocked: "Bloklangan",
    done: "Bajarilgan",
  };
  const priorityLabels = {
    low: "Past",
    medium: "O'rta",
    high: "Yuqori",
  };
  if (statusChip) {
    statusChip.className = `status-chip status-${payload.status}`;
    statusChip.textContent = statusLabels[payload.status] || payload.status;
  }
  if (priorityChip) {
    priorityChip.className = `priority priority-${payload.priority}`;
    priorityChip.textContent = priorityLabels[payload.priority] || payload.priority;
  }
}

if (new URLSearchParams(window.location.search).get("saved") === "1") {
  showToast("Majlis o'zgarishlari saqlandi.");
  const cleanUrl = `${window.location.pathname}${window.location.hash || ""}`;
  window.history.replaceState({}, "", cleanUrl);
}

function hydrateListEditor(root) {
  const addButton = root.querySelector("[data-add-item]");
  const items = root.querySelector("[data-list-items]");
  const template = root.querySelector("template");
  const output = root.querySelector("[data-list-output]");

  function sync() {
    const values = Array.from(items.querySelectorAll("input"))
      .map((input) => input.value.trim())
      .filter(Boolean);
    output.value = JSON.stringify(values);
  }

  addButton.addEventListener("click", () => {
    items.insertAdjacentHTML("beforeend", template.innerHTML);
    sync();
  });

  items.addEventListener("click", (event) => {
    if (event.target.matches("[data-remove-item]")) {
      event.target.closest(".list-row").remove();
      sync();
    }
  });

  items.addEventListener("input", sync);
  sync();
}

document.querySelectorAll("[data-list-editor]").forEach(hydrateListEditor);

document.querySelectorAll("[data-save-meeting]").forEach((form) => {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const meetingId = form.dataset.saveMeeting;
    const formData = new FormData(form);
    const payload = {
      title: formData.get("title"),
      summary: formData.get("summary"),
      full_transcript: formData.get("full_transcript"),
      participants: JSON.parse(formData.get("participants") || "[]"),
      decisions: JSON.parse(formData.get("decisions") || "[]"),
      topics: JSON.parse(formData.get("topics") || "[]"),
    };
    try {
      setSubmitting(form, true, "Saqlanmoqda...");
      await requestJson(`/api/v1/meetings/${meetingId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      window.location.assign(`/meetings/${meetingId}?saved=1`);
    } catch (error) {
      showToast("Majlis o'zgarishlarini saqlab bo'lmadi.", "error");
      setSubmitting(form, false, "Saqlanmoqda...");
    }
  });
});

document.querySelectorAll("[data-refine-meeting]").forEach((form) => {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const meetingId = form.dataset.refineMeeting;
    const formData = new FormData(form);
    try {
      setSubmitting(form, true, "Yangilanmoqda...");
      await requestJson(`/api/v1/meetings/${meetingId}/refine`, {
        method: "POST",
        body: JSON.stringify({ instruction: formData.get("instruction") }),
      });
      window.location.assign(`/meetings/${meetingId}?saved=1`);
    } catch (error) {
      showToast("Majlis qaydlarini qayta ishlatib bo'lmadi.", "error");
      setSubmitting(form, false, "Yangilanmoqda...");
    }
  });
});

document.querySelectorAll("[data-save-action-item]").forEach((form) => {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const actionItemId = form.dataset.saveActionItem;
    const formData = new FormData(form);
    const payload = {
      description: formData.get("description"),
      owner_name: formData.get("owner_name"),
      status: formData.get("status"),
      priority: formData.get("priority"),
      notes: formData.get("notes"),
    };
    try {
      setSubmitting(form, true, "Saqlanmoqda...");
      await requestJson(`/api/v1/action-items/${actionItemId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      updateActionItemCard(form, payload);
      showToast("Vazifa saqlandi.");
      setSubmitting(form, false, "Saqlanmoqda...");
    } catch (error) {
      showToast("Vazifa o'zgarishlarini saqlab bo'lmadi.", "error");
      setSubmitting(form, false, "Saqlanmoqda...");
    }
  });
});

document.querySelectorAll("[data-toggle-transcript]").forEach((button) => {
  button.addEventListener("click", () => {
    const transcript = document.querySelector("[data-transcript]");
    transcript.classList.toggle("collapsed");
    button.textContent = transcript.classList.contains("collapsed") ? "Yoyish" : "Yig'ish";
  });
});
