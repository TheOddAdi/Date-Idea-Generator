
const API_URL = "/api/ideas";

async function apiRequest(path = "", method = "GET", data = null) {
    const options = {
        method,
        headers: {
            "Accept": "application/json",
            "Content-Type": "application/json"
        }
    };

    if (data !== null) {
        options.headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(data);
    }

    const response = await fetch(`${API_URL}${path}`, options);

    if (response.status === 401) {
        window.location.replace("/login");
        throw new Error("Session expired");
    }

    if (!response.ok) {
        const error = await response.json().catch(() => ({}));

        throw new Error(
            error.error || `Request failed: ${response.status}`
        );
    }

    if (response.status === 204) {
        return null;
    }

    return await response.json();
}

export async function loadData() {
    const rows = await apiRequest();

    const data = {
        restaurants: [],
        activities: [],
        desserts: []
    };

    for (const row of rows) {
        if (Object.hasOwn(data, row.category)) {
            data[row.category].push({
                id: row.id,
                name: row.name,
                location: row.location || "",
                budget: row.budget || "",
                duration: row.duration || "",
                setting: row.setting || ""
            });
        }
    }

    return data;
}

export async function createIdea(category, item) {
    return await apiRequest("", "POST", {
        ...item,
        category
    });
}

export async function updateIdea(id, item) {
    return await apiRequest(
        `/${encodeURIComponent(id)}`,
        "PATCH",
        item
    );
}

export async function deleteIdea(id) {
    return await apiRequest(
        `/${encodeURIComponent(id)}`,
        "DELETE"
    );
}
