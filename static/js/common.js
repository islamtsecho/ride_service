// Общие утилиты

function getToken() {
    return localStorage.getItem("token");
}

function getRole() {
    return localStorage.getItem("role");
}

function getUsername() {
    return localStorage.getItem("username");
}

function saveAuth(token, role, username) {
    localStorage.setItem("token", token);
    localStorage.setItem("role", role);
    localStorage.setItem("username", username);
}

function clearAuth() {
    localStorage.removeItem("token");
    localStorage.removeItem("role");
    localStorage.removeItem("username");
}

function logout() {
    clearAuth();
    window.location.href = "/";
}

function authHeaders() {
    const token = getToken();
    return {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + token
    };
}

async function api(url, options = {}) {
    const headers = options.headers || authHeaders();
    const resp = await fetch(url, { ...options, headers });

    if (resp.status === 401) {
        clearAuth();
        window.location.href = "/";
        throw new Error("Unauthorized");
    }

    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
        const detail = data.detail;
        const msg = typeof detail === "string" ? detail
            : Array.isArray(detail) ? detail.map(d => d.msg || d).join(", ")
            : "Ошибка сервера";
        throw new Error(msg);
    }
    return data;
}

function showToast(msg, type) {
    let toast = document.getElementById("toast");
    if (!toast) {
        toast = document.createElement("div");
        toast.id = "toast";
        document.body.appendChild(toast);
    }
    toast.textContent = msg;
    toast.className = "show";
    if (type === "success") toast.classList.add("toast-success");
    if (type === "error") toast.classList.add("toast-error");
    setTimeout(() => {
        toast.className = "";
    }, 3500);
}

function statusLabel(status) {
    const map = {
        open: "Открыт",
        accepted: "Принят",
        completed: "Завершён",
        cancelled: "Отменён"
    };
    return map[status] || status;
}

function formatDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    return d.toLocaleString("ru-RU", {
        day: "2-digit", month: "2-digit",
        hour: "2-digit", minute: "2-digit"
    });
}

function requireAuth(expectedRole) {
    const token = getToken();
    const role = getRole();
    if (!token) {
        window.location.href = "/";
        return false;
    }
    if (expectedRole && role !== expectedRole) {
        window.location.href = role === "driver" ? "/driver" : "/passenger";
        return false;
    }
    return true;
}
