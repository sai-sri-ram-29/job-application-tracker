
const API = "/api/jobs";

let editingJobId = null;
let allJobs = [];

const $ = (id) => document.getElementById(id);

const fields = [
    "company",
    "role",
    "location",
    "work_mode",
    "job_type",
    "salary",
    "application_date",
    "deadline",
    "status",
    "interview_date",
    "job_link",
    "contact_person",
    "contact_email",
    "notes"
];


// ==========================================
// SECURITY / CSRF
// ==========================================

function csrfHeaders(extraHeaders = {}) {
    const tokenElement = document.querySelector(
        'meta[name="csrf-token"]'
    );

    const token = tokenElement
        ? tokenElement.getAttribute("content")
        : "";

    return {
        ...extraHeaders,
        "X-CSRF-Token": token
    };
}

function handleUnauthorized(response) {
    if (response.status === 401) {
        window.location.href = "/login";
        return true;
    }

    return false;
}


// ==========================================
// NOTIFICATIONS
// ==========================================

function showToast(message) {
    const toast = $("toast");

    toast.textContent = message;
    toast.classList.add("show");

    setTimeout(() => {
        toast.classList.remove("show");
    }, 2500);
}


// ==========================================
// MODAL
// ==========================================

function openModal(job = null) {
    $("jobForm").reset();

    editingJobId = job ? job.id : null;

    $("modalTitle").textContent = job
        ? "Edit Application"
        : "Add Application";

    $("saveJobButton").textContent = job
        ? "Update Application"
        : "Save Application";

    if (job) {
        fields.forEach(field => {
            if ($(field)) {
                $(field).value = job[field] || "";
            }
        });
    } else {
        $("application_date").value =
            new Date().toISOString().split("T")[0];

        $("status").value = "Applied";
        $("work_mode").value = "Remote";
    }

    $("jobModal").classList.add("show");
}

function closeModal() {
    $("jobModal").classList.remove("show");
    editingJobId = null;
}

$("addJobTop").addEventListener("click", () => openModal());
$("addJobButton").addEventListener("click", () => openModal());
$("closeModal").addEventListener("click", closeModal);
$("cancelModal").addEventListener("click", closeModal);

$("jobModal").addEventListener("click", event => {
    if (event.target === $("jobModal")) {
        closeModal();
    }
});


// ==========================================
// LOAD APPLICATIONS
// ==========================================

async function loadJobs() {
    try {
        const params = new URLSearchParams();

        params.set("q", $("searchInput").value.trim());
        params.set("status", $("statusFilter").value);
        params.set("work_mode", $("workModeFilter").value);

        const response = await fetch(`${API}?${params}`, {
            method: "GET",
            credentials: "same-origin"
        });

        if (handleUnauthorized(response)) return;

        if (!response.ok) {
            throw new Error("Unable to load applications");
        }

        const jobs = await response.json();

        allJobs = jobs;

        renderJobs(jobs);
        renderInterviews();

    } catch (error) {
        console.error(error);

        $("jobsTable").innerHTML = `
            <tr>
                <td colspan="6" class="empty-state">
                    Unable to load applications.
                </td>
            </tr>
        `;
    }
}


// ==========================================
// RENDER APPLICATION TABLE
// ==========================================

function renderJobs(jobs) {
    const table = $("jobsTable");

    if (!jobs.length) {
        table.innerHTML = `
            <tr>
                <td colspan="6" class="empty-state">
                    No applications found. Add your first job!
                </td>
            </tr>
        `;

        return;
    }

    table.innerHTML = jobs.map(job => {
        const safeId = encodeURIComponent(job.id);

        const statusClass = String(job.status || "")
            .toLowerCase()
            .replace(/[^a-z0-9-]/g, "");

        return `
            <tr>
                <td>
                    <span class="company-name">
                        ${escapeHTML(job.company)}
                    </span>

                    <span class="role-name">
                        ${escapeHTML(job.role)}
                    </span>
                </td>

                <td>${escapeHTML(job.location || "-")}</td>

                <td>${escapeHTML(job.work_mode || "-")}</td>

                <td>${escapeHTML(job.application_date || "-")}</td>

                <td>
                    <span class="status-badge status-${statusClass}">
                        ${escapeHTML(job.status)}
                    </span>
                </td>

                <td>
                    <button
                        class="action-btn"
                        onclick="editJob('${safeId}')">
                        Edit
                    </button>

                    <button
                        class="action-btn delete"
                        onclick="deleteJob('${safeId}')">
                        Delete
                    </button>
                </td>
            </tr>
        `;
    }).join("");
}


// ==========================================
// HTML SAFETY
// ==========================================

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[char]);
}


// ==========================================
// ADD / UPDATE APPLICATION
// ==========================================

$("jobForm").addEventListener("submit", async event => {
    event.preventDefault();

    const jobData = {};

    fields.forEach(field => {
        jobData[field] = $(field).value.trim();
    });

    const isEditing = Boolean(editingJobId);

    const url = isEditing
        ? `${API}/${encodeURIComponent(editingJobId)}`
        : API;

    const button = $("saveJobButton");

    button.disabled = true;
    button.textContent = "Saving...";

    try {
        const response = await fetch(url, {
            method: isEditing ? "PUT" : "POST",

            credentials: "same-origin",

            headers: csrfHeaders({
                "Content-Type": "application/json"
            }),

            body: JSON.stringify(jobData)
        });

        if (handleUnauthorized(response)) return;

        const result = await response.json();

        if (!response.ok) {
            throw new Error(
                result.error || "Unable to save application"
            );
        }

        closeModal();

        showToast(
            result.message || "Application saved successfully!"
        );

        await refreshDashboard();

    } catch (error) {
        showToast(error.message);
    } finally {
        button.disabled = false;

        button.textContent = editingJobId
            ? "Update Application"
            : "Save Application";
    }
});


// ==========================================
// EDIT APPLICATION
// ==========================================

function editJob(encodedId) {
    const id = decodeURIComponent(encodedId);

    const job = allJobs.find(item => item.id === id);

    if (!job) {
        showToast("Application not found");
        return;
    }

    openModal(job);
}


// ==========================================
// DELETE APPLICATION
// ==========================================

async function deleteJob(encodedId) {
    const id = decodeURIComponent(encodedId);

    const confirmed = confirm(
        "Are you sure you want to delete this application?"
    );

    if (!confirmed) return;

    try {
        const response = await fetch(
            `${API}/${encodeURIComponent(id)}`,
            {
                method: "DELETE",

                credentials: "same-origin",

                headers: csrfHeaders()
            }
        );

        if (handleUnauthorized(response)) return;

        const result = await response.json();

        if (!response.ok) {
            throw new Error(
                result.error || "Delete failed"
            );
        }

        showToast("Application deleted successfully");

        await refreshDashboard();

    } catch (error) {
        showToast(error.message);
    }
}


// ==========================================
// DASHBOARD STATISTICS
// ==========================================

async function loadStats() {
    try {
        const response = await fetch("/api/stats", {
            method: "GET",
            credentials: "same-origin"
        });

        if (handleUnauthorized(response)) return;

        if (!response.ok) {
            throw new Error("Statistics unavailable");
        }

        const stats = await response.json();

        $("totalCount").textContent = stats.total;
        $("appliedCount").textContent = stats.applied;
        $("interviewCount").textContent = stats.interview;
        $("offerCount").textContent = stats.offer;
        $("rejectedCount").textContent = stats.rejected;

    } catch (error) {
        console.error(error);
    }
}


// ==========================================
// UPCOMING INTERVIEWS
// ==========================================

function renderInterviews() {
    const container = $("interviewList");

    const today = new Date().toISOString().split("T")[0];

    const interviews = allJobs
        .filter(job =>
            job.interview_date &&
            job.interview_date >= today &&
            job.status !== "Rejected"
        )
        .sort((a, b) =>
            a.interview_date.localeCompare(b.interview_date)
        );

    if (!interviews.length) {
        container.innerHTML = `
            <p class="empty-state">
                No upcoming interviews.
            </p>
        `;

        return;
    }

    container.innerHTML = interviews.map(job => `
        <div class="interview-item">
            <div>
                <strong>${escapeHTML(job.company)}</strong>
                <small>${escapeHTML(job.role)}</small>
            </div>

            <span>${escapeHTML(job.interview_date)}</span>
        </div>
    `).join("");
}


// ==========================================
// REFRESH DASHBOARD
// ==========================================

async function refreshDashboard() {
    await loadJobs();
    await loadStats();
    renderInterviews();
}


// ==========================================
// SEARCH AND FILTERS
// ==========================================

$("searchInput").addEventListener("input", loadJobs);
$("statusFilter").addEventListener("change", loadJobs);
$("workModeFilter").addEventListener("change", loadJobs);


// ==========================================
// START APPLICATION
// ==========================================

document.addEventListener("DOMContentLoaded", () => {
    refreshDashboard();
});
