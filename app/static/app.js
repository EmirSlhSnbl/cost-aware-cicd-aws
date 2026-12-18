function showToast(message) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = message;
  el.classList.add("show");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
}

function openTaskModal() {
  const modal = document.getElementById("task-modal");
  if (modal) modal.hidden = false;
}

function closeTaskModal() {
  const modal = document.getElementById("task-modal");
  if (modal) modal.hidden = true;
}

async function createTask(event) {
  event.preventDefault();
  const form = event.target;
  const payload = Object.fromEntries(new FormData(form).entries());
  const res = await fetch("/api/tasks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.error || "Görev oluşturulamadı.");
    return;
  }
  showToast(`Görev oluşturuldu: ${data.id}`);
  setTimeout(() => window.location.reload(), 450);
}

async function moveTask(taskId, status) {
  const res = await fetch(`/api/tasks/${encodeURIComponent(taskId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
  if (!res.ok) {
    showToast("Durum güncellenemedi.");
    return;
  }
  showToast(`${taskId} güncellendi.`);
  setTimeout(() => window.location.reload(), 300);
}

async function updateTaskDetails(event, taskId) {
  event.preventDefault();
  const payload = Object.fromEntries(new FormData(event.target).entries());
  const res = await fetch(`/api/tasks/${encodeURIComponent(taskId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.error || "Kaydedilemedi.");
    return;
  }
  showToast("Değişiklikler kaydedildi.");
  setTimeout(() => window.location.reload(), 350);
}

async function deleteTask(taskId) {
  if (!confirm(`${taskId} görevi silinsin mi?`)) return;
  const res = await fetch(`/api/tasks/${encodeURIComponent(taskId)}`, { method: "DELETE" });
  if (!res.ok) {
    showToast("Silme işlemi başarısız.");
    return;
  }
  showToast(`${taskId} silindi.`);
  setTimeout(() => { window.location.href = "/"; }, 350);
}

async function addComment(event, taskId) {
  event.preventDefault();
  const payload = Object.fromEntries(new FormData(event.target).entries());
  const res = await fetch(`/api/tasks/${encodeURIComponent(taskId)}/comments`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.error || "Yorum eklenemedi.");
    return;
  }
  showToast("Yorum kaydedildi.");
  setTimeout(() => window.location.reload(), 300);
}

async function uploadFile(event, taskId) {
  event.preventDefault();
  const formData = new FormData(event.target);
  if (taskId) formData.set("task_id", taskId);
  const res = await fetch("/api/files", { method: "POST", body: formData });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.error || "Dosya yüklenemedi.");
    return;
  }
  showToast(`Dosya yüklendi: ${data.name}`);
  setTimeout(() => window.location.reload(), 400);
}

async function deleteFile(key) {
  if (!confirm("Bu dosya kalıcı olarak silinsin mi?")) return;
  const res = await fetch(`/api/files/${encodeURI(key)}`, { method: "DELETE" });
  if (!res.ok) {
    showToast("Dosya silinemedi.");
    return;
  }
  showToast("Dosya silindi.");
  setTimeout(() => window.location.reload(), 350);
}

async function exportReport(format) {
  const res = await fetch("/api/reports/export", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ format }),
  });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.error || "Rapor üretilemedi.");
    return;
  }
  showToast(`Rapor arşivlendi: ${data.name}`);
  setTimeout(() => { window.location.href = "/dosyalar"; }, 550);
}

async function cloneTask(taskId) {
  const res = await fetch(`/api/tasks/${encodeURIComponent(taskId)}/clone`, { method: "POST" });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.error || "Görev kopyalanamadı.");
    return;
  }
  showToast(`Kopyalandı: ${data.id}`);
  setTimeout(() => window.location.reload(), 400);
}
